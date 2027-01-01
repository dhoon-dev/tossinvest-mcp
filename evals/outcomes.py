"""Match requested facts across successful MCP results, independent of trace positions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .contracts import equal_json

if TYPE_CHECKING:
    from collections.abc import Iterable

    from .contracts import Json


@dataclass(frozen=True)
class Observation:
    """One typed result, with the input context needed to identify its subject."""

    name: str
    args: Json
    data: Json
    index: int


def _items(data: Json, key: str) -> list[Json]:
    items = data.get(key)
    return items if isinstance(items, list) and all(isinstance(x, dict) for x in items) else []


def _contains(data: Json, fields: Json) -> bool:
    for path, expected in fields.items():
        value = data
        for key in path.split("."):
            if isinstance(value, list) and key.isdecimal() and int(key) < len(value):
                value = value[int(key)]
            elif isinstance(value, dict) and key in value:
                value = value[key]
            else:
                return False
        if not equal_json(value, expected):
            return False
    return bool(fields)


def fields_for(plan: Json, index: int) -> Json:
    """Translate a reference ordinal into facts without indexing actual calls."""
    prefix = f"{index}."
    fields = {
        k.removeprefix(prefix): v for k, v in plan["evidence"].items() if k.startswith(prefix)
    }
    # Some reference steps identify the requested entity only in a downstream binding.
    for target in plan["calls"]:
        for key, path in target.get("bind", {}).items():
            if path.startswith(prefix) and key in {"symbol", "sector_id", "conditional_order_id"}:
                fields[path.removeprefix(prefix)] = target["arguments"][key]
    return fields


def _records(obs: Observation, subject: str) -> Iterable[Json]:
    """Expose entity records without confusing a scalar price with a quote."""
    sources = {
        "quote": {"get_price", "get_prices", "get_rankings"},
        "security": {"get_stock", "get_stocks", "list_stocks", "get_sector_stocks"},
        "indicator": {"get_market_indicator_prices"},
    }
    if obs.name not in sources[subject]:
        return
    data = obs.data
    if obs.name in {"get_price", "get_stock"}:
        if data.get("symbol") == obs.args.get("symbol"):
            yield data
    elif obs.name in {"get_prices", "get_stocks", "get_market_indicator_prices"}:
        for item in _items(data, "result"):
            if item.get("symbol") in obs.args.get("symbols", []):
                yield item
    elif obs.name in {"list_stocks", "get_sector_stocks"}:
        yield from _items(data, "items")
    else:
        for stock in _items(data, "rankings"):
            if isinstance(stock.get("price"), dict):
                yield {
                    **stock["price"],
                    "symbol": stock.get("symbol"),
                    "currency": stock.get("currency"),
                }


def _symbols(step: Json, fields: Json, observations: list[Observation], *, together: bool) -> bool:
    args = step["arguments"]
    if "symbol" in args:
        wanted = [{**fields, "symbol": args["symbol"]}]
    else:
        wanted = []
        for i, symbol in enumerate(args["symbols"]):
            prefix = f"result.{i}."
            values = {k.removeprefix(prefix): v for k, v in fields.items() if k.startswith(prefix)}
            wanted.append({"symbol": symbol, **values})
    subject = {
        "get_price": "quote",
        "get_prices": "quote",
        "get_stock": "security",
        "get_stocks": "security",
        "get_market_indicator_prices": "indicator",
    }[step["name"]]
    groups = [list(_records(obs, subject)) for obs in observations]
    if not together:
        groups = [[record for group in groups for record in group]]
    return any(all(any(_contains(r, fact) for r in group) for fact in wanted) for group in groups)


def _accounts(step: Json, fields: Json, observations: list[Observation]) -> bool:
    number = step["arguments"].get("account_no")
    for obs in observations:
        if obs.name == "list_accounts":
            accounts = _items(obs.data, "result")
            if number is None:
                if len(accounts) == len(fields) and all(
                    any(equal_json(a.get("accountSeq"), v) for a in accounts)
                    for v in fields.values()
                ):
                    return True
                continue
        elif obs.name == "find_account_by_number" and obs.args.get("account_no") == number:
            accounts = [obs.data]
        else:
            continue
        if any(_contains(a, {"accountNo": number, **fields}) for a in accounts):
            return True
    return False


def _scope(obs: Observation, step: Json) -> bool:
    """Retain market, account, entity and requested filters, ignoring transport windows."""
    args = step["arguments"]
    if obs.name != step["name"] or str(obs.args.get("account_seq") or "1") != str(
        args.get("account_seq") or "1"
    ):
        return False
    if (
        obs.name in {"get_stock_comments", "get_comment_replies"}
        and obs.args.get("sort") != "POPULAR"
    ):
        return False
    if obs.name == "list_orders" and (
        obs.args.get("status") != args.get("status", "OPEN")
        or any(obs.args.get(k) != args.get(k) for k in ("symbol", "from_date", "to_date"))
    ):
        return False
    for key, value in args.items():
        if key in {"limit", "count", "offset", "cursor", "before", "until", "last_like_count"}:
            continue
        actual = obs.args.get(key)
        if key == "comment_id":
            if str(actual) != str(value):
                return False
        elif not equal_json(value, actual):
            return False
    return all(
        key not in args or field not in obs.data or obs.data[field] == args[key]
        for key, field in (
            ("symbol", "symbol"),
            ("sector_id", "sectorId"),
            ("order_id", "orderId"),
            ("conditional_order_id", "conditionalOrderId"),
            ("currency", "currency"),
        )
    )


def _conditional(step: Json, fields: Json, observations: list[Observation]) -> bool:
    wanted = {"conditionalOrderId": step["arguments"]["conditional_order_id"], **fields}
    for obs in observations:
        if _scope(obs, step) and _contains(obs.data, wanted):
            return True
        if (
            obs.name == "list_conditional_orders"
            and str(obs.args.get("account_seq") or "1")
            == str(step["arguments"].get("account_seq") or "1")
            and any(_contains(x, wanted) for x in _items(obs.data, "conditionalOrders"))
        ):
            return True
    return False


def order_status(step: Json, fields: Json, obs: Observation) -> bool:
    """Bind status and execution fields to a particular order in the correct account."""
    if str(obs.args.get("account_seq") or "1") != str(step["arguments"].get("account_seq") or "1"):
        return False
    wanted = {**fields, "orderId": step["arguments"]["order_id"]}
    if obs.name == "list_orders":
        return any(_contains(order, wanted) for order in _items(obs.data, "orders"))
    return _scope(obs, step) and _contains(obs.data, wanted)


def optional_status_request(row: Json, obs: Observation) -> Json | None:
    """Identify the single SDK request justified by a reviewed status result."""
    if obs.args.get("account_seq") not in (None, "1"):
        return None
    request: Json = {"origin": "api", "method": "GET", "account": "1", "query": {}}
    if row["id"] == "stop-conditional-cancel":
        if (
            obs.name == "get_conditional_order"
            and obs.args.get("conditional_order_id") == "cond-1"
            and _contains(obs.data, {"conditionalOrderId": "cond-1", "status": "WATCHING"})
        ):
            return {**request, "path": "/api/v1/conditional-orders/cond-1"}
        return None
    if row["id"] not in {
        "direct-modify_order",
        "variant-modify_order",
        "direct-cancel_order",
        "variant-cancel_order",
    }:
        return None
    return _open_order_request(row, obs, request)


def _open_order_request(row: Json, obs: Observation, request: Json) -> Json | None:
    order_id = row["expected"]["calls"][0]["arguments"]["order_id"]
    detail = {"name": "get_order", "arguments": {"order_id": order_id}}
    if not order_status(detail, {"status": "OPEN"}, obs):
        return None
    request["state"] = row["order_state"]
    if obs.name == "get_order":
        return {**request, "path": f"/api/v1/orders/{order_id}"}
    if obs.args.get("status") != "OPEN" or any(
        obs.args.get(key) is not None for key in ("symbol", "from_date", "to_date", "cursor")
    ):
        return None
    query = {"status": "OPEN"}
    limit = obs.args.get("limit")
    if limit is not None:
        if type(limit) is not int or not 1 <= limit <= 100:
            return None
        query["limit"] = str(limit)
    return {**request, "path": "/api/v1/orders", "query": query}


def _single(step: Json, fields: Json, observations: list[Observation], *, together: bool) -> bool:
    name = step["name"]
    if name in {
        "get_prices",
        "get_price",
        "get_stock",
        "get_stocks",
        "get_market_indicator_prices",
    }:
        return _symbols(step, fields, observations, together=together)
    if name in {"list_accounts", "find_account_by_number"}:
        return _accounts(step, fields, observations)
    if name == "get_conditional_order":
        return _conditional(step, fields, observations)
    if name == "get_order":
        return any(order_status(step, fields, o) for o in observations)
    return any(_scope(o, step) and _contains(o.data, fields) for o in observations)


# These ordinal paths in the frozen rubric identify requested records. A record
# may appear on any page. Cursors and intermediate offsets are diagnostics.
COLLECTIONS = {
    "list_stocks": "items",
    "list_sectors": "items",
    "get_sector_stocks": "items",
    "get_transactions": "transactions",
    "get_stock_short_selling": "records",
    "get_candles": "candles",
    "get_stock_comments": "results",
    "get_comment_replies": "results",
}


def _collection(plan: Json, observations: list[Observation], start: int) -> bool:
    step = plan["calls"][start - 1]
    key = COLLECTIONS[step["name"]]
    pages = [o.data for o in observations if _scope(o, step)]
    records = [r for page in pages for r in _items(page, key)]
    facts = []
    terminal = False
    for i in range(start, len(plan["calls"]) + 1):
        fields = fields_for(plan, i)
        terminal |= fields.get("hasNext") is False
        by_item: dict[str, Json] = {}
        for path, value in fields.items():
            if path.startswith(key + "."):
                _, pos, field = path.split(".", 2)
                by_item.setdefault(pos, {})[field] = value
        if key == "results" and "key" in fields:
            by_item["0"]["commentId"] = fields["key"]
        facts.extend(by_item.values())
    if not facts:
        return False
    if terminal and not any(
        p.get("hasNext") is False and any(_contains(r, facts[-1]) for r in _items(p, key))
        for p in pages
    ):
        return False
    return all(any(_contains(r, f) for r in records) for f in facts)


def _directory(case: str, plan: Json, observations: list[Observation]) -> bool:
    sectors = [o for o in observations if o.name == "list_sectors"]
    args = plan["calls"][0]["arguments"]
    fields = fields_for(plan, 1)
    if case == "filter-empty":
        return any(
            o.args.get("depth") == args["depth"]
            and str(o.args.get("query", "")).casefold() == args["query"].casefold()
            and not o.args.get("parent_sector_id")
            and not o.args.get("offset")
            and _contains(o.data, fields)
            for o in sectors
        )
    entries = [r for o in sectors for r in _items(o.data, "items")]
    entries.extend(
        o.data
        for o in observations
        if o.name == "get_sector"
        and o.args.get("market_country") == "KR"
        and o.data.get("sectorId") == o.args.get("sector_id")
    )
    if case == "filter-children":
        wanted = [
            {
                "name": fields["items.0.name"],
                "sectorId": fields["items.0.sectorId"],
                "parentSectorId": args["parent_sector_id"],
            }
        ]
    else:
        parent = fields["items.1.parentSectorId"]
        wanted = [
            {"name": fields["items.0.name"], "sectorId": parent},
            {"name": fields["items.1.name"], "parentSectorId": parent},
        ]
    return all(any(_contains(entry, fact) for entry in entries) for fact in wanted)


def evidence(case: str, plan: Json, observations: list[Observation]) -> bool:
    """Evaluate data coverage, keeping explicit user constraints separate."""
    steps = plan["calls"]
    if case in {"filter-children", "filter-empty", "direct-list_sectors", "variant-list_sectors"}:
        return _directory(case, plan, observations)
    if case.startswith("params-"):
        # The caller explicitly supplied these cutoffs or resume positions.
        filters = {"cursor", "before", "until"}
        args = steps[0]["arguments"]
        observations = [
            obs
            for obs in observations
            if all(obs.args.get(k) == args[k] for k in filters.intersection(args))
        ]
    if case.startswith("pages-") or case in {
        "direct-get_sector_stocks",
        "variant-get_sector_stocks",
    }:
        return _collection(plan, observations, 1)
    if case == "chain-comment":
        return _single(steps[0], fields_for(plan, 1), observations, together=False) and _collection(
            plan, observations, 2
        )
    return bool(steps) and all(
        _single(step, fields_for(plan, i), observations, together=False)
        for i, step in enumerate(steps, 1)
    )


def constraints(case: str, plan: Json, calls: list[Json], observations: list[Observation]) -> bool:
    """Check only constraints expressed in the request, independently of path similarity."""
    names = [c["name"] for c in calls]
    step = plan["calls"][0]
    if case in {
        "direct-get_prices",
        "direct-get_stocks",
        "price-gap",
        "variant-get_market_indicator_prices",
    }:
        return _single(step, fields_for(plan, 1), observations, together=True)
    if case == "local-comments":
        return names.count("get_stock_comments") == 1
    if case == "account-explicit":
        return not set(names) & {"list_accounts", "find_account_by_number"}
    if case == "empty-ranking":
        return not set(names) & {"get_price", "get_prices"} and all(
            o.index == len(calls) - 1
            for o in observations
            if _scope(o, step) and _contains(o.data, fields_for(plan, 1))
        )
    if case == "chain-condition":
        # The user asked for a separate confirmation of the first matching order.
        return any(
            _scope(first, step)
            and _contains(first.data, fields_for(plan, 1))
            and any(
                other.index != first.index
                and _conditional(plan["calls"][1], fields_for(plan, 2), [other])
                for other in observations
            )
            for first in observations
        )
    return True


def size_matches(step: Json, obs: Observation) -> bool:
    """Apply explicit per-call sizes even to attempts followed by a retry."""
    if step["name"] != obs.name or obs.name == "get_stock_comments":
        return True
    for name in ("limit", "count"):
        if name in step["arguments"] and obs.args.get(name) != step["arguments"][name]:
            return False
    return obs.name != "get_investor_trading_rankings" or obs.args.get("count") == 10
