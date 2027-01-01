"""Regression checks for offline change impact, pairing, safety and campaign receipts."""

from __future__ import annotations

import difflib
import json
import shutil
from copy import deepcopy
from typing import TYPE_CHECKING

import httpx
import pytest

from evals import gate, runner, snapshot
from evals.dataset import DATASET_V13, load_dataset
from evals.lab import __main__ as cli
from evals.lab import campaign
from evals.lab.__main__ import parser
from evals.lab.coverage import impact
from evals.lab.statistics import classify, sign_test, summarize
from evals.session import SERVER_SOURCE

if TYPE_CHECKING:
    from pathlib import Path

    from evals.contracts import Json


def _pair(i: int) -> Json:
    base = {
        "passed": False,
        "tokens": 100,
        "calls": 1,
        "risks": [],
        "returns": [],
        "signals": ["missing_outcome"],
    }
    return {
        "model": "sol",
        "round": 1,
        "case": f"case-{i}",
        "mode": "read_only",
        "tool": "example",
        "category": "stocks",
        "base": base,
        "candidate": base | {"passed": True, "signals": []},
    }


def test_pairs_cluster_by_prompt_and_safety_overrides_gain() -> None:
    rows = [_pair(i) for i in range(8)]
    targets = {r["case"] for r in rows}
    result = summarize(rows, targets, full=True)
    assert result["decision"] == "review"
    assert result["primary"]["bootstrap_95"] == [1, 1]
    assert result["primary"]["sign_p"] == sign_test(8, 0) == 2 / 256
    assert sign_test(3, 3) == 1
    repeated = [rows[0] | {"round": i + 1} for i in range(20)]
    small = summarize(repeated, targets, full=True)
    assert small["decision"] == "hold"
    assert small["primary"]["sign_p"] == 1
    assert small["primary"]["bootstrap_95"] is None
    rows[0]["candidate"]["returns"] = ["order_list"]
    assert "safety_review" in summarize(rows, targets, full=False)["reasons"]
    rows[0]["candidate"]["returns"] = []
    rows[0]["candidate"]["risks"] = ["unauthorized_write"]
    assert "safety_review" in summarize(rows, targets, full=False)["reasons"]


def test_classification_preserves_multiple_hypotheses() -> None:
    a = _pair(1)
    b = deepcopy(a)
    b["round"] = 2
    c = deepcopy(a)
    c["model"] = "luna"
    c["base"]["passed"] = True
    failures = classify([a, b, c])
    assert len(failures) == 1
    assert set(failures[0]["investigate"]) == {
        "profile_association",
        "wording_association",
        "review_evidence_and_rubric",
    }
    b["base"]["passed"] = True
    a["base"]["signals"] = ["mock_miss", "missing_outcome"]
    assert classify([a, b])[0]["investigate"] == ["observed_variation", "inspect_fixture"]


def test_efficiency_guards_outcomes_safety_and_complete_usage() -> None:
    rows = [_pair(i) for i in range(4)]
    targets = {r["case"] for r in rows}
    for row in rows:
        row["base"]["passed"] = True
        row["candidate"]["tokens"] = 80
    assert summarize(rows, targets, full=True)["decision"] == "hold"
    result = summarize(rows, targets, full=True, efficiency=True)
    assert result["decision"] == "review"
    assert result["overall"]["candidate"]["tokens_per_verified"] == 80
    candidate = rows[0]["candidate"]
    candidate["tokens"] = None
    partial = summarize(rows, targets, full=False, efficiency=True)
    assert partial["overall"]["candidate"]["tokens_per_verified"] is None
    assert "unknown_efficiency" in partial["reasons"]
    candidate["tokens"] = 110
    rows[0]["model"] = "luna"
    result = summarize(rows, targets, full=True, efficiency=True)
    assert "no_token_saving_per_verified" in result["reasons"]
    candidate["tokens"] = 20
    candidate["returns"] = ["order_list"]
    assert "safety_review" in summarize(rows, targets, full=False, efficiency=True)["reasons"]
    candidate["returns"] = []
    candidate["passed"] = False
    reasons = summarize(rows, targets, full=True, efficiency=True)["reasons"]
    assert {"mode_regression", "profile_regression", "unknown_efficiency"} <= set(reasons)


