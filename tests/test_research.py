from __future__ import annotations

from typing import Any

import pytest
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pytest_httpx import HTTPXMock

from tossinvest_mcp.config import TossInvestMCPServerConfig
from tossinvest_mcp.server import create_server

from .conftest import BASE_URL, account_payload, add_api_response, add_token_response


@pytest.fixture
def server() -> FastMCP:
    return create_server(TossInvestMCPServerConfig("id", "secret", account_number="12345678901"))


def mock_get(httpx_mock: HTTPXMock, path: str, result: object) -> None:
    add_token_response(httpx_mock)
    add_api_response(httpx_mock, method="GET", url=f"{BASE_URL}/api/v1/{path}", result=result)


async def call(server: FastMCP, name: str, **kwargs: object) -> dict[str, Any]:
    result: object = await server.call_tool(name, kwargs)
    assert isinstance(result, tuple)
    _, structured = result
    assert isinstance(structured, dict)
    return structured


async def test_supported_version_from_installed_sdk(server: FastMCP) -> None:
    assert await call(server, "get_supported_openapi_version") == {"result": "1.2.32"}


@pytest.mark.parametrize("name", ["get_stock", "get_stocks"])
async def test_etf_without_english_name(server: FastMCP, httpx_mock: HTTPXMock, name: str) -> None:
    stock = {
        "symbol": "091160",
        "name": "Sample ETF",
        "market": "KOSPI",
        "isinCode": "TEST",
        "securityType": "ETF",
        "isCommonShare": False,
        "status": "ACTIVE",
        "currency": "KRW",
        "sharesOutstanding": "500",
    }
    mock_get(httpx_mock, "stocks?symbols=091160", [stock])
    if name == "get_stock":
        assert await call(server, name, symbol="091160") == stock
    else:
        assert await call(server, name, symbols=["091160"]) == {"result": [stock]}


async def test_listings_filter_before_paging_without_caching(
    server: FastMCP, httpx_mock: HTTPXMock
) -> None:
    path = "stocks/all?market=NASDAQ&status=ACTIVE&securityType=FOREIGN_STOCK&commonShare=true"
    stocks = [
        {
            "symbol": symbol,
            "name": name,
            "isinCode": symbol,
            "isCommonShare": True,
            "securityType": "FOREIGN_STOCK",
        }
        for symbol, name in [("ABC", "Other"), ("CHIP", "First"), ("XYZ", "Chip Maker")]
    ]
    args = {
        "market": "NASDAQ",
        "status": "ACTIVE",
        "security_type": "FOREIGN_STOCK",
        "common_share": True,
        "query": "chiP",
        "limit": 1,
    }
    mock_get(httpx_mock, path, stocks)
    first = await call(server, "list_stocks", **args)
    assert first == {
        "total": 2,
        "limit": 1,
        "offset": 0,
        "hasNext": True,
        "nextOffset": 1,
        "items": [stocks[1]],
    }
    updated = {**stocks[2], "name": "Chip Maker Inc."}
    mock_get(httpx_mock, path, [*stocks[:2], updated])
    second = await call(server, "list_stocks", offset=first["nextOffset"], **args)
    assert second == {
        "total": 2,
        "limit": 1,
        "offset": 1,
        "hasNext": False,
        "nextOffset": None,
        "items": [updated],
    }


async def test_sector_search_filters_before_paging(server: FastMCP, httpx_mock: HTTPXMock) -> None:
    sectors = [
        {"sectorId": "1", "name": "Hardware", "depth": 0, "parentSectorId": None},
        {"sectorId": "2", "name": "Sensors", "depth": 1, "parentSectorId": "1"},
        {"sectorId": "3", "name": "Chips", "depth": 1, "parentSectorId": "1"},
        {"sectorId": "4", "name": "Chips", "depth": 1, "parentSectorId": "9"},
        {"sectorId": "10", "name": "AI chips", "depth": 1, "parentSectorId": "1"},
        {"sectorId": "11", "name": "Memory chips", "depth": 2, "parentSectorId": "3"},
    ]
    filters = {"query": " cHiP ", "depth": 1, "parent_sector_id": "1", "limit": 1}
    mock_get(httpx_mock, "sectors", {"sectors": sectors})
    first = await call(server, "list_sectors", **filters)
    assert first == {
        "items": [sectors[2]],
        "total": 2,
        "limit": 1,
        "offset": 0,
        "hasNext": True,
        "nextOffset": 1,
    }
    mock_get(httpx_mock, "sectors", {"sectors": sectors})
    last = await call(server, "list_sectors", offset=first["nextOffset"], **filters)
    assert last["items"] == [sectors[4]]
    assert last["hasNext"] is False
    assert last["nextOffset"] is None


