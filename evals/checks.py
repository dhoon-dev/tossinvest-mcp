"""Offline checks for MCP metadata, JSON Schema, and the SDK response contract."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast, get_args

import tossinvest
import tossinvest_extensions
from jsonschema import Draft202012Validator, SchemaError
from referencing import Registry
from referencing.exceptions import Unresolvable
from referencing.jsonschema import DRAFT202012

from .contracts import CATEGORIES, WRITES, equal_json

if TYPE_CHECKING:
    from collections.abc import Iterator

    from jsonschema.protocols import Validator

    from .contracts import Json


@dataclass
class Review:
    """Separate execution and contract errors from non-blocking documentation concerns."""

    errors: list[str] = field(default_factory=list)
    warnings: dict[str, str] = field(default_factory=dict)
    probes: int = 0


def check_server(review: Review, actual: Json, pinned: Json, *, live: bool) -> dict[str, Json]:
    """Check initialization, tool inventory, uniqueness and order before indexing."""
    init = actual["initialize"]
    if init != pinned["initialize"]:
        review.errors.append("initialize differs from the pinned MCP session")
    instructions = init.get("instructions") or ""
    if not instructions.strip() or ("live orders" in instructions) != live:
        review.errors.append("instructions are missing or inconsistent with order access")
    if live and "Conditional orders are read-only" not in instructions:
        review.errors.append("instructions omit the conditional order restriction")
    names = [tool["name"] for tool in actual["tools"]]
    if len(names) != len(set(names)):
        review.errors.append("duplicate tool names")
    if names != [tool["name"] for tool in pinned["tools"]]:
        review.errors.append("tool list or order differs from the snapshot")
    expected = set(CATEGORIES) if live else set(CATEGORIES) - WRITES
    for name in sorted(set(names) - expected):
        review.errors.append(f"unexpected tool: {name}")
    return {tool["name"]: tool for tool in actual["tools"]}


def _walk(value: object) -> Iterator[Json]:
    if isinstance(value, dict):
        yield cast("Json", value)
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


def schema_validator(review: Review, label: str, schema: Json) -> Validator | None:
    """Validate the complete schema, including unused references, without network retrieval."""
    if schema.get("type") != "object":
        review.errors.append(f"{label} must describe an object")
        return None
    registry = Registry()
    try:
        Draft202012Validator.check_schema(schema)
        if any(
            isinstance(subschema, bool)
            for key in ("properties", "$defs")
            for subschema in schema.get(key, {}).values()
        ):
            review.errors.append(f"{label} contains unsupported boolean subschemas")
            return None
        resolver = registry.resolver_with_root(DRAFT202012.create_resource(schema))
        for node in _walk(schema):
            if "$ref" in node:
                resolver.lookup(node["$ref"])
    except (SchemaError, Unresolvable) as exc:
        review.errors.append(f"{label} invalid: {type(exc).__name__}")
        return None
    return Draft202012Validator(schema, registry=registry)


def order_cases(name: str, args: Json) -> Iterator[tuple[str, Json]]:
    """SDK constraints involving multiple fields can be absent from inputSchema."""
    if name in {"create_order", "modify_order"}:
        yield "LIMIT without price", {k: v for k, v in args.items() if k != "price"}
    if name == "create_order":
        yield (
            "missing quantity and order amount",
            {k: v for k, v in args.items() if k != "quantity"},
        )
        yield "both quantity and order amount", {**args, "order_amount": "72000"}


def _check_sdk_enums(review: Review, schema: Json) -> None:
    for alias, definition in schema.get("$defs", {}).items():
        model = getattr(tossinvest, alias, None) or getattr(tossinvest_extensions, alias, None)
        values = get_args(getattr(model, "__value__", None))
        if values and not equal_json(list(values), definition.get("enum")):
            review.errors.append(f"enum differs from the public SDK: {alias}")


def _check_inputs(review: Review, name: str, schema: Json, args: Json) -> None:
    validator = schema_validator(review, "inputSchema", schema)
    if validator is None:
        return
    props = schema.get("properties", {})
    if args.keys() - props.keys() or not validator.is_valid(args):
        review.errors.append("inputSchema does not accept the documented smoke arguments")
    if set(schema.get("required", [])) - props.keys():
        review.errors.append("inputSchema has undeclared required parameters")
    for key, prop in props.items():
        if "default" in prop and not validator.is_valid({**args, key: prop["default"]}):
            review.errors.append(f"invalid default for {key}")
    _check_sdk_enums(review, schema)
    missing = [key for key, prop in props.items() if not prop.get("description", "").strip()]
    if missing:
        review.warnings["parameter_descriptions"] = ", ".join(missing)
    if validator.is_valid({**args, "unknown_field": True}):
        review.warnings["extra_arguments"] = "Schema accepts undeclared parameters"
    allowed = [case for case, invalid in order_cases(name, args) if validator.is_valid(invalid)]
    if allowed:
        review.warnings["order_constraints"] = "Schema permits " + ", ".join(allowed)


def _check_description(review: Review, name: str, tool: Json) -> None:
    description = (tool.get("description") or "").strip()
    if not description:
        review.errors.append("empty description")
    if CATEGORIES[name] not in {"openapi", "community"} and "Rate limit group:" not in description:
        review.warnings["rate_limit"] = "Missing rate limit group"
    if name in WRITES and "live order" not in description:
        review.errors.append("description omits live order effect")
    props = tool.get("inputSchema", {}).get("properties") or {}
    paging = {"offset": "nextOffset", "until": "nextUntil", "before": "nextBefore"}
    paging["cursor"] = "key" if CATEGORIES[name] == "community" else "nextCursor"
    for key, marker in paging.items():
        if key in props and marker not in description:
            review.warnings["pagination"] = f"Missing continuation field {marker}"


def check_tool(review: Review, actual: Json, pinned: Json, args: Json) -> Validator | None:
    """Apply snapshot and independent semantic checks to one registered tool."""
    name = pinned["name"]
    for key in ("name", "description", "inputSchema", "outputSchema", "annotations"):
        if not equal_json(actual.get(key), pinned.get(key)):
            review.errors.append(f"{key} differs from the pinned specification")
    if not re.fullmatch(r"(get|list|find|create|modify|cancel)_[a-z0-9_]+", actual["name"]):
        review.errors.append("invalid project tool name")
    expected = {"readOnlyHint": name not in WRITES}
    if name in WRITES:
        expected.update(destructiveHint=True, idempotentHint=False, openWorldHint=True)
    if actual.get("annotations") != expected:
        review.errors.append("annotations inconsistent with order access")
    _check_description(review, name, actual)
    _check_inputs(review, name, actual.get("inputSchema", {}), args)
    output = actual.get("outputSchema") or {}
    validator = schema_validator(review, "outputSchema", output)
    if validator is None:
        return None
    result = output.get("properties", {}).get("result", {})
    if not output.get("properties"):
        review.warnings["open_output"] = "No named response fields"
    elif result.get("type") == "array" and not (
        isinstance(result.get("items"), dict) and result["items"].get("properties")
    ):
        review.warnings["open_items"] = "Array items have no named fields"
    return validator


def negative_cases(schema: Json, args: Json) -> Iterator[tuple[str, Json]]:
    """Exercise required fields, types, enum membership, and declared boundaries."""
    for key in schema.get("required", []):
        yield f"missing {key}", {k: v for k, v in args.items() if k != key}
    for key, prop in schema["properties"].items():
        yield f"{key} type", {**args, key: {}}
        array = any(node.get("type") == "array" for node in _walk(prop))
        for child in _walk(prop):
            node = schema["$defs"][child["$ref"].split("/")[-1]] if "$ref" in child else child
            if "enum" in node:
                value = ["INVALID"] if array else "INVALID"
                yield f"{key} enum", {**args, key: value}
            for bound, delta in (
                ("minimum", -1),
                ("maximum", 1),
                ("minItems", -1),
                ("maxItems", 1),
            ):
                if bound in node:
                    size = node[bound] + delta
                    value = ["KOSPI"] * size if bound.endswith("Items") else size
                    yield f"{key} {bound}", {**args, key: value}


def check_exchange(
    review: Review,
    name: str,
    result: Json,
    requests: list[Json],
    expected: tuple[list[Json], Json],
    validator: Validator | None,
) -> None:
    """Compare the sanitized SDK trace and both MCP response representations."""
    expected_requests, data = expected
    cached = name == "find_account_by_number" and not requests
    if not cached and not equal_json(requests, expected_requests):
        review.errors.append("unexpected SDK route, filters, account, body or order state")
    if result.get("isError"):
        review.errors.append("tools/call returned an error")
        return
    structured = result.get("structuredContent")
    if not equal_json(structured, data):
        review.errors.append("structuredContent differs from the expected fixture projection")
    if validator is not None and not validator.is_valid(structured):
        review.errors.append("structuredContent violates outputSchema")
    payload = data.get("result", data)
    texts = [block["text"] for block in result["content"] if block["type"] == "text"]
    if isinstance(payload, str):
        matches = texts == [payload]
    else:
        try:
            decoded = [json.loads(text) for text in texts]
        except ValueError:
            decoded = None
        matches = equal_json(decoded, payload if isinstance(payload, list) else [payload])
    if not matches:
        review.errors.append("text content differs from the expected fixture projection")
