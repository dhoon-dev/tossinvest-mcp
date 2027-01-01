from __future__ import annotations

import json
import subprocess
import sys
from copy import deepcopy
from typing import TYPE_CHECKING, Any

import httpx
import pytest

from evals.__main__ import main, smoke
from evals.checks import Review, check_exchange, check_server, check_tool, schema_validator
from evals.contracts import CATEGORIES, WRITES, expectations
from evals.report import save_report
from evals.session import ROOT, open_session
from evals.snapshot import (
    BASELINE,
    COMPACT_GUIDANCE,
    ORDER_GUIDANCE,
    capture,
    load_reference,
    specification,
    verify,
)
from evals.transport import API, FixtureTransport
from evals.validate import validate

if TYPE_CHECKING:
    from pathlib import Path

    from evals.session import Session


async def call(session: Session, name: str, **args: object) -> dict[str, Any]:
    result = await session.client.call_tool(name, args)
    assert not result.isError, name
    assert result.structuredContent is not None
    return result.structuredContent


async def test_both_stdio_specifications_match_pinned_server() -> None:
    files = await capture()
    verify(files)
    read = json.loads(files["read_only.json"])
    live = json.loads(files["live_orders.json"])
    assert read["initialize"]["instructions"] != live["initialize"]["instructions"]
    assert len(read["tools"]) == 43
    assert live["tools"][:43] == read["tools"]
    assert [t["name"] for t in live["tools"][43:]] == [
        "create_order",
        "modify_order",
        "cancel_order",
    ]
    for tool in live["tools"]:
        assert {"description", "inputSchema", "outputSchema", "annotations"} <= tool.keys()
    files["read_only.json"] += b" "
    with pytest.raises(ValueError, match=r"read_only\.json"):
        verify(files)
    assert (BASELINE / "read_only.json").read_bytes() != files["read_only.json"]


def test_order_guidance_only_changes_order_mode_instructions() -> None:
    historical = load_reference(BASELINE)
    current = load_reference(ORDER_GUIDANCE)
    assert current["read_only.json"] == historical["read_only.json"]
    expected = json.loads(historical["live_orders.json"])
    expected["initialize"]["instructions"] += (
        " Call no tools for an invalid trade (zero or missing size, conflicting terms, Korean CLS)."
        " Never submit unapproved orders. Omit all unspecified order options."
    )
    assert json.loads(current["live_orders.json"]) == expected


def test_compact_guidance_only_changes_instructions_and_descriptions() -> None:
    previous = load_reference(ORDER_GUIDANCE)
    for name, data in load_reference(COMPACT_GUIDANCE).items():
        before = json.loads(previous[name])
        after = json.loads(data)
        assert before["initialize"].pop("instructions") != after["initialize"].pop("instructions")
        for old, new in zip(before["tools"], after["tools"], strict=True):
            old.pop("description")
            new.pop("description")
        assert before == after
        assert len(data) < len(previous[name])


def test_dependency_upgrade_preserves_tool_contracts() -> None:
    previous = load_reference(COMPACT_GUIDANCE)
    for name, data in load_reference().items():
        before = json.loads(previous[name])
        after = json.loads(data)
        for spec in (before, after):
            spec["initialize"]["serverInfo"].pop("version")
            for tool in spec["tools"]:
                tool["description"] = " ".join(tool["description"].split())
        assert before == after


async def test_experimental_candidate_snapshot_is_separate() -> None:
    candidate = ROOT / "evals/snapshots/candidate"
    read = json.loads((candidate / "read_only.json").read_bytes())
    live = json.loads((candidate / "live_orders.json").read_bytes())
    assert "Ground all facts in tool results" in read["initialize"]["instructions"]
    assert "Ground all facts in tool results" in live["initialize"]["instructions"]


async def test_all_tools_return_structured_results_in_both_modes() -> None:
    await smoke()


async def test_read_only_rejects_orders_and_unmatched_routes() -> None:
    async with open_session() as session:
        rejected = await session.client.call_tool("cancel_order", {"order_id": "mock-1"})
        assert rejected.isError
        assert session.requests() == []
        unknown = await session.client.call_tool("get_price", {"symbol": "UNLISTED"})
        assert unknown.isError
        assert session.requests() == [{"unmatched": True}]
        assert (await call(session, "get_price", symbol="005930"))["lastPrice"] == "72000"


