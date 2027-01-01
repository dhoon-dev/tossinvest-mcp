"""Reviewed alternatives for the fixed Korean cases and synthetic read endpoints."""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from .contracts import Json


class Window(NamedTuple):
    """A complete synthetic result that fits within the requested window."""

    path: str
    field: str
    maximum: int
    collection: str | None


WINDOWS = {
    "get_stock_investor_trading": Window("stocks/005930/investor-trading", "count", 100, "records"),
    "get_stock_program_trades": Window("stocks/005930/program-trades", "count", 100, "records"),
    "get_stock_credit_trades": Window("stocks/005930/credit-trades", "count", 100, "records"),
    "get_stock_securities_lending": Window(
        "stocks/005930/securities-lending", "count", 100, "records"
    ),
    "get_rankings": Window("rankings", "count", 100, "rankings"),
    "get_market_indicator_candles": Window(
        "market-indicators/KOSPI/candles", "count", 200, "candles"
    ),
    "get_market_indicator_investor_trading": Window(
        "market-indicators/KOSPI/investor-trading", "count", 100, "records"
    ),
    "get_trades": Window("trades", "count", 100, None),
    "list_orders": Window("orders", "limit", 100, "orders"),
    "list_conditional_orders": Window("conditional-orders", "limit", 100, "conditionalOrders"),
}
ROUTES = {"/api/v1/" + w.path: w for w in WINDOWS.values()}
LOCAL_WINDOWS = {
    "list_sectors": ("limit", 2, 100),
    "get_sector_stocks": ("limit", 2, 100),
    "get_stock_comments": ("count", 1, 1),
}


def fixture_window(
    path: str, result: object, query: dict[str, str], actual: dict[str, str]
) -> bool:
    """Only vary a single bounded field on explicitly listed complete GET fixtures."""
    window = ROUTES.get(path)
    if not window or window.field in query:
        return False
    value = actual.get(window.field, "")
    if not (value.isascii() and value.isdecimal() and len(value) <= 3):
        return False
    if actual != {**query, window.field: value} or not 1 <= int(value) <= window.maximum:
        return False
    if isinstance(result, dict) and any(
        result.get(k) for k in ("hasNext", "nextCursor", "nextBefore", "nextUntil")
    ):
        return False
    items = result.get(window.collection) if isinstance(result, dict) else result
    return isinstance(items, list) and len(items) <= int(value)


def flexible_field(row: Json, step: Json, args: Json) -> str | None:
    """Never relax a requested size, cursor or write field."""
    tool = step["name"]
    if "pagination" in row["tags"] or not (
        {"direct", "variant"}.intersection(row["tags"])
        or row["id"] in {"chain-ranking", "chain-condition", "chain-comment", "order-open"}
    ):
        return None
    if tool in WINDOWS:
        window = WINDOWS[tool]
        field, low, high = window.field, 1, window.maximum
    elif tool in LOCAL_WINDOWS:
        field, low, high = LOCAL_WINDOWS[tool]
    else:
        return None
    value = args.get(field)
    if field not in step["arguments"] and type(value) is int and low <= value <= high:
        return field
    return None


def accepted_plan(row: Json, plan: Json, calls: list[Json]) -> Json:
    """Permit singleton batch reads when the user did not constrain the tool."""
    batch = {"get_price": "get_prices", "get_stock": "get_stocks"}
    if len(calls) != 1 or len(plan["calls"]) != 1:
        return plan
    step = plan["calls"][0]
    name = batch.get(step["name"])
    if (
        not name
        or calls[0]["name"] != name
        or not {"direct", "variant"}.intersection(row["tags"])
        or set(step["arguments"]) != {"symbol"}
    ):
        return plan
    symbol = step["arguments"]["symbol"]
    evidence = {k.replace("1.", "1.result.0.", 1): v for k, v in plan["evidence"].items()}
    evidence["1.result.0.symbol"] = symbol
    return {
        **plan,
        "singleton": True,
        "calls": [{"name": name, "arguments": {"symbols": [symbol]}}],
        "evidence": evidence,
    }