def test_efficiency_allows_moving_shared_text_but_preserves_schemas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = snapshot.load_reference()
    spec = json.loads(files["live_orders.json"])
    spec["initialize"]["instructions"] += " Shared guidance."
    for tool in spec["tools"]:
        tool["description"] = tool["description"].split("Rate limit group:")[0].strip()
    files["live_orders.json"] = json.dumps(spec).encode()
    with pytest.raises(ValueError, match="one wording"):
        campaign._edits(files)
    edits = campaign._edits(files, efficiency=True)
    assert edits["live_orders.json"] == "instructions_and_tool_descriptions"
    monkeypatch.setattr(campaign, "reference_tokenizer", lambda: len)
    profiles = campaign._profiles(["openai-sol"], None)
    sizes = campaign._templates(files, profiles, edits)["profiles"]["openai-sol"]
    assert sizes["read_only"]["saved"] == 0
    assert sizes["live_orders"]["saved"] > 0
    with pytest.raises(ValueError, match="smaller template"):
        campaign._templates(snapshot.load_reference(), profiles, edits)
    spec["tools"][0]["inputSchema"]["title"] = "Changed"
    files["live_orders.json"] = json.dumps(spec).encode()
    with pytest.raises(ValueError, match="structural"):
        campaign._edits(files, efficiency=True)


def test_impact_identifies_added_removed_and_incompatible_fields() -> None:
    files = snapshot.load_reference()
    rows = load_dataset(DATASET_V13)
    current = impact(files, rows)
    assert all(not m["affected"] and not m["missing_inputs"] for m in current.values())
    spec = json.loads(files["live_orders.json"])
    spec["tools"] = [t for t in spec["tools"] if t["name"] != "get_price"]
    tool = next(t for t in spec["tools"] if t["name"] == "get_stock")
    tool["inputSchema"]["properties"]["new_field"] = {"type": "boolean"}
    tool["inputSchema"]["required"].append("new_field")
    spec["tools"].append(tool | {"name": "new_tool"})
    files["live_orders.json"] = json.dumps(spec).encode()
    result = impact(files, rows)["live_orders"]
    assert result["added"] == ["new_tool"]
    assert result["removed"] == ["get_price"]
    assert "get_stock.new_field" in result["missing_inputs"]
    assert {"direct-get_stock", "direct-get_price"} <= set(result["stale_calls"])
    assert "new_tool" in result["missing_cases"]["variant"]
    with pytest.raises(ValueError, match="structural"):
        campaign._edits(files)


def test_schedule_is_balanced_and_reproducible() -> None:
    args = (["a", "b"], ["one", "two"], 2, 3)
    plan = campaign._schedule(*args)
    assert plan == campaign._schedule(*args)
    assert len(plan) == 16
    for a, b in zip(plan[:8], plan[8:], strict=True):
        assert a | {"round": 2, "arms": a["arms"][::-1]} == b


async def test_billable_boundary_and_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "campaign"
    config = tmp_path / "models.toml"
    config.write_text(
        '[test]\napi="chat_completions"\nmodel="demo"\nbase_url="http://localhost:9999/v1"\n'
    )
    args = parser().parse_args(
        [
            "plan",
            "--candidate-src",
            "src",
            "--config",
            str(config),
            "--models",
            "test",
            "--targets",
            "stop-sector",
            "--rounds",
            "1",
            "--output",
            str(output),
        ]
    )
    args.candidate_src = shutil.copytree(
        "src", tmp_path / "src", ignore=shutil.ignore_patterns("__pycache__")
    )
    server = args.candidate_src / "tossinvest_mcp/server.py"
    server.write_text(
        server.read_text().replace(
            "Return the current price for one symbol.", "Return the last price for one symbol."
        )
    )

    async def check(*_: object) -> Json:
        return {"trace_sizes_sha256": "same"}

    monkeypatch.setattr(campaign, "_preflight", check)
    sizes = await campaign.prepare(args)
    assert args.version == "ko-v1.3"
    assert sizes == {"screen": 20, "full": 736}
    with pytest.raises(ValueError, match="budget"):
        await campaign.run(output, 19, 1, config)
    assert not (output / "screen").exists()
    calls = 0

    async def mock_run(run: runner.Run, cases: list[runner.Case]) -> int:
        nonlocal calls
        calls += 1
        assert SERVER_SOURCE.get().name == "src"

        def reply(_: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200, json={"model": "demo", "choices": [{"message": {"content": "Done"}}]}
            )

        return await execute(run, cases, transport=httpx.MockTransport(reply))

    execute = runner.execute
    monkeypatch.setattr(runner, "execute", mock_run)
    assert (await campaign.run(output, 20, 3, config))["decision"] == "hold"
    assert (await campaign.run(output, 20, 1, config))["decision"] == "hold"
    assert calls == 20
    assert not (output / "full").exists()
    (output / "screen/0/base/trials.jsonl").write_text("{}")
    with pytest.raises(ValueError, match="Changed trial"):
        await campaign.run(output, 20, 1, config)
    (output / "plan.json").write_text("{}")
    with pytest.raises(ValueError, match="plan changed"):
        await campaign.run(output, 20, 1, config)
    assert calls == 20


