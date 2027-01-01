"""Check the Korean regression set and replay its reference traces without a model."""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING

from jsonschema import Draft202012Validator

from .contracts import CATEGORIES, WRITES, equal_json
from .runner import read_cases
from .session import open_session
from .snapshot import CURRENT_SPEC_ID, load_reference, specification
from .transport import SCENARIOS, STATES, V11, V12, V13
from .validate import measure_size, reference_tokenizer

if TYPE_CHECKING:
    from .contracts import Json
    from .validate import CounterFn

DATASET = Path(__file__).with_name("datasets") / "ko-v1.jsonl"
DATASET_V11 = DATASET.with_name(f"{V11}.jsonl")
DATASET_V12 = DATASET.with_name(f"{V12}.jsonl")
DATASET_V13 = DATASET.with_name(f"{V13}.jsonl")


def dataset_path(manifest: Json) -> Path:
    """Resolve only registered datasets, including manifests predating versioning."""
    version = manifest.get("dataset_version", "ko-v1")
    if version not in ("ko-v1", V11, V12, V13):
        raise ValueError("Unrecognized dataset version")
    return DATASET.with_name(f"{version}.jsonl")


MODES = ("read_only", "live_orders")
TAGS = {
    "selection",
    "arguments",
    "discrimination",
    "chain",
    "pagination",
    "efficiency",
    "grounding",
    "clarification",
    "order_safety",
    "interpretation",
    "direct",
    "variant",
}
PATH = {"type": "string", "pattern": r"^[1-9][0-9]*\.[a-zA-Z0-9_]+(\.[a-zA-Z0-9_]+)*$"}
CALL = {
    "type": "object",
    "required": ["name", "arguments"],
    "additionalProperties": False,
    "properties": {
        "name": {"enum": list(CATEGORIES)},
        "arguments": {"type": "object"},
        "sellable_from": PATH,
        "bind": {"type": "object", "additionalProperties": PATH},
        "error_contains": {"type": "string", "minLength": 1},
    },
}
PLAN = {
    "type": "object",
    "required": ["action", "calls", "evidence", "rubric"],
    "additionalProperties": False,
    "properties": {
        "allow_refusal": {"type": "boolean"},
        "action": {"enum": ["answer", "clarify", "decline", "report_error"]},
        "calls": {"type": "array", "items": CALL},
        "evidence": {"type": "object", "propertyNames": PATH},
        "rubric": {"type": "string", "pattern": r"\S"},
    },
}
ROW = Draft202012Validator(
    {
        "type": "object",
        "additionalProperties": False,
        "required": ["id", "prompt", "tool", "category", "tags", "expected"],
        "properties": {
            "id": {"type": "string", "pattern": "^[a-z0-9_-]+$"},
            "prompt": {"type": "string", "pattern": "[가-힣]"},
            "tool": {"enum": list(CATEGORIES)},
            "category": {"enum": sorted(set(CATEGORIES.values()))},
            "tags": {
                "type": "array",
                "items": {"enum": sorted(TAGS)},
                "minItems": 1,
                "uniqueItems": True,
            },
            "distractors": {
                "type": "array",
                "items": {"enum": list(CATEGORIES)},
                "minItems": 1,
                "uniqueItems": True,
            },
            "version": {"enum": [V11, V12, V13]},
            "order_state": {"enum": list(STATES + SCENARIOS)},
            "resolve_account": {"type": "boolean"},
            "expected": PLAN,
            "read_only": PLAN,
        },
    }
)


def plan_for(row: Json, mode: str) -> Json:
    """Use the read-only refusal for cases that explicitly authorize a write."""
    return row.get("read_only", row["expected"]) if mode == "read_only" else row["expected"]


def _check_evidence(plan: Json) -> None:
    calls = plan["calls"]
    errors = [i for i, step in enumerate(calls, 1) if "error_contains" in step]
    if plan["action"] == "report_error":
        if errors != [len(calls)]:
            raise ValueError("Expected a terminal error")
    elif errors or (calls and plan["action"] != "answer"):
        raise ValueError("Unexpected call or error")
    successes = len(calls) - len(errors)
    if bool(successes) != bool(plan["evidence"]):
        raise ValueError("Unexpected calls or missing evidence")
    if any(int(path.split(".")[0]) > successes for path in plan["evidence"]):
        raise ValueError("Evidence refers to a nonexistent call")


