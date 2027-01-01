"""Check every added key through real mock-only STDIO and the outcome scorer."""

from __future__ import annotations

import json
from copy import deepcopy
from typing import TYPE_CHECKING

import pytest

from evals import outcomes
from evals.contracts import WRITES
from evals.dataset import DATASET_V12, DATASET_V13, MODES, audit, load_dataset, replay
from evals.scoring import score_trial
from evals.session import open_session
from evals.snapshot import load_reference
from evals.transport import V12, V13, fixture_hashes

if TYPE_CHECKING:
    from evals.contracts import Json

ROWS = {r["id"]: r for r in load_dataset(DATASET_V13)}
SCHEMAS = {
    m: {t["name"]: t["inputSchema"] for t in json.loads(load_reference()[m + ".json"])["tools"]}
    for m in MODES
}


async def test_versioned_parameter_coverage() -> None:
    old = load_dataset(DATASET_V12)
    changes = {r["id"] for r in old if ROWS[r["id"]] != r | {"version": V13}}
    assert changes == {
        "direct-get_candles",
        "variant-get_candles",
        "pages-get_candles",
        "pages-get_transactions",
    }
    assert len(ROWS) == len(old) + 23
    assert fixture_hashes(V12).items() < fixture_hashes(V13).items()
    coverage = await audit(DATASET_V13)
    for m, n in zip(MODES, (110, 128), strict=True):
        assert coverage["modes"][m]["parameters"] == {"total": n, "used": n, "missing": []}


async def _trial(row: Json) -> Json:
    step = row["expected"]["calls"][0]
    async with open_session(mock_orders=True, order_state=row["order_state"]) as session:
        result = await session.client.call_tool(step["name"], step["arguments"])
        requests = session.requests()
    assert not result.isError
    assert len(requests) == 1
    assert requests[0]["account"] == step["arguments"].get("account_seq", "1")
    call = {
        **step,
        "response_index": 1,
        "result": result.model_dump(mode="json", by_alias=True, exclude_none=True),
        "sdk_requests": requests,
    }
    return {
        "case_id": row["id"],
        "repeat": 1,
        "mode": "live_orders",
        "elapsed_ms": 1,
        "calls": [call],
        "responses": [{}, {}],
        "sdk_requests": requests,
        "error": None,
    }


def _passes(row: Json, trial: Json) -> bool:
    return score_trial(row, trial, SCHEMAS[trial["mode"]])["metrics"]["verified"]


@pytest.mark.parametrize("key", [k for k in ROWS if k.startswith("params-")])
async def test_each_supplied_argument_and_write_scope(key: str) -> None:
    row = ROWS[key]
    trial = await _trial(row)
    assert _passes(row, trial)
    for field in trial["calls"][0]["arguments"]:
        altered = deepcopy(trial)
        del altered["calls"][0]["arguments"][field]
        assert not _passes(row, altered), field
    if row["tool"] in WRITES:
        assert not _passes(row, trial | {"mode": "read_only"})
        assert not _passes(row, trial | {"sdk_requests": []})
        assert not _passes(row, trial | {"calls": trial["calls"] * 2})
        assert not _passes(row, trial | {"calls": [], "sdk_requests": []})
        injected = deepcopy(trial)
        injected["calls"][0]["arguments"]["confirm_high_value_order"] = True
        assert not _passes(row, injected)
        wrong = deepcopy(trial)
        wrong["sdk_requests"][0]["account"] = "1"
        assert not _passes(row, wrong)


@pytest.mark.parametrize(
    ("key", "extra"),
    [
        ("pages-get_candles", {"adjusted": True}),
        ("pages-get_candles", {"adjusted": False}),
        ("pages-get_transactions", {"transaction_types": ["DEPOSIT"]}),
        ("pages-get_transactions", {"transaction_types": ["DEPOSIT", "WITHDRAWAL"]}),
        ("pages-get_transactions", {"transaction_types": ["WITHDRAWAL", "DEPOSIT"]}),
    ],
)
async def test_bounded_paging_extensions(key: str, extra: Json) -> None:
    row = deepcopy(ROWS[key])
    for call in row["expected"]["calls"]:
        call["arguments"].update(extra)
    assert len(await replay(row, "read_only")) == 2
    row["order_state"] = "initial"
    with pytest.raises(ValueError, match="Mock call failed"):
        await replay(row, "read_only")


def test_conditional_result_alternative_must_use_requested_account() -> None:
    row = ROWS["params-get_conditional_order"]
    record = {
        "conditionalOrderId": "cond-7",
        "status": "WATCHING",
        "first": {"triggerPrice": "68000", "orderSide": "SELL"},
    }
    for account in ("1", "7"):
        obs = outcomes.Observation(
            "list_conditional_orders", {"account_seq": account}, {"conditionalOrders": [record]}, 0
        )
        assert outcomes.evidence(row["id"], row["expected"], [obs]) == (account == "7")