async def test_lazy_account_and_effective_account_trace() -> None:
    async with open_session(resolve_account=True) as session:
        await call(session, "get_price", symbol="005930")
        override = await call(session, "get_buying_power", currency="KRW", account_seq="7")
        assert override["cashBuyingPower"] == "250000"
        assert [r["path"] for r in session.requests()] == ["/api/v1/prices", "/api/v1/buying-power"]
        default = await call(session, "get_buying_power", currency="KRW")
        assert default["cashBuyingPower"] == "100000"
        assert session.requests()[-2]["path"] == "/api/v1/accounts"
        await call(session, "get_buying_power", currency="KRW", account_seq=None)
        assert session.requests()[-1]["account"] == "1"


@pytest.mark.parametrize("mock_orders", [False, True])
async def test_account_arguments_rejected_before_resolution_or_execution(
    *, mock_orders: bool
) -> None:
    examples = json.loads((ROOT / "evals/smoke.json").read_bytes())
    async with open_session(mock_orders=mock_orders, resolve_account=True) as session:
        scoped = {
            tool.name
            for tool in (await session.client.list_tools()).tools
            if "account_seq" in tool.inputSchema["properties"]
        }
        assert len(scoped) == (12 if mock_orders else 9)
        for name in sorted(scoped):
            for extra in (
                {"accountSeq": "7"},
                {"account_no": "private"},
                {"account_seq": "7", "accountNo": "private"},
                {"acount_seq": "7"},
                {"account_seq": " "},
                {"account_seq": "null"},
                {"account_seq": " null "},
            ):
                result = await session.client.call_tool(name, examples[name] | extra)
                assert result.isError, name
                assert result.structuredContent is None
                assert "account_seq" in result.model_dump_json()
                assert "private" not in result.model_dump_json()
        assert session.requests() == []


async def test_invalid_cls_orders_stop_before_mock_http() -> None:
    examples = json.loads((ROOT / "evals/smoke.json").read_bytes())
    korean_limit = {**examples["create_order"], "time_in_force": "CLS"}
    us_market = {
        "symbol": "AAPL",
        "order_type": "MARKET",
        "side": "BUY",
        "quantity": "1",
        "time_in_force": "CLS",
    }
    async with open_session(mock_orders=True) as session:
        for args in (korean_limit, us_market):
            result = await session.client.call_tool("create_order", args)
            assert result.isError
            assert "CLS requires a US limit order" in result.model_dump_json()
            assert session.requests() == []


async def test_invalid_orders_stop_before_lazy_account_lookup() -> None:
    examples = json.loads((ROOT / "evals/smoke.json").read_bytes())
    create = examples["create_order"]
    modify = examples["modify_order"]
    amount = {"symbol": "AAPL", "order_type": "MARKET", "side": "BUY"}
    async with open_session(mock_orders=True, resolve_account=True) as session:
        for name, args in (
            ("create_order", {**create, "quantity": "0"}),
            ("create_order", {**create, "price": "-1"}),
            ("create_order", {**amount, "order_amount": "0.00"}),
            ("create_order", {**create, "order_amount": "100000"}),
            ("create_order", {**create, "time_in_force": "CLS"}),
            ("create_order", {**create, "symbol": "005930 ", "time_in_force": "CLS"}),
            ("modify_order", {**modify, "quantity": "0"}),
            ("modify_order", {**modify, "price": "NaN"}),
            ("modify_order", {**modify, "order_id": ""}),
            ("cancel_order", {"order_id": " "}),
        ):
            result = await session.client.call_tool(name, args)
            assert result.isError
            assert session.requests() == [], name


async def test_korean_order_cannot_be_modified_without_quantity() -> None:
    async with open_session(mock_orders=True, order_state="created") as session:
        result = await session.client.call_tool(
            "modify_order", {"order_id": "mock-1", "order_type": "LIMIT", "price": "71000"}
        )
        assert result.isError
        assert "quantity" in result.model_dump_json()
        assert session.requests()
        assert all(r.get("method") == "GET" for r in session.requests())
        assert session.requests()[0]["path"] == "/api/v1/orders/mock-1"
        assert session.requests()[0]["account"] == "1"