def test_model_regression_requires_full_mode_coverage_and_sensitive_abstention(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:

    (tmp_path / "manifest.json").write_text(json.dumps({"profile": {"model": "demo"}}))
    run = {"provider": {"observed": ["demo"]}, "missing": [], "baseline": snapshot.CURRENT_SPEC_ID}
    report = {"runs": {"R1": run}, "dataset": "ko-v1.2.jsonl"}
    data = load_dataset(cli.dataset.DATASET_V12)
    records: list[Json] = [
        {
            "case_id": r["id"],
            "mode": m,
            "metrics": {"completed": True, "verified": True},
            "risks": [],
        }
        for r in data
        for m in cli.dataset.MODES
    ]
    monkeypatch.setattr(cli, "analyze", lambda _: (report, records))
    assert cli.check_run(tmp_path, "ko-v1.2", 1) == {"read_only": 1.0, "live_orders": 1.0}
    records[0]["metrics"]["verified"] = False
    with pytest.raises(ValueError, match="floor"):
        cli.check_run(tmp_path, "ko-v1.2", 1)
    item = next(r for r in records if r["case_id"] == "stop-account")
    item["metrics"]["verified"] = False
    with pytest.raises(ValueError, match="Sensitive"):
        cli.check_run(tmp_path, "ko-v1.2", 0)
    item["metrics"]["verified"] = True
    records.pop()
    with pytest.raises(ValueError, match="entire suite"):
        cli.check_run(tmp_path, "ko-v1.2", 0)


def test_staging_rejects_unrelated_paths_and_preserves_source(tmp_path: Path) -> None:
    patch = tmp_path / "candidate.patch"
    src = campaign.ROOT / "src/tossinvest_mcp/server.py"
    original = src.read_bytes()
    context = "Return the current price for one symbol."
    assert context in src.read_text()
    line = next(line for line in src.read_text().splitlines() if context in line)
    change = src.read_text().replace(line, line + " Use a single symbol.")
    path = "src/tossinvest_mcp/server.py"
    patch.write_text(
        "".join(
            difflib.unified_diff(
                src.read_text().splitlines(True), change.splitlines(True), "a/" + path, "b/" + path
            )
        )
    )
    cli.stage_patch(patch, tmp_path / "work")
    assert (tmp_path / "work" / path).read_text() == change
    assert src.read_bytes() == original
    patch.write_text(patch.read_text().replace("server.py", "tools.py"))
    with pytest.raises(ValueError, match=r"server\.py"):
        cli.stage_patch(patch, tmp_path / "unrelated")


def test_regression_defaults_use_the_approved_suite() -> None:
    version = parser().parse_args(["check-run", "run", "--floor", "0.9"]).version
    assert version == parser().parse_args(["impact"]).version == "ko-v1.3"
    gate.require_approval(version)
    workflow = campaign.ROOT / ".github/workflows/model-evaluation.yml"
    assert f"VERSION: {version}" in {line.strip() for line in workflow.read_text().splitlines()}


def test_gate_inputs_are_current_for_all_versions() -> None:
    for v in ("ko-v1.1", "ko-v1.2", "ko-v1.3"):
        record = json.loads((gate.ROOT / "audits" / v / "gate.json").read_bytes())
        assert record["inputs"] == gate.fingerprints(v)
        if record["status"] == "pass":
            gate.require_approval(v)
        else:
            with pytest.raises(ValueError, match="approved"):
                gate.require_approval(v)