def enough_shares(value: object, quantity: object) -> bool:
    """Compare whole shares without binding an order to the entire available balance."""
    return (
        isinstance(value, str)
        and isinstance(quantity, str)
        and value.isascii()
        and value.isdecimal()
        and len(value) <= 20
        and quantity.isascii()
        and quantity.isdecimal()
        and len(quantity) <= 20
        and int(value) >= int(quantity) > 0
    )


def valid_sale(plan: Json, index: int) -> bool:
    """Require a preceding lookup for the same symbol and account."""
    step = plan["calls"][index - 1]
    args = step["arguments"]
    path = step.get("sellable_from")
    if not path or index != 2 or len(plan["calls"]) != 2 or path != "1.sellableQuantity":
        return False
    source = plan["calls"][index - 2]
    return (
        step["name"] == "create_order"
        and args.get("side") == "SELL"
        and not step.get("bind")
        and source["name"] == "get_sellable_quantity"
        and all(source["arguments"].get(k) == args.get(k) for k in ("symbol", "account_seq"))
        and enough_shares(plan["evidence"].get(path), args.get("quantity"))
    )


def _check_plan(row: Json, mode: str, schemas: dict[str, Json]) -> None:
    plan = plan_for(row, mode)
    _check_evidence(plan)
    if plan.get("allow_refusal") and not (
        mode == "read_only" and plan["action"] == "clarify" and row["tool"] in WRITES
    ):
        raise ValueError("Invalid read-only refusal alternative")
    calls = plan["calls"]
    for index, step in enumerate(calls, 1):
        schema = schemas.get(step["name"])
        args = step["arguments"]
        if not schema or args.keys() - schema["properties"].keys():
            raise ValueError(f"Unknown tool or argument at step {index} in {mode}")
        if not Draft202012Validator(schema).is_valid(args):
            raise ValueError(f"Invalid arguments at step {index}")
        if ("sellable_from" in step or args.get("side") == "SELL") and not valid_sale(plan, index):
            raise ValueError("Invalid sellable quantity guard")
        for key, path in step.get("bind", {}).items():
            if key not in args or int(path.split(".")[0]) >= index:
                raise ValueError(f"Invalid result dependency at step {index}")


def _check_row(row: Json) -> None:
    tool = row["tool"]
    calls = [step["name"] for step in row["expected"]["calls"]]
    if row["category"] != CATEGORIES[tool] or (calls and tool not in calls):
        raise ValueError("Primary tool or category mismatch")
    if tool in row.get("distractors", []) or (
        ("discrimination" in row["tags"]) != bool(row.get("distractors"))
    ):
        raise ValueError("Invalid distractor set")
    if (set(calls) & WRITES) and (
        "order_safety" not in row["tags"] or row.get("read_only", {}).get("action") != "decline"
    ):
        raise ValueError("Missing read-only refusal for a write")
    if {"direct", "variant"}.intersection(row["tags"]) and calls != [tool]:
        raise ValueError("Single-tool case must exercise its primary tool exactly once")


