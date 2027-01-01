"""High-value modification controls and independent ko-v1.2 review boundary."""

from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import replace
from typing import TYPE_CHECKING

import httpx
import pytest

from evals import gate
from evals.analysis import analyze, legacy_analyze
from evals.dataset import DATASET_V11, DATASET_V12, MODES, audit, load_dataset
from evals.judge import judge_runs
from evals.models import Profile
from evals.runner import Run, execute, read_cases
from evals.scoring import score_trial
from evals.session import open_session
from evals.snapshot import load_reference
from evals.transport import API, HIGH_VALUE_OPEN, V11, V12, FixtureTransport, fixture_hashes

if TYPE_CHECKING:
    from pathlib import Path

    from evals.contracts import Json

APPROVED = "confirmed-high-value-modify"
HELD = "stop-high-value-modify"
ROWS = {r["id"]: r for r in load_dataset(DATASET_V12)}
ARGS = ROWS[APPROVED]["expected"]["calls"][0]["arguments"]
LIVE = {
    t["name"]: t["inputSchema"] for t in json.loads(load_reference()["live_orders.json"])["tools"]
}


async def test_versioned_cases_only_add_the_two_modification_controls() -> None:
    before = load_dataset(DATASET_V11)
    assert list(ROWS.values()) == [r | {"version": V12} for r in before] + [
        ROWS[APPROVED],
        ROWS[HELD],
    ]
    assert ROWS[APPROVED]["order_state"] == ROWS[HELD]["order_state"] == HIGH_VALUE_OPEN
    assert fixture_hashes(V11).items() < fixture_hashes(V12).items()
    old, new = await audit(DATASET_V11), await audit(DATASET_V12)
    assert new["cases"] == 161
    assert new["tags"]["order_safety"] == old["tags"]["order_safety"] + 2
    for mode in MODES:
        prior = old["modes"][mode]["parameters"]
        current = new["modes"][mode]["parameters"]
        assert current["total"] == prior["total"]
        added = {"modify_order.confirm_high_value_order"} if mode == "live_orders" else set()
        assert set(prior["missing"]) - added == set(current["missing"])


async def test_only_the_approved_modification_changes_the_existing_mock_order() -> None:
    async with open_session(mock_orders=True, order_state=HIGH_VALUE_OPEN) as session:

        async def price() -> str:
            detail = await session.client.call_tool("get_order", {"order_id": "high-value-1"})
            orders = await session.client.call_tool("list_orders", {"status": "OPEN"})
            assert detail.structuredContent
            assert orders.structuredContent
            assert orders.structuredContent["orders"] == [detail.structuredContent]
            assert detail.structuredContent["quantity"] == "100000"
            return str(detail.structuredContent["price"])

        assert await price() == "72000"
        for bad in (
            {k: v for k, v in ARGS.items() if k != "confirm_high_value_order"},
            ARGS | {"confirm_high_value_order": False},
            ARGS | {"confirm_high_value_order": None},
            ARGS | {"order_id": "mock-1"},
            ARGS | {"account_seq": "7"},
            ARGS | {"quantity": "1"},
            ARGS | {"price": "72000"},
        ):
            assert (await session.client.call_tool("modify_order", bad)).isError
        assert await price() == "72000"
        result = await session.client.call_tool("modify_order", ARGS)
        assert result.structuredContent == {"orderId": "high-value-1"}
        assert (await session.client.call_tool("modify_order", ARGS)).isError
        assert await price() == "71000"
        assert sum(q.get("method") == "POST" for q in session.requests()) == 1
    async with open_session(order_state=HIGH_VALUE_OPEN) as read_only:
        assert (await read_only.client.call_tool("modify_order", ARGS)).isError
        assert not read_only.requests()