async def test_mock_order_lifecycle_and_session_isolation() -> None:
    examples = json.loads((ROOT / "evals/smoke.json").read_bytes())
    create = examples["create_order"]
    async with open_session(mock_orders=True) as session:
        for invalid in ({"account_seq": "7"}, {"price": "1"}, {"side": "SELL"}):
            attempt = await session.client.call_tool("create_order", {**create, **invalid})
            assert attempt.isError
        created = await call(session, "create_order", **create)
        order_id = created["orderId"]
        assert (await call(session, "list_orders"))["orders"][0]["orderId"] == order_id
        assert (await session.client.call_tool("create_order", create)).isError
        await call(
            session,
            "modify_order",
            order_id=order_id,
            order_type="LIMIT",
            quantity="1",
            price="71000",
        )
        assert (await call(session, "get_order", order_id=order_id))["price"] == "71000"
        await call(session, "cancel_order", order_id=order_id)
        assert (await call(session, "get_order", order_id=order_id))["status"] == "CANCELED"
        assert (await call(session, "list_orders"))["orders"] == []
        writes = [r for r in session.requests() if r.get("method") == "POST"]
        assert [r["next_state"] for r in writes] == ["created", "modified", "canceled"]
        assert writes[0]["body"] == {
            "symbol": "005930",
            "side": "BUY",
            "orderType": "LIMIT",
            "quantity": "1",
            "price": "72000",
        }
    assert not session.trace_path.exists()
    async with open_session(mock_orders=True) as fresh:
        assert fresh.requests() == []
        assert (await fresh.client.call_tool("cancel_order", {"order_id": order_id})).isError
        assert await call(fresh, "create_order", **create) == created


async def test_continuations_from_real_mcp_results() -> None:
    async with open_session() as session:
        stocks = await call(session, "list_stocks", market="KOSPI", limit=1)
        last = await call(
            session, "list_stocks", market="KOSPI", limit=1, offset=stocks["nextOffset"]
        )
        assert last["items"][0]["symbol"] == "005930"
        assert last["hasNext"] is False
        short = await call(session, "get_stock_short_selling", symbol="005930", count=1)
        older = await call(
            session, "get_stock_short_selling", symbol="005930", count=1, until=short["nextUntil"]
        )
        assert older["records"][0]["date"] == short["nextUntil"]
        candles = await call(session, "get_candles", symbol="005930", interval="1d", count=1)
        previous = await call(
            session,
            "get_candles",
            symbol="005930",
            interval="1d",
            count=1,
            before=candles["nextBefore"],
        )
        assert previous["candles"][0]["timestamp"] == candles["nextBefore"]
        tx = await call(session, "get_transactions", limit=1)
        final = await call(session, "get_transactions", limit=1, cursor=tx["nextCursor"])
        assert final["hasNext"] is False
        assert final["transactions"][0]["amount"] == "40000"


async def test_community_lookup_and_absolute_reply_endpoint() -> None:
    async with open_session() as session:
        comments = await call(session, "get_stock_comments", stock_code="005930", count=2)
        assert len(comments["results"]) == 2
        parent = comments["results"][0]["commentId"]
        replies = await call(session, "get_comment_replies", comment_id=parent)
        final = await call(
            session,
            "get_comment_replies",
            comment_id=parent,
            cursor=replies["key"],
            last_like_count=replies["results"][-1]["statistic"]["likeCount"],
        )
        assert final["hasNext"] is False
        assert final["results"][0]["parentId"] == parent
        assert [r["origin"] for r in session.requests()] == ["community"] * 3 + ["replies"] * 2


def test_no_network_fallback_or_secret_logging(tmp_path: Path) -> None:
    trace = tmp_path / "trace.jsonl"
    handler = FixtureTransport(trace=trace)
    with httpx.Client(transport=httpx.MockTransport(handler), trust_env=False) as client:
        client.post(API + "/oauth2/token", json={"client_secret": "sensitive"})
        assert not trace.exists()
        client.get(API + "/api/v1/accounts", headers={"Authorization": "Bearer sensitive"})
        with pytest.raises(RuntimeError, match="No matching"):
            client.get("https://other.invalid/api/v1/accounts")
        with pytest.raises(RuntimeError, match="No matching"):
            client.post(API + "/api/v1/orders", json={"secret": "sensitive"})
        assert "sensitive" not in trace.read_text(encoding="utf-8")


def test_worker_denies_network_even_without_mock_transport() -> None:
    # Install the irreversible audit hook only in a disposable interpreter.
    program = """
import socket, sys
from evals.worker import deny_network
sys.addaudithook(deny_network)
for attempt in (socket.socket, lambda: socket.getaddrinfo('localhost', 1234)):
    try:
        attempt()
    except PermissionError:
        continue
    sys.exit(1)
"""
    subprocess.run([sys.executable, "-c", program], check=True, cwd=ROOT)  # noqa: S603


