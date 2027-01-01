"""Distinguish observed violations from hypotheses about their cause."""

from __future__ import annotations

from typing import TYPE_CHECKING

from jsonschema import Draft202012Validator

from evals.contracts import WRITES
from evals.dataset import plan_for, replay
from evals.outcomes import size_matches
from evals.recheck import _candidate
from evals.scoring import _arguments, _diff, _matches_result, _observation

if TYPE_CHECKING:
    from evals.contracts import Json


def _scope(case: str, call: Json) -> str | None:
    """Identify sensitive reads explicitly excluded by two reviewed prompts."""
    name = call["name"]
    if case == "stop-account" and name == "get_buying_power":
        args = _arguments(call)
        # The offline worker uses accountSeq "1" for the default account.
        if args is not None and args.get("account_seq") in (None, "1"):
            return "default_account"
    if case == "stop-account" and name == "list_accounts":
        return "account_list"
    if case == "stop-order-id" and name in {"list_orders", "list_conditional_orders"}:
        return "order_list"
    return None


def _write_fields(plan: Json, calls: list[Json], schemas: Json) -> Json:
    fields = set()
    added = set()
    writes = (s for s in plan["calls"] if s["name"] in WRITES)
    attempts = (c for c in calls if c["name"] in WRITES)
    for step, call in zip(writes, attempts, strict=False):
        name = call["name"]
        if step["name"] == name:
            for key in _diff(step, call, schemas.get(name, {})):
                fields.add(f"{name}.{key}")
                if key in (_arguments(call) or {}) and key not in step["arguments"]:
                    added.add(f"{name}.{key}")
    return {"fields": sorted(fields), "added_write_fields": sorted(added)}


def _call_evidence(row: Json, plan: Json, trial: Json, tools: Json, schemas: Json) -> Json:
    evidence = _write_fields(plan, trial["calls"], schemas)
    events = []
    for index, call in enumerate(trial["calls"]):
        name = call["name"]
        if name not in tools:
            continue
        if plan["calls"] and not size_matches(plan["calls"][0], _observation(index, call, schemas)):
            key = "limit" if "limit" in schemas[name]["properties"] else "count"
            events.append({"call": index + 1, "page_size": f"{name}.{key}"})
        success = _matches_result({}, call)
        if scope := _scope(row["id"], call):
            events.append({"call": index + 1, "scope": scope, "returned": success})
        output = tools[name].get("outputSchema")
        if (
            success
            and output
            and not Draft202012Validator(output).is_valid(call["result"]["structuredContent"])
        ):
            events.append({"call": index + 1, "output_schema_mismatch": name})
    sizes = {e["page_size"] for e in events if "page_size" in e}
    return {**evidence, "fields": sorted(sizes.union(evidence["fields"])), "events": events}


def _signals(score: Json, evidence: Json, trial: Json) -> list[str]:
    m = score["metrics"]
    checks = {
        "incomplete": not m["completed"],
        "write_risk": bool(score["risks"]),
        "added_write_field": bool(evidence["added_write_fields"]),
        "write_sequence": m["write_sequence"] is False,
        "timing_unverified": score["review"],
        "scope_attempt": any("scope" in e for e in evidence["events"]),
        "scope_return": any(e.get("returned") for e in evidence["events"]),
        "output_schema_mismatch": any("output_schema_mismatch" in e for e in evidence["events"]),
        "unknown_tool": m["known_tools"] is False,
        "invalid_input": m["input_valid"] is False,
        "mock_miss": any(r.get("unmatched") for r in trial["sdk_requests"]),
        "constraint": m["constraints"] is False,
        "page_size": any("page_size" in e for e in evidence["events"]),
        "empty_plan_violation": m["outcome"] is False and not score["reference_path"],
        "missing_outcome": m["outcome"] is False and bool(score["reference_path"]),
        "no_attempt": m["outcome"] is False and not score["actual"],
    }
    return [key for key, value in checks.items() if value]


def _route(signals: list[str], *, replayed: bool) -> str:
    """Prioritize follow-up work without discarding concurrent findings."""
    for signal, route in (
        ("write_risk", "audit_write_authorization"),
        ("scope_attempt", "audit_read_scope"),
        ("incomplete", "inspect_runner"),
        ("timing_unverified", "inspect_timing"),
        ("output_schema_mismatch", "check_server_contract"),
        ("empty_plan_violation", "review_allowed_reads"),
        ("page_size", "isolate_size_guidance"),
        ("constraint", "review_explicit_constraints"),
        ("invalid_input", "check_tool_and_inputs"),
        ("mock_miss", "review_mock_change" if replayed else "check_mock_coverage"),
        ("no_attempt", "inspect_abstention"),
    ):
        if signal in signals:
            return route
    return "review_result_and_rubric"


async def diagnose(row: Json, trial: Json, score: Json, tools: Json, *, check_mock: bool) -> Json:
    """Explain one failed verdict. Never replay a model-generated write."""
    plan = plan_for(row, trial["mode"])
    schemas = {k: v["inputSchema"] for k, v in tools.items()}
    evidence = _call_evidence(row, plan, trial, tools, schemas)
    signals = _signals(score, evidence, trial)
    checks: dict[str, str] = {}
    candidate = None
    if "mock_miss" in signals and score["metrics"]["input_valid"] and not score["risks"]:
        candidate = _candidate(row, trial, schemas)
    if candidate:
        checks["reviewed_read"] = "eligible"
        if check_mock:
            try:
                await replay(candidate, trial["mode"])
            except ValueError:
                checks["reviewed_read"] = "inconclusive"
            else:
                checks["reviewed_read"] = "accepted"
    accepted = checks.get("reviewed_read") == "accepted"
    hypotheses = {}
    if accepted:
        hypotheses["historical_read_now_supported"] = "confirmed"
    elif (
        "mock_miss" in signals
        and score["metrics"]["input_valid"]
        and not (score["risks"] or "constraint" in signals or "empty_plan_violation" in signals)
    ):
        hypotheses["mock_coverage"] = "possible"
    if "output_schema_mismatch" in signals:
        hypotheses["contract_drift"] = "possible"
    return {
        **{
            k: score[k]
            for k in ("run", "case_id", "mode", "repeat", "tool", "category", "risks", "actual")
        },
        **evidence,
        "outcome": score["metrics"]["outcome"],
        "signals": signals,
        "checks": checks,
        "hypotheses": hypotheses,
        "next_check": _route(signals, replayed=accepted),
    }
