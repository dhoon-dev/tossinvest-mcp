"""Independent expectations for the 46 synthetic SDK exchanges in smoke.json."""

from __future__ import annotations

import json
from collections import defaultdict
from typing import TYPE_CHECKING, Any

from tossinvest import SUPPORTED_OPENAPI_VERSION

from .transport import load_exchanges

if TYPE_CHECKING:
    from .transport import Exchange

type Json = dict[str, Any]

# An exchange must match the named endpoint, not just some valid fixture.
# Order is intentional: the final three entries form one simulated lifecycle.
ROUTES = {
    "openapi": {
        "get_supported_openapi_version": "",
        "get_latest_openapi_version": "/openapi-docs/latest/openapi.json",
    },
    "accounts": {"list_accounts": "accounts", "find_account_by_number": "accounts"},
    "stocks": {
        "get_stock": "stocks?symbols=005930",
        "get_stocks": "stocks?symbols=005930,000660",
        "get_stock_warnings": "stocks/005930/warnings",
    },
    "research": {
        "list_stocks": "stocks/all?market=KOSPI",
        "get_stock_investor_trading": "stocks/005930/investor-trading",
        "get_stock_program_trades": "stocks/005930/program-trades",
        "get_stock_short_selling": "stocks/005930/short-selling?count=1",
        "get_stock_credit_trades": "stocks/005930/credit-trades",
        "get_stock_securities_lending": "stocks/005930/securities-lending",
    },
    "rankings": {
        "get_rankings": "rankings?type=TOP_GAINERS&marketCountry=KR&duration=1d",
        "get_investor_trading_rankings": "rankings/investor-trading?count=10",
    },
    "market_indicators": {
        "get_market_indicator_prices": "market-indicators/prices?symbols=KOSPI,KR_BOND_10Y",
        "get_market_indicator_candles": "market-indicators/KOSPI/candles?interval=1d",
        "get_market_indicator_investor_trading": (
            "market-indicators/KOSPI/investor-trading?interval=1d"
        ),
    },
    "sectors": {
        "list_sectors": "sectors",
        "get_sector_rankings": "sectors/rankings?type=TOP_GAINERS&marketCountry=KR&duration=1d",
        "get_sector": "sectors/100?marketCountry=KR",
        "get_sector_stocks": "sectors/100/stocks?marketCountry=KR",
        "get_sector_etfs": "sectors/100/etfs?marketCountry=KR",
    },
    "account_history": {
        "get_transactions": "transactions?limit=1",
        "list_conditional_orders": "conditional-orders?status=OPEN",
        "get_conditional_order": "conditional-orders/cond-1",
    },
    "community": {
        "get_stock_comments": (
            "/api/v4/comments?subjectType=STOCK&subjectId=stock-1&commentSortType=POPULAR"
        ),
        "get_comment_replies": "/api/v2/comments/1002/replies?replySortType=POPULAR",
    },
    "market_data": {
        "get_orderbook": "orderbook?symbol=005930",
        "get_price": "prices?symbols=005930",
        "get_prices": "prices?symbols=005930,000660",
        "get_trades": "trades?symbol=005930",
        "get_price_limit": "price-limits?symbol=005930",
        "get_candles": "candles?symbol=005930&interval=1d&count=1",
    },
    "market_info": {
        "get_exchange_rate": "exchange-rate?baseCurrency=USD&quoteCurrency=KRW",
        "get_kr_market_calendar": "market-calendar/KR?date=2026-09-15",
        "get_us_market_calendar": "market-calendar/US?date=2026-09-15",
    },
    "account_scoped": {
        "get_holdings": "holdings",
        "list_orders": "orders?status=OPEN",
        "get_order": "orders/existing-1",
        "get_buying_power": "buying-power?currency=KRW",
        "get_sellable_quantity": "sellable-quantity?symbol=005930",
        "get_commissions": "commissions",
    },
    "live_orders": {
        "create_order": "orders",
        "modify_order": "orders/mock-1/modify",
        "cancel_order": "orders/mock-1/cancel",
    },
}
CATEGORIES = {name: group for group, tools in ROUTES.items() for name in tools}
WRITES = frozenset(ROUTES["live_orders"])
ARRAY_RESULTS = {
    "list_accounts",
    "get_stocks",
    "get_stock_warnings",
    "get_prices",
    "get_trades",
    "get_market_indicator_prices",
    "get_commissions",
}


def _omit_nulls(value: object) -> object:
    if isinstance(value, dict):
        return {k: _omit_nulls(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_omit_nulls(item) for item in value]
    return value


def _expected_data(name: str, result: Any) -> Json:  # noqa: ANN401
    """Apply only the documented projections for the fixed smoke arguments."""
    if name == "get_latest_openapi_version":
        return {"result": result["info"]["version"]}
    if name == "find_account_by_number":
        return next(row for row in result if row["accountNo"] == "00000000007")
    if name in {"get_stock", "get_price"}:
        return result[0]
    if name in ARRAY_RESULTS:
        return {"result": result}
    if name in {"list_stocks", "list_sectors", "get_sector_stocks"}:
        rows = (
            result
            if name == "list_stocks"
            else result["sectors" if name == "list_sectors" else "stocks"]
        )
        limit = 1 if name == "list_stocks" else 50
        return {
            "items": rows[:limit],
            "total": len(rows),
            "offset": 0,
            "limit": limit,
            "hasNext": len(rows) > limit,
            "nextOffset": limit if len(rows) > limit else None,
        }
    return result


def _request(exchange: Exchange) -> Json:
    event = exchange.model_dump(exclude={"result"}, exclude_none=True)
    if exchange.origin == "api":
        event.setdefault("account", "1")
    return event


def expectations() -> dict[str, tuple[list[Json], Json]]:
    """Resolve unambiguous fixture requests and expected results before running the server."""
    fixtures: dict[str, list[Exchange]] = defaultdict(list)
    for exchange in load_exchanges():
        fixtures[exchange.path].append(exchange)
    expected: dict[str, tuple[list[Json], Json]] = {}
    for name, category in CATEGORIES.items():
        route = ROUTES[category][name]
        if not route:
            expected[name] = ([], {"result": SUPPORTED_OPENAPI_VERSION})
            continue
        path, _, query = route.partition("?")
        if not path.startswith("/"):
            path = "/api/v1/" + path
        filters = dict(pair.split("=", 1) for pair in query.split("&") if pair)
        matches = [
            item
            for item in fixtures[path]
            if item.query == filters
            and item.account in {None, "1"}
            and item.method == ("POST" if name in WRITES else "GET")
            and (name in WRITES or item.state in {None, "initial"})
        ]
        if len(matches) != 1:
            raise ValueError(f"{name} requires exactly one matching contract fixture")
        exchange = matches[0]
        requests = [_request(exchange)]
        if name == "get_stock_comments":
            (lookup,) = fixtures["/api/v2/stock-infos/code-or-symbol/005930"]
            requests.insert(0, _request(lookup))
        expected[name] = (requests, _expected_data(name, _omit_nulls(exchange.result)))
    return expected


def equal_json(left: object, right: object) -> bool:
    """Compare JSON with type fidelity, ignoring object key order."""
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)