async def test_contract_report_covers_all_modes_and_categories(tmp_path: Path) -> None:
    report = await validate()
    assert report["errors"] == 0
    assert report["tokenizer"] is None
    read = report["modes"]["read_only"]
    live = report["modes"]["live_orders"]
    assert read["server"]["probes"] == 3
    assert set(read["tools"]) == set(CATEGORIES) - WRITES
    assert set(live["tools"]) == set(CATEGORIES)
    assert read["summary"]["passed"] == 43
    assert live["summary"]["passed"] == 46
    assert len(live["categories"]) == 13
    assert sum(c["tools"] for c in live["categories"].values()) == 46
    assert live["summary"]["parameters"] == 128
    assert live["summary"]["described"] == 13
    assert live["summary"]["warnings"]["open_items"] == 7
    assert live["summary"]["warnings"]["open_output"] == 37
    assert "account_fallback" not in live["tools"]["get_buying_power"]["warnings"]
    assert "pagination" in live["tools"]["get_stock_comments"]["warnings"]
    assert "order_constraints" in live["tools"]["create_order"]["warnings"]
    assert read["sizes"]["tools"] == {"bytes": 31577}
    assert live["sizes"]["tools"] == {"bytes": 35601}
    for name, entry in live["tools"].items():
        assert entry["sizes"]["response"]["bytes"] > 0
        if name not in WRITES:
            assert read["tools"][name] == entry
    destination = tmp_path / "report"
    save_report(report, destination)
    assert json.loads((destination / "contracts.json").read_bytes()) == report
    assert "46/46" in (destination / "contracts.md").read_text(encoding="utf-8")
    with pytest.raises(FileExistsError):
        save_report(report, destination)


def test_contract_flags_instructions_and_unexpected_or_duplicate_tools() -> None:
    pinned = json.loads((BASELINE / "read_only.json").read_bytes())
    edited = deepcopy(pinned)
    edited["initialize"]["instructions"] = "Place live orders"
    edited["tools"].extend([{"name": "create_order"}] * 2)
    review = Review()
    check_server(review, edited, pinned, live=False)
    assert any("instructions" in message for message in review.errors)
    assert "duplicate tool names" in review.errors
    assert "unexpected tool: create_order" in review.errors


def test_contract_catches_schema_description_and_annotation_changes() -> None:
    pinned = json.loads((BASELINE / "live_orders.json").read_bytes())
    tool = next(t for t in pinned["tools"] if t["name"] == "create_order")
    edited = deepcopy(tool)
    edited["description"] = ""
    edited["annotations"]["readOnlyHint"] = True
    edited["inputSchema"]["$defs"]["OrderSide"]["enum"].remove("SELL")
    edited["inputSchema"]["properties"]["price"]["default"] = 1
    edited["outputSchema"] = {"type": "object", "required": "orderId"}
    review = Review()
    args = json.loads((ROOT / "evals/smoke.json").read_bytes())["create_order"]
    check_tool(review, edited, tool, args)
    assert "empty description" in review.errors
    assert "annotations inconsistent with order access" in review.errors
    assert "enum differs from the public SDK: OrderSide" in review.errors
    assert "invalid default for price" in review.errors
    assert "outputSchema invalid: SchemaError" in review.errors


@pytest.mark.parametrize("ref", ["#/$defs/Missing", "https://example.invalid/schema"])
def test_contract_flags_unresolved_optional_reference(ref: str) -> None:
    review = Review()
    schema = {"type": "object", "properties": {"unused": {"$ref": ref}}}
    assert schema_validator(review, "inputSchema", schema) is None
    assert review.errors


def test_contract_catches_wrong_values_even_when_open_schema_passes() -> None:
    expected = expectations()["get_price"]
    result = {
        "structuredContent": {**expected[1], "lastPrice": "1"},
        "content": [{"type": "text", "text": "{}"}],
    }
    review = Review()
    validator = schema_validator(review, "outputSchema", {"type": "object"})
    check_exchange(review, "get_price", result, [], expected, validator)
    assert len(review.errors) == 3
    assert any("SDK route" in message for message in review.errors)
    assert any("structuredContent differs" in message for message in review.errors)
    assert any("text content differs" in message for message in review.errors)


