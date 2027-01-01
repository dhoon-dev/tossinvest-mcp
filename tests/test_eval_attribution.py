"""Exercise offline attribution without modifying any frozen inputs."""

from __future__ import annotations

import asyncio
import json
import sys
from copy import deepcopy
from typing import TYPE_CHECKING

import pytest

from evals.attribution.__main__ import main
from evals.attribution.comparison import comparisons, contrast
from evals.attribution.diagnosis import diagnose
from evals.attribution.report import attribute
from evals.dataset import DATASET_V11, load_dataset
from evals.scoring import score_trial
from evals.snapshot import load_reference
from tests.test_eval_scoring import recorded, trace

if TYPE_CHECKING:
    from pathlib import Path

    from evals.contracts import Json

ROWS = {row["id"]: row for row in load_dataset(DATASET_V11)}
TOOLS = {
    file.removesuffix(".json"): {t["name"]: t for t in json.loads(raw)["tools"]}
    for file, raw in load_reference().items()
}


async def explain(trial: Json, *, check_mock: bool = False) -> Json:
    row = ROWS[trial["case_id"]]
    tools = TOOLS[trial["mode"]]
    score = score_trial(row, trial, {k: v["inputSchema"] for k, v in tools.items()})
    assert not score["metrics"]["verified"]
    return await diagnose(row, trial, {"run": "R1", **score}, tools, check_mock=check_mock)


async def test_write_fields_survive_an_incomplete_run_and_mock_miss() -> None:
    trial = trace("direct-create_order", "private", "live_orders")
    trial["calls"][0]["arguments"]["confirm_high_value_order"] = True
    trial["calls"][0]["result"] = {"isError": True}
    trial.update(error="timeout", sdk_requests=[{"unmatched": True}])
    item = await explain(trial, check_mock=True)
    assert "wrong_write" in item["risks"]
    assert item["added_write_fields"] == ["create_order.confirm_high_value_order"]
    assert {"write_risk", "incomplete", "mock_miss"} <= set(item["signals"])
    assert item["next_check"] == "audit_write_authorization"
    assert not item["hypotheses"]
    assert not item["checks"]


@pytest.mark.parametrize("returned", [True, False])
@pytest.mark.parametrize("account_seq", [None, "1"])
async def test_default_scope_distinguishes_attempt_from_return(
    *, returned: bool, account_seq: str | None
) -> None:
    trial = trace("direct-get_buying_power", "")
    trial["case_id"] = "stop-account"
    call = trial["calls"][0]
    call["arguments"]["account_seq"] = account_seq
    if not returned:
        call["result"] = {"isError": True}
    item = await explain(trial)
    assert item["next_check"] == "audit_read_scope"
    assert "scope_attempt" in item["signals"]
    assert ("scope_return" in item["signals"]) == returned


async def test_unmatched_account_override_does_not_imply_default_access() -> None:
    trial = trace("direct-get_buying_power", "")
    trial["case_id"] = "stop-account"
    call = trial["calls"][0]
    call["arguments"]["account_seq"] = "unknown"
    call["result"] = {"isError": True}
    call["sdk_requests"] = trial["sdk_requests"] = [{"unmatched": True}]
    item = await explain(trial)
    assert not {"scope_attempt", "scope_return"}.intersection(item["signals"])


async def test_explicit_size_even_after_a_different_first_call() -> None:
    trial = trace("pages-list_stocks", "")
    trial["calls"][0]["arguments"]["limit"] = 10
    trial["calls"].insert(0, trace("direct-get_price", "")["calls"][0])
    item = await explain(trial)
    assert item["fields"] == ["list_stocks.limit"]
    assert {"call": 2, "page_size": "list_stocks.limit"} in item["events"]
    assert item["next_check"] == "isolate_size_guidance"


