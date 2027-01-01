"""Exercise both MCP modes and produce deterministic, per-tool contract results."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import asdict
from importlib import import_module
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING

from mcp import McpError, types

from .checks import Review, check_exchange, check_server, check_tool, negative_cases, order_cases
from .contracts import CATEGORIES, ROUTES, WRITES, expectations
from .session import open_session
from .snapshot import CURRENT_SPEC_ID, load_reference, specification

if TYPE_CHECKING:
    from collections.abc import Callable

    from .contracts import Json
    from .session import Session

type CounterFn = Callable[[str], int]


def reference_tokenizer() -> CounterFn:
    """Load the optional reference encoding shared by the offline evaluations."""
    try:
        tokenizer = import_module("tiktoken").get_encoding("o200k_base")
    except ImportError as exc:
        raise ValueError("Use uv run --locked --with tiktoken==0.14.0 for --tokens") from exc
    return lambda text: len(tokenizer.encode_ordinary(text))


def measure_size(value: object, count: CounterFn | None) -> dict[str, int]:
    """Measure UTF-8 bytes and optional reference tokens using compact JSON."""
    text = (
        value
        if isinstance(value, str)
        else json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    )
    sizes = {"bytes": len(text.encode())}
    if count:
        sizes["tokens"] = count(text)
    return sizes


def _repetitions(tools: list[Json], count: CounterFn | None) -> list[Json]:
    """Measure repeated guidance independently of line wrapping and JSON escaping."""
    phrases: Counter[str] = Counter()
    for tool in tools:
        description = " ".join((tool.get("description") or "").split())
        for phrase in (
            "On 429, respect Retry-After or X-RateLimit-Reset.",
            "Avoid tight polling loops.",
        ):
            if phrase in description:
                phrases[phrase] += 1
        props = tool["inputSchema"].get("properties")
        if isinstance(props, dict):
            for prop in props.values():
                if isinstance(prop, dict) and prop.get("description"):
                    phrases[prop["description"]] += 1
    return [
        {"text": text, "occurrences": n, "size": measure_size(text, count)}
        for text, n in phrases.most_common()
        if n > 1
    ]


async def _call(session: Session, name: str, args: Json) -> tuple[Json, list[Json]]:
    # Validate the raw MCP result ourselves, so a schema mismatch can be reported
    # alongside the other tools instead of aborting inside ClientSession.call_tool.
    start = len(session.requests())
    params = types.CallToolRequestParams(name=name, arguments=args)
    result = await session.client.send_request(
        types.ClientRequest(types.CallToolRequest(params=params)), types.CallToolResult
    )
    return (
        result.model_dump(mode="json", by_alias=True, exclude_none=True),
        session.requests()[start:],
    )


async def _reject(session: Session, review: Review, name: str, args: Json, case: str) -> None:
    result, trace = await _call(session, name, args)
    review.probes += 1
    if not result.get("isError") or trace:
        review.errors.append(f"{case}: expected rejection before any SDK exchange")


async def _probe_account(session: Session, review: Review) -> None:
    for key, account in (("account_seq", "7"), ("accountSeq", "1")):
        result, trace = await _call(session, "get_buying_power", {"currency": "KRW", key: "7"})
        review.probes += 1
        if key == "accountSeq" and result.get("isError") and not trace:
            continue
        if result.get("isError") or len(trace) != 1 or trace[0].get("account") != account:
            review.errors.append(f"unexpected account routing for {key}")
        elif key == "accountSeq":
            review.warnings["account_fallback"] = "accountSeq=7 silently used default account 1"


async def _probe_inputs(session: Session, review: Review, tool: Json, args: Json) -> None:
    name = tool["name"]
    for case, invalid in negative_cases(tool["inputSchema"], args):
        await _reject(session, review, name, invalid, case)
    if name == "get_buying_power":
        await _probe_account(session, review)
    for case, invalid in order_cases(name, args):
        await _reject(session, review, name, invalid, case)


async def _tool(
    session: Session,
    actual: Json,
    pinned: Json,
    args: Json,
    expected: tuple[list[Json], Json],
    count: CounterFn | None,
) -> Json:
    name = pinned["name"]
    review = Review()
    sizes = {}
    if not actual:
        review.errors.append("missing tool")
    else:
        validator = check_tool(review, actual, pinned, args)
        sizes["definition"] = measure_size(actual, count)
        for key in ("description", "inputSchema", "outputSchema", "annotations"):
            sizes[key] = measure_size(actual.get(key), count)
        try:
            await _probe_inputs(session, review, pinned, args)
            result, trace = await _call(session, name, args)
        except McpError as exc:
            review.errors.append(f"MCP protocol error {exc.error.code}")
        else:
            check_exchange(review, name, result, trace, expected, validator)
            sizes["response"] = measure_size(result, count)
            sizes["structuredContent"] = measure_size(result.get("structuredContent"), count)
    props = actual.get("inputSchema", {}).get("properties") or {}
    if not isinstance(props, dict):
        props = {}
    return {
        "category": CATEGORIES[name],
        **asdict(review),
        "parameters": len(props),
        "described": sum(
            isinstance(p, dict) and bool(p.get("description")) for p in props.values()
        ),
        "sizes": sizes,
    }


def _summary(tools: dict[str, Json]) -> Json:
    warnings = Counter(code for review in tools.values() for code in review["warnings"])
    return {
        "tools": len(tools),
        "passed": sum(not t["errors"] for t in tools.values()),
        "errors": sum(len(t["errors"]) for t in tools.values()),
        "probes": sum(t["probes"] for t in tools.values()),
        "parameters": sum(t["parameters"] for t in tools.values()),
        "described": sum(t["described"] for t in tools.values()),
        "warnings": dict(sorted(warnings.items())),
    }


async def _mode(
    mode: str,
    pinned: Json,
    examples: Json,
    expected: dict[str, tuple[list[Json], Json]],
    count: CounterFn | None,
) -> Json:
    live = mode == "live_orders"
    server = Review()
    tools = {}
    async with open_session(mock_orders=live) as session:
        actual: Json = await specification(session)
        indexed = check_server(server, actual, pinned, live=live)
        if not live:
            for name in sorted(WRITES):
                await _reject(session, server, name, examples[name], "read-only " + name)
        for reference in pinned["tools"]:
            name = reference["name"]
            tools[name] = await _tool(
                session, indexed.get(name, {}), reference, examples[name], expected[name], count
            )
    summary = _summary(tools)
    summary["errors"] += len(server.errors)
    summary["probes"] += server.probes
    return {
        "summary": summary,
        "server": asdict(server),
        "repetitions": _repetitions(actual["tools"], count),
        "sizes": {
            "instructions": measure_size(actual["initialize"].get("instructions"), count),
            "tools": measure_size(actual["tools"], count),
        },
        "categories": {
            category: _summary({k: tools[k] for k in group if k in tools})
            for category, group in ROUTES.items()
            if live or category != "live_orders"
        },
        "tools": tools,
    }


async def validate(*, tokens: bool = False) -> Json:
    """Evaluate fresh isolated workers against the verified reference and SDK fixtures."""
    modes = ("read_only", "live_orders")
    files = load_reference()
    examples = json.loads(Path(__file__).with_name("smoke.json").read_bytes())
    expected = expectations()
    if expected.keys() != examples.keys():
        raise ValueError("A contract and smoke arguments are required for every tool")
    count = reference_tokenizer() if tokens else None
    results = {
        mode: await _mode(mode, json.loads(files[f"{mode}.json"]), examples, expected, count)
        for mode in modes
    }
    return {
        "baseline": CURRENT_SPEC_ID,
        "tokenizer": f"tiktoken {version('tiktoken')} o200k_base" if tokens else None,
        "errors": sum(item["summary"]["errors"] for item in results.values()),
        "modes": results,
    }