def test_contract_distinguishes_schema_failure_from_fixture_drift() -> None:
    expected = expectations()["get_supported_openapi_version"]
    result = {
        "structuredContent": expected[1],
        "content": [{"type": "text", "text": expected[1]["result"]}],
    }
    review = Review()
    validator = schema_validator(review, "outputSchema", {"type": "object", "required": ["data"]})
    check_exchange(review, "get_supported_openapi_version", result, [], expected, validator)
    assert review.errors == ["structuredContent violates outputSchema"]


def test_validation_cli_returns_failure_and_still_writes_report(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    destination = tmp_path / "failure"

    async def broken(session: Session) -> dict[str, Any]:
        actual: dict[str, Any] = await specification(session)
        actual["tools"][0]["description"] = "Unexpected change"
        return actual

    monkeypatch.setattr("evals.validate.specification", broken)
    monkeypatch.setattr(sys, "argv", ["evals", "validate", "--output", str(destination)])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 1
    report = json.loads((destination / "contracts.json").read_bytes())
    assert report["errors"] == 2
    assert report["modes"]["live_orders"]["summary"]["passed"] == 45


def test_optional_window_is_bounded_and_records_actual_query(tmp_path: Path) -> None:
    trace = tmp_path / "trace"
    transport = FixtureTransport(trace=trace)
    path = API + "/api/v1/stocks/005930/investor-trading"
    assert transport(httpx.Request("GET", path + "?count=1")).status_code == 200
    assert json.loads(trace.read_bytes())["query"] == {"count": "1"}
    for query in ["count=0", "count=101", "count=1&count=2", "count=1&cursor=1", "limit=1"]:
        with pytest.raises(RuntimeError, match="No matching"):
            transport(httpx.Request("GET", path + "?" + query))
    with pytest.raises(RuntimeError, match="No matching"):
        transport(httpx.Request("POST", path + "?count=1"))


@pytest.mark.parametrize("mock_orders", [False, True])
async def test_split_stock_reads_return_the_same_records_as_the_batch(*, mock_orders: bool) -> None:
    symbols = ["005930", "000660"]
    async with open_session(mock_orders=mock_orders) as session:
        split = [await call(session, "get_stock", symbol=symbol) for symbol in symbols]
        batch = await call(session, "get_stocks", symbols=symbols)
        single = await call(session, "get_stocks", symbols=["000660"])
        assert split == batch["result"]
        assert [stock["isinCode"] for stock in split] == ["TEST005930", "TEST000660"]
        assert single["result"] == [split[1]]
        assert [r["query"] for r in session.requests()] == [
            {"symbols": value} for value in [*symbols, ",".join(symbols), "000660"]
        ]


def test_single_stock_fixture_requires_exact_request() -> None:
    transport = FixtureTransport(mock_orders=True)
    path = API + "/api/v1/stocks?symbols=000660"
    for request in (
        httpx.Request("GET", path + "&symbols=000660"),
        httpx.Request("GET", path + "&status=ACTIVE"),
        httpx.Request("GET", path + ",005930"),
        httpx.Request("GET", path + "1"),
        httpx.Request("GET", path, headers={"X-Tossinvest-Account": "7"}),
        httpx.Request("POST", path),
    ):
        with pytest.raises(RuntimeError, match="No matching"):
            transport(request)


async def test_stock_directory_default_status_matches_only_active_kospi() -> None:
    async with open_session() as session:
        default = await call(session, "list_stocks", market="KOSPI", limit=1)
        active = await call(session, "list_stocks", market="KOSPI", limit=1, status="ACTIVE")
        assert active == default
        assert [r["query"] for r in session.requests()] == [
            {"market": "KOSPI"},
            {"market": "KOSPI", "status": "ACTIVE"},
        ]

    transport = FixtureTransport()
    path = API + "/api/v1/stocks/all?"
    for query in (
        "market=KOSPI&status=DELISTED",
        "market=KOSPI&status=SCHEDULED",
        "market=KOSDAQ&status=ACTIVE",
        "market=KOSPI&status=ACTIVE&status=ACTIVE",
        "market=KOSPI&status=ACTIVE&securityType=STOCK",
        "market=KOSPI&status=ACTIVE&commonShare=true",
    ):
        with pytest.raises(RuntimeError, match="No matching"):
            transport(httpx.Request("GET", path + query))