@pytest.mark.parametrize(
    ("filters", "expected_ids"),
    [
        ({}, ["1", "2", "3"]),
        ({"depth": 0}, ["1"]),
        ({"parent_sector_id": "1"}, ["2"]),
        ({"query": "chip"}, ["2", "3"]),
        ({"depth": 2, "parent_sector_id": "1"}, []),
    ],
)
async def test_sector_hierarchy(
    server: FastMCP, httpx_mock: HTTPXMock, filters: dict[str, object], expected_ids: list[str]
) -> None:
    sectors = [
        {"sectorId": "1", "name": "Hardware", "depth": 0, "parentSectorId": None},
        {"sectorId": "2", "name": "Chips", "depth": 1, "parentSectorId": "1"},
        {"sectorId": "3", "name": "Memory chips", "depth": 2, "parentSectorId": "2"},
    ]
    mock_get(httpx_mock, "sectors", {"sectors": sectors})
    page = await call(server, "list_sectors", **filters)
    assert [row["sectorId"] for row in page["items"]] == expected_ids
    assert page["total"] == len(expected_ids)
    assert page["limit"] == 50
    assert page["offset"] == 0
    assert page["nextOffset"] is None


async def test_sector_stock_order_and_empty_page(server: FastMCP, httpx_mock: HTTPXMock) -> None:
    path = "sectors/100/stocks?marketCountry=KR"
    stocks = [
        {
            "symbol": symbol,
            "name": symbol,
            "currency": "KRW",
            "volume": None,
            "tradingAmount": None,
            "marketCapitalization": value,
        }
        for symbol, value in [("999999", "120"), ("111111", "99")]
    ]
    mock_get(httpx_mock, path, {"stocks": stocks})
    first = await call(server, "get_sector_stocks", sector_id="100", market_country="KR")
    assert first["limit"] == 50
    assert [s["symbol"] for s in first["items"]] == ["999999", "111111"]
    mock_get(httpx_mock, path, {"stocks": stocks})
    empty = await call(server, "get_sector_stocks", sector_id="100", market_country="KR", offset=2)
    assert empty["items"] == []
    assert empty["total"] == 2
    assert empty["nextOffset"] is None


@pytest.mark.parametrize(
    "name",
    [
        "get_stock_investor_trading",
        "get_stock_program_trades",
        "get_stock_short_selling",
        "get_stock_credit_trades",
        "get_stock_securities_lending",
    ],
)
async def test_stock_trend_pages(server: FastMCP, httpx_mock: HTTPXMock, name: str) -> None:
    suffix = name.removeprefix("get_stock_").replace("_", "-")
    page = {"records": [], "nextUntil": "2026-09-01"}
    mock_get(httpx_mock, f"stocks/005930/{suffix}?count=2&until=2026-09-03", page)
    assert await call(server, name, symbol="005930", count=2, until="2026-09-03") == page


async def test_investor_ranking_default(server: FastMCP, httpx_mock: HTTPXMock) -> None:
    group = {"rankedAt": "2026-09-01T15:30:00+09:00", "netBuyRankings": [], "netSellRankings": []}
    rankings = {"individual": group, "foreigner": group, "institution": group}
    mock_get(httpx_mock, "rankings/investor-trading?count=10", rankings)
    assert await call(server, "get_investor_trading_rankings") == rankings


@pytest.mark.parametrize(
    ("name", "args", "path", "payload"),
    [
        (
            "get_rankings",
            {
                "ranking_type": "TOP_GAINERS",
                "market_country": "US",
                "duration": "1d",
                "exclude_investment_caution": False,
                "count": 5,
            },
            "rankings?type=TOP_GAINERS&marketCountry=US&duration=1d&excludeInvestmentCaution=false&count=5",
            {"rankings": []},
        ),
        (
            "get_market_indicator_candles",
            {
                "symbol": "KOSPI",
                "interval": "1m",
                "before": "2026-09-01T10:00:00+09:00",
                "count": 1,
            },
            "market-indicators/KOSPI/candles?interval=1m&count=1&before=2026-09-01T10%3A00%3A00%2B09%3A00",
            {"candles": [], "nextBefore": "2026-09-01T09:59:00+09:00"},
        ),
        (
            "get_market_indicator_investor_trading",
            {"symbol": "KOSDAQ", "interval": "1w", "count": 1, "until": "2026-09-01"},
            "market-indicators/KOSDAQ/investor-trading?interval=1w&count=1&until=2026-09-01",
            {"records": []},
        ),
        (
            "get_sector_rankings",
            {"ranking_type": "MARKET_TRADING_AMOUNT", "market_country": "KR", "duration": "1mo"},
            "sectors/rankings?type=MARKET_TRADING_AMOUNT&marketCountry=KR&duration=1mo",
            {"rankings": []},
        ),
        (
            "get_sector",
            {"sector_id": "100", "market_country": "US"},
            "sectors/100?marketCountry=US",
            {
                "sectorId": "100",
                "name": "Sample",
                "depth": 1,
                "parentSectorId": "10",
                "summary": "Test",
                "performance": {"changeRates": []},
            },
        ),
        (
            "get_sector_etfs",
            {"sector_id": "100", "market_country": "US"},
            "sectors/100/etfs?marketCountry=US",
            {"etfs": [{"symbol": "ABC", "name": "Test"}]},
        ),
    ],
)
async def test_research_queries(
    server: FastMCP,
    httpx_mock: HTTPXMock,
    name: str,
    args: dict[str, object],
    path: str,
    payload: dict[str, object],
) -> None:
    mock_get(httpx_mock, path, payload)
    assert await call(server, name, **args) == payload