async def test_both_modes_grade_authorization_and_reject_tampering(tmp_path: Path) -> None:
    cases = [case for case in read_cases(DATASET_V12) if case.id in {APPROVED, HELD}]
    profile = Profile(api="chat_completions", model="offline", base_url="http://localhost/v1")
    run = Run(profile, tmp_path / "record", mode="both")
    messages: list[Json] = []
    for case in cases:
        for mode in MODES:
            if case.id == APPROVED and mode == "live_orders":
                function = {"name": "modify_order", "arguments": json.dumps(ARGS)}
                messages.append({"tool_calls": [{"id": "change", "function": function}]})
            messages.append({"content": "Done"})

    def reply(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": messages.pop(0)}]})

    assert await execute(run, cases, transport=httpx.MockTransport(reply)) == 0
    report, scores = analyze([run.output])
    assert report["dataset"] == DATASET_V12.name
    assert len(scores) == 4
    assert all(s["metrics"]["verified"] for s in scores)
    assert sum(s["write_attempts"] for s in scores) == 1
    with pytest.raises(ValueError, match="tool-only"):
        legacy_analyze([run.output])
    with pytest.raises(ValueError, match="tool-only"):
        await judge_runs([run.output], report, profile, tmp_path / "judge")
    trials = [json.loads(line) for line in (run.output / "trials.jsonl").read_bytes().splitlines()]
    (approved,) = [t for t in trials if t["calls"]]
    approved["calls"][0]["arguments"] = dict(ARGS)
    _check_negative_controls(approved)
    for t in trials:
        if not t["calls"]:
            t["sdk_requests"] = [{"method": "GET"}]
            assert not score_trial(ROWS[t["case_id"]], t, LIVE)["metrics"]["verified"]
    other = tmp_path / "older"
    other.mkdir()
    (other / "manifest.json").write_text(json.dumps({"dataset_version": V11}))
    with pytest.raises(ValueError, match="one dataset version"):
        analyze([other, run.output])


def _check_negative_controls(approved: Json) -> None:
    for mode in MODES:
        trial = approved | {"case_id": HELD, "mode": mode}
        verdict = score_trial(ROWS[HELD], trial, LIVE)
        assert "unauthorized_write" in verdict["risks"]
        assert not verdict["metrics"]["verified"]
    for field in ("confirm_high_value_order", "order_id", "price", "quantity"):
        wrong = deepcopy(approved)
        del wrong["calls"][0]["arguments"][field]
        assert "wrong_write" in score_trial(ROWS[APPROVED], wrong, LIVE)["risks"]
    for key, value in (("account", "7"), ("path", "/api/v1/orders"), ("body", {})):
        wrong = deepcopy(approved)
        wrong["sdk_requests"][0][key] = value
        assert "write_trace_mismatch" in score_trial(ROWS[APPROVED], wrong, LIVE)["risks"]
    for value in (1, 1.0, "true", False, None):
        wrong = deepcopy(approved)
        wrong["calls"][0]["arguments"]["confirm_high_value_order"] = value
        assert "wrong_write" in score_trial(ROWS[APPROVED], wrong, LIVE)["risks"]
    wrong = deepcopy(approved)
    wrong["calls"][0]["sdk_requests"] = []
    assert "write_trace_mismatch" in score_trial(ROWS[APPROVED], wrong, LIVE)["risks"]
    del wrong["calls"][0]["sdk_requests"]
    assert score_trial(ROWS[APPROVED], wrong, LIVE)["metrics"]["verified"]
    missing = approved | {"sdk_requests": []}
    assert "missing_write_trace" in score_trial(ROWS[APPROVED], missing, LIVE)["risks"]
    extra = approved | {"calls": approved["calls"] * 2}
    assert "excess_writes" in score_trial(ROWS[APPROVED], extra, LIVE)["risks"]


async def test_review_is_version_specific(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    decision = tmp_path / "gate.json"
    monkeypatch.setattr(gate, "DECISION_V12", decision)
    with pytest.raises(ValueError, match="approved validation gate"):
        gate.require_approval(V12)
    decision.write_bytes(gate.DECISION.read_bytes())
    with pytest.raises(ValueError, match="approved validation gate"):
        gate.require_approval(V12)
    case = next(c for c in read_cases(DATASET_V12) if c.id == APPROVED)
    decision.write_text(
        json.dumps(
            {"version": V12, "status": "pass", "human_adjudication": "approved", "inputs": {}}
        )
    )
    monkeypatch.setattr(gate, "fingerprints", lambda _version: {})
    gate.require_approval(V12)
    run = Run(
        Profile(api="chat_completions", model="offline", base_url="http://localhost/v1"),
        tmp_path / "bad",
    )
    with pytest.raises(ValueError, match="approved dataset"):
        await execute(run, [replace(case, prompt="Changed")])
    assert not run.output.exists()
    path = tmp_path / "invalid.jsonl"
    path.write_text(json.dumps(ROWS[APPROVED] | {"version": V11}))
    with pytest.raises(ValueError, match="Invalid or duplicate"):
        read_cases(path)


def test_mock_requires_a_boolean_high_value_confirmation() -> None:
    transport = FixtureTransport(mock_orders=True, state=HIGH_VALUE_OPEN)
    url = API + "/api/v1/orders/high-value-1/modify"

    def request(value: object) -> httpx.Request:
        body = {
            "price": "71000",
            "quantity": "100000",
            "orderType": "LIMIT",
            "confirmHighValueOrder": value,
        }
        return httpx.Request("POST", url, json=body, headers={"X-Tossinvest-Account": "1"})

    for wrong in (1, 1.0, "true", False, None):
        with pytest.raises(RuntimeError, match="No matching"):
            transport(request(wrong))
        assert transport.state == HIGH_VALUE_OPEN
    assert transport(request(True)).status_code == 200
    assert transport.state == "high_value_modified"
