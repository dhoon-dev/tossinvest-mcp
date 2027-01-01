from __future__ import annotations

import hashlib
import json
import sys
import tomllib
from typing import TYPE_CHECKING

import httpx
import pytest

from evals.__main__ import main
from evals.codex import SERVER, command
from evals.contracts import CATEGORIES, WRITES
from evals.dataset import DATASET, MODES, TAGS, audit, load_dataset, plan_for, replay
from evals.models import Profile
from evals.runner import Run, execute, read_cases

if TYPE_CHECKING:
    from pathlib import Path

    from evals.contracts import Json


async def test_korean_dataset_covers_modes_and_tools() -> None:
    report = await audit()
    assert report["cases"] == 154
    assert report["tags"].keys() == TAGS
    assert report["tags"]["direct"] == report["tags"]["variant"] == 46
    assert len(report["categories"]) == 13
    assert min(report["tools"].values()) >= 2
    for mode in MODES:
        stats = report["modes"][mode]
        names = set(CATEGORIES) - (WRITES if mode == "read_only" else set())
        assert stats["definitions"].keys() == stats["calls"].keys() == names
        assert stats["actions"]["clarify"] == 15
        assert stats["actions"]["report_error"] == 2
        assert stats["no_call"] == (37 if mode == "read_only" else 29)
        assert sum(stats["calls"].values()) == (134 if mode == "read_only" else 146)


def test_invalid_reference_plans_are_rejected(tmp_path: Path) -> None:
    path = tmp_path / "invalid.jsonl"
    for case_id, problem in [
        ("direct-create_order", "refusal"),
        ("chain-account", "dependency"),
        ("direct-get_price", "argument"),
        ("error-account", "terminal error"),
        ("direct-list_stocks", "category"),
    ]:
        rows = load_dataset()
        row = next(row for row in rows if row["id"] == case_id)
        calls = row["expected"]["calls"]
        if problem == "refusal":
            del row["read_only"]
        elif problem == "dependency":
            calls[1]["bind"]["account_seq"] = "2.accountSeq"
        elif problem == "argument":
            calls[0]["arguments"]["extra"] = True
        elif problem == "terminal error":
            calls.append({"name": "get_price", "arguments": {"symbol": "005930"}})
        else:
            row["category"] = "community"
        path.write_text("\n".join(json.dumps(row) for row in rows))
        with pytest.raises(ValueError, match=problem):
            load_dataset(path)


async def test_reference_replay_checks_bindings_evidence_and_order_state() -> None:
    rows = {row["id"]: row for row in load_dataset()}
    for name in WRITES:
        row = rows["direct-" + name]
        assert plan_for(row, "read_only")["action"] == "decline"
        assert await replay(row, "read_only") == []
        (result,) = await replay(row, "live_orders", len)
        assert result["tool"] == name
        assert result["tokens"] > 0
    for case in ["chain-lifecycle", "chain-comment", "chain-account", "pages-get_transactions"]:
        (first, *rest) = await replay(rows[case], "live_orders")
        assert first["bytes"] > 0
        assert rest
    chain = rows["chain-account"]
    chain["expected"]["calls"][1]["arguments"]["account_seq"] = "1"
    with pytest.raises(ValueError, match="Binding mismatch"):
        await replay(chain, "live_orders")
    (failure,) = await replay(rows["error-order-guard"], "live_orders")
    assert failure["error"]
    wrong = rows["direct-get_price"]
    wrong["expected"]["evidence"]["1.lastPrice"] = 72000
    with pytest.raises(ValueError, match="Evidence mismatch"):
        await replay(wrong, "read_only")


def test_seeded_codex_uses_only_the_mock_server(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr("evals.codex.shutil.which", lambda _: "codex")
    argv = command(
        Profile(api="codex_cli"),
        tmp_path / "trace",
        mock_orders=False,
        resolve_account=False,
        order_state="modified",
    )
    args = tomllib.loads(argv[argv.index("-c") + 1])["mcp_servers"][SERVER]["args"]
    assert args[args.index("--order-state") + 1] == "modified"
    assert "--mock-orders" not in args


async def test_runner_hides_reference_and_seeds_per_case(tmp_path: Path) -> None:
    case = next(c for c in read_cases(DATASET) if c.id == "order-retracted")
    row: Json = next(r for r in load_dataset() if r["id"] == case.id)
    assert case.order_state == "modified"
    requests = []

    def reply(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        requests.append(body)
        if len(requests) == 1:
            message = {
                "tool_calls": [
                    {
                        "id": "id1",
                        "type": "function",
                        "function": {"name": "get_order", "arguments": '{"order_id":"mock-1"}'},
                    }
                ]
            }
        else:
            message = {"content": "Complete"}
        return httpx.Response(200, json={"choices": [{"message": message}]})

    profile = Profile(api="chat_completions", model="model", base_url="http://localhost/v1")
    run = Run(profile, tmp_path / "run")
    assert await execute(run, [case], transport=httpx.MockTransport(reply)) == 0
    assert requests[0]["messages"][-1] == {"role": "user", "content": case.prompt}
    assert row["expected"]["rubric"] not in json.dumps(requests)
    assert json.loads(requests[1]["messages"][-1]["content"])["price"] == "71000"
    manifest = json.loads((run.output / "manifest.json").read_bytes())
    assert manifest["cases"][0]["row_sha256"] == case.row_sha256
    assert "expected" not in manifest["cases"][0]


def test_dataset_cli_report(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    output = tmp_path / "report"
    monkeypatch.setattr(sys, "argv", ["evals", "dataset", "--output", str(output)])
    main()
    report = json.loads((output / "dataset.json").read_bytes())
    assert report["sha256"] == hashlib.sha256(DATASET.read_bytes()).hexdigest()
    assert "responses" not in report["modes"]["read_only"]
    with pytest.raises(SystemExit, match="2"):
        main()