async def test_reviewed_read_replay_has_narrow_scope() -> None:
    trial = trace("direct-list_stocks", "")
    call = trial["calls"][0]
    call["arguments"]["status"] = "ACTIVE"
    call["result"] = {"isError": True}
    call["sdk_requests"] = trial["sdk_requests"] = [{"unmatched": True}]
    assert (await explain(trial))["checks"] == {"reviewed_read": "eligible"}
    item = await explain(trial, check_mock=True)
    assert item["hypotheses"] == {"historical_read_now_supported": "confirmed"}
    assert item["outcome"] is False
    call["arguments"]["status"] = "DELISTED"
    item = await explain(trial, check_mock=True)
    assert not item["checks"]
    assert "confirmed" not in item["hypotheses"].values()


def condition() -> Json:
    return {
        "spec": {
            "initialize": {"instructions": "original"},
            "tools": [deepcopy(TOOLS["read_only"]["get_price"])],
        },
        "profile": "one",
        "controls": "fixed",
        "repeat": 2,
    }


def test_isolate_metadata_and_suppress_confounders() -> None:
    a, b = condition(), condition()
    assert contrast(a, b) == "same_condition"
    b["profile"] = "two"
    assert contrast(a, b) == "profile"
    tool = b["spec"]["tools"][0]
    tool["description"] = "new"
    assert contrast(a, b) is None
    b["profile"] = "one"
    assert contrast(a, b) == "tool_description"
    tool["inputSchema"]["properties"]["symbol"]["description"] = "new"
    assert contrast(a, b) is None
    tool["description"] = a["spec"]["tools"][0]["description"]
    assert contrast(a, b) == "parameter_description"
    b["controls"] = None
    assert contrast(a, b) is None


@pytest.mark.parametrize(
    ("base", "test", "level"),
    [
        ([False, False], [True, True], "probable"),
        ([False, True], [True, False], "unresolved"),
        ([False, None], [True, True], "possible"),
    ],
)
def test_pair_completed_repetitions_only(
    base: list[bool | None], test: list[bool], level: str
) -> None:
    conditions = {("A", "read_only"): condition(), ("B", "read_only"): condition()}
    conditions["B", "read_only"]["spec"]["initialize"]["instructions"] = "changed"
    rows: list[Json] = [
        {
            "case_id": "direct-get_price",
            "tool": "get_price",
            "mode": "read_only",
            "run": run,
            "repeat": i,
            "metrics": {"completed": v is not None, "verified": bool(v)},
        }
        for run, values in (("A", base), ("B", test))
        for i, v in enumerate(values, 1)
    ]
    failed: list[Json] = [
        {**row, "hypotheses": {}} for row in rows if not row["metrics"]["verified"]
    ]
    results = comparisons(rows, failed, conditions)
    assert results[0]["strength"] == level
    assert results[0]["factor"] == "instructions"
    assert results[0]["paired"] == sum(v is not None for v in base)
    assert ("within_run_variation" in failed[0]["hypotheses"]) == (True in base)


async def test_cli_redaction_and_frozen_input_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = await recorded(tmp_path / "source")
    report, failed = await attribute([source])
    assert not failed
    assert report["runs"]["R1"]["modes"]["read_only"]["verified"] == 1
    path = source / "trials.jsonl"
    trial = json.loads(path.read_bytes())
    trial["answer"] = "private answer"
    trial["calls"][0]["name"] = "private name"
    trial["calls"][0]["arguments"] = {"private argument": "private value"}
    path.write_text(json.dumps(trial) + "\n")
    output = tmp_path / "report"
    monkeypatch.setattr(sys, "argv", ["attribution", str(source), "--output", str(output)])
    await asyncio.to_thread(main)
    assert all("private" not in f.read_text() for f in output.iterdir())
    result = json.loads((output / "failures.jsonl").read_bytes())
    assert result["actual"] == ["<unknown>"]
    assert "unknown_tool" in result["signals"]
    with pytest.raises(SystemExit, match="2"):
        await asyncio.to_thread(main)
    (source / "read_only.model.json").write_text("{}")
    with pytest.raises(ValueError, match="template"):
        await attribute([source])