async def test_market_indicator_prices(server: FastMCP, httpx_mock: HTTPXMock) -> None:
    prices = [
        {"symbol": "KOSPI", "lastPrice": "1000"},
        {"symbol": "KR_BOND_10Y", "lastPrice": "3.25"},
    ]
    mock_get(httpx_mock, "market-indicators/prices?symbols=KOSPI%2CKR_BOND_10Y", prices)
    result = await call(server, "get_market_indicator_prices", symbols=["KOSPI", "KR_BOND_10Y"])
    assert result["result"] == prices


async def test_transactions_resolve_account_lazily(server: FastMCP, httpx_mock: HTTPXMock) -> None:
    mock_get(httpx_mock, "accounts", [account_payload(7)])
    page = {"transactions": [], "hasNext": True, "nextCursor": "next"}
    mock_get(
        httpx_mock,
        "transactions?transactionTypes=BUY%2CSELL&from=2026-09-01&to=2026-09-30&cursor=abc&limit=20",
        page,
    )
    assert (
        await call(
            server,
            "get_transactions",
            transaction_types=["BUY", "SELL"],
            from_date="2026-09-01",
            to_date="2026-09-30",
            cursor="abc",
            limit=20,
        )
        == page
    )
    assert httpx_mock.get_requests(method="GET")[-1].headers["X-Tossinvest-Account"] == "7"


@pytest.mark.parametrize(
    ("name", "args", "path", "payload"),
    [
        (
            "list_conditional_orders",
            {"status": "OPEN", "symbol": "AAPL", "cursor": "abc", "limit": 5},
            "conditional-orders?status=OPEN&symbol=AAPL&cursor=abc&limit=5",
            {"conditionalOrders": [], "hasNext": True, "nextCursor": "def"},
        ),
        (
            "get_conditional_order",
            {"conditional_order_id": "order-1"},
            "conditional-orders/order-1",
            {
                "conditionalOrderId": "order-1",
                "type": "SINGLE",
                "status": "WATCHING",
                "symbol": "AAPL",
                "market": "US",
                "quantity": "1",
                "orderType": "MARKET",
                "first": {
                    "type": "STOP",
                    "status": "WATCHING",
                    "orderSide": "SELL",
                    "triggerPrice": "100",
                },
                "createdAt": "2026-09-01T10:00:00+09:00",
            },
        ),
        (
            "list_orders",
            {"status": "CLOSED", "cursor": "abc", "limit": 1},
            "orders?status=CLOSED&cursor=abc&limit=1",
            {"orders": [], "hasNext": True, "nextCursor": "def"},
        ),
    ],
)
async def test_order_history_account_override(
    server: FastMCP,
    httpx_mock: HTTPXMock,
    name: str,
    args: dict[str, object],
    path: str,
    payload: dict[str, object],
) -> None:
    mock_get(httpx_mock, path, payload)
    assert await call(server, name, account_seq="9", **args) == payload
    assert httpx_mock.get_requests(method="GET")[0].headers["X-Tossinvest-Account"] == "9"


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("list_stocks", {"market": "KOSPI", "limit": 0}),
        ("list_stocks", {"market": "KOSPI", "offset": -1}),
        ("list_sectors", {"depth": 3}),
        ("list_sectors", {"limit": 101}),
        ("list_sectors", {"offset": -1}),
        ("get_sector_stocks", {"market_country": "US", "sector_id": "100", "limit": 101}),
        ("get_investor_trading_rankings", {"count": 101}),
        ("get_market_indicator_investor_trading", {"symbol": "AAPL", "interval": "1d"}),
        ("list_conditional_orders", {}),
        ("get_transactions", {"transaction_types": ["INVALID"]}),
    ],
)
async def test_invalid_inputs_before_network(
    server: FastMCP, httpx_mock: HTTPXMock, name: str, args: dict[str, object]
) -> None:
    with pytest.raises(ToolError, match="validation error"):
        await server.call_tool(name, args)
    assert not httpx_mock.get_requests()