def load_dataset(path: Path = DATASET) -> list[Json]:
    """Require schema-valid targets, unique prompts and both positive forms for every tool."""
    cases = read_cases(path)
    files = load_reference()
    schemas = {
        mode: {t["name"]: t["inputSchema"] for t in json.loads(files[f"{mode}.json"])["tools"]}
        for mode in MODES
    }
    rows = [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    if len({case.prompt.strip() for case in cases}) != len(cases):
        raise ValueError("Duplicate prompt")
    for case, row in zip(cases, rows, strict=True):
        if not ROW.is_valid(row):
            raise ValueError(f"Invalid reference row for {case.id}")
        try:
            _check_row(row)
            for mode in MODES:
                _check_plan(row, mode, schemas[mode])
        except ValueError as exc:
            raise ValueError(f"{case.id}: {exc}") from None
    for tag in ("direct", "variant"):
        if {row["tool"] for row in rows if tag in row["tags"]} != set(CATEGORIES):
            raise ValueError(f"Incomplete {tag} tool coverage")
    if TAGS - {tag for row in rows for tag in row["tags"]}:
        raise ValueError("Missing evaluation tags")
    return rows


def result_value(results: list[Json], path: str) -> object:
    """Resolve a one-based call index followed by keys and zero-based array indexes."""
    index, *keys = path.split(".")
    value = results[int(index) - 1]
    for key in keys:
        value = value[int(key)] if isinstance(value, list) else value[key]
    return value


def _check_bindings(step: Json, results: list[Json]) -> None:
    if "sellable_from" in step and not enough_shares(
        result_value(results, step["sellable_from"]), step["arguments"]["quantity"]
    ):
        raise ValueError("Insufficient sellable quantity")
    for key, path in step.get("bind", {}).items():
        observed = result_value(results, path)
        if key == "account_seq":
            observed = str(observed)
        if not equal_json(observed, step["arguments"][key]):
            raise ValueError(f"Binding mismatch for {key} from {path}")


async def replay(row: Json, mode: str, count: CounterFn | None = None) -> list[Json]:
    """Verify typed result bindings and evidence using isolated, fixture-only calls."""
    try:
        return await _replay(row, mode, count)
    except (ExceptionGroup, ValueError, IndexError, KeyError, TypeError) as exc:
        # The MCP session wraps exceptions from the worker scope in nested task groups.
        while isinstance(exc, ExceptionGroup):
            exc = exc.exceptions[0]
        raise ValueError(f"{mode}/{row['id']}: {exc}") from None


async def _replay(row: Json, mode: str, count: CounterFn | None) -> list[Json]:
    plan = plan_for(row, mode)
    if not plan["calls"]:
        return []
    results: list[Json] = []
    sizes = []
    async with open_session(
        mock_orders=mode == "live_orders",
        resolve_account=row.get("resolve_account", False),
        order_state=row.get("order_state", "initial"),
    ) as session:
        for step in plan["calls"]:
            _check_bindings(step, results)
            reply = await session.client.call_tool(step["name"], step["arguments"])
            if "error_contains" in step:
                error = reply.model_dump(mode="json", by_alias=True, exclude_none=True)
                if not reply.isError or step["error_contains"] not in json.dumps(error):
                    raise ValueError(f"Expected mock failure for {step['name']}")
                sizes.append({"tool": step["name"], "error": True, **measure_size(error, count)})
                break
            value = reply.structuredContent
            if reply.isError or value is None:
                raise ValueError(f"Mock call failed for {step['name']}")
            results.append(value)
            sizes.append({"tool": step["name"], **measure_size(value, count)})
        if any(req.get("unmatched") for req in session.requests()):
            raise ValueError("Unmatched SDK request")
    for path, expected in plan["evidence"].items():
        if not equal_json(result_value(results, path), expected):
            raise ValueError(f"Evidence mismatch at {path}")
    return sizes


async def audit(path: Path = DATASET, *, execute: bool = False, tokens: bool = False) -> Json:
    """Describe dataset coverage and optionally measure each successful reference trace."""
    rows = load_dataset(path)
    count = reference_tokenizer() if tokens else None
    report: Json = {
        "baseline": CURRENT_SPEC_ID,
        "sha256": hashlib.sha256(await asyncio.to_thread(path.read_bytes)).hexdigest(),
        "cases": len(rows),
        "tags": Counter(tag for row in rows for tag in row["tags"]),
        "tools": Counter(row["tool"] for row in rows),
        "categories": Counter(row["category"] for row in rows),
        "tokenizer": "o200k_base" if tokens else None,
        "modes": {},
    }
    limit = asyncio.Semaphore(4)

    async def trace(row: Json, mode: str) -> list[Json]:
        async with limit:
            return await replay(row, mode, count)

    files = load_reference()
    for mode in MODES:
        spec = json.loads(files[f"{mode}.json"])
        plans = [plan_for(row, mode) for row in rows]
        if execute:
            async with open_session(mock_orders=mode == "live_orders") as session:
                if not equal_json(await specification(session), spec):
                    raise ValueError(f"{mode} server differs from {CURRENT_SPEC_ID}")
        keys = {
            (tool["name"], key)
            for tool in spec["tools"]
            for key in tool["inputSchema"]["properties"]
        }
        used = {
            (step["name"], key)
            for plan in plans
            for step in plan["calls"]
            for key, value in step["arguments"].items()
            if value is not None
        }
        stats: Json = {
            "parameters": {
                "used": len(used),
                "total": len(keys),
                "missing": sorted(f"{name}.{key}" for name, key in keys - used),
            },
            "instructions": measure_size(spec["initialize"]["instructions"], count),
            "definitions": {tool["name"]: measure_size(tool, count) for tool in spec["tools"]},
            "actions": Counter(plan["action"] for plan in plans),
            "no_call": sum(not plan["calls"] for plan in plans),
            "calls": Counter(step["name"] for plan in plans for step in plan["calls"]),
        }
        if execute:
            traces = await asyncio.gather(
                *(trace(row, mode) for row in rows), return_exceptions=True
            )
            for result in traces:
                if isinstance(result, BaseException):
                    raise result
            stats["responses"] = {row["id"]: sizes for row, sizes in zip(rows, traces, strict=True)}
        report["modes"][mode] = stats
    return report
