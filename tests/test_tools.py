from __future__ import annotations

from collections.abc import Sequence
from contextlib import AbstractContextManager, nullcontext
from types import TracebackType
from typing import cast
from unittest.mock import Mock

import pytest
from tossinvest import (
    Account,
    BuyingPowerResponse,
    HoldingsOverview,
    OrderCreateRequest,
    OrderModifyRequest,
    OrderOperationResponse,
    OrderResponse,
    PaginatedOrderResponse,
    PriceResponse,
)

from tossinvest_mcp.client_factory import ClientContextFactory, ExtensionsClientContextFactory
from tossinvest_mcp.config import TossInvestMCPServerConfig
from tossinvest_mcp.tools import TossInvestMCPTools


class _Accounts:
    calls = 0

    def list_accounts(self) -> list[Account]:
        self.calls += 1
        return [
            Account.model_validate(
                {"accountNo": "12345678901", "accountSeq": 1, "accountType": "BROKERAGE"}
            )
        ]


class _MarketData:
    def get_price(self, symbol: str) -> PriceResponse:
        return PriceResponse.model_validate(
            {"symbol": symbol, "lastPrice": "72000", "currency": "KRW"}
        )

    def get_prices(self, symbols: Sequence[str]) -> list[PriceResponse]:
        return [
            PriceResponse.model_validate(
                {"symbol": symbol, "lastPrice": "72000", "currency": "KRW"}
            )
            for symbol in symbols
        ]


class _Assets:
    account: str | int | None = None

    def get_holdings(
        self,
        *,
        symbol: str | None = None,
        account: str | int | None = None,
    ) -> HoldingsOverview:
        self.account = account
        assert symbol is None
        return HoldingsOverview.model_validate(
            {
                "totalPurchaseAmount": {"krw": "1000"},
                "marketValue": {"amount": {"krw": "1100"}, "amountAfterCost": {"krw": "1090"}},
                "profitLoss": {
                    "amount": {"krw": "100"},
                    "amountAfterCost": {"krw": "90"},
                    "rate": "10",
                    "rateAfterCost": "9",
                },
                "dailyProfitLoss": {"amount": {"krw": "10"}, "rate": "1"},
                "items": [],
            }
        )


class _Orders:
    account: str | int | None = None
    listed_status: str | None = None
    created_request: OrderCreateRequest | None = None
    modified_order_id: str | None = None
    modified_request: OrderModifyRequest | None = None
    canceled_order_id: str | None = None

    def list_orders(
        self,
        *,
        status: str = "OPEN",
        symbol: str | None = None,
        from_date: str | None = None,
        to_date: str | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        account: str | int | None = None,
    ) -> PaginatedOrderResponse:
        assert symbol is None
        assert from_date is None
        assert to_date is None
        assert cursor is None
        assert limit is None
        self.account = account
        self.listed_status = status
        return PaginatedOrderResponse.model_validate(
            {"orders": [], "nextCursor": None, "hasNext": False}
        )

    def get_buying_power(
        self,
        *,
        currency: str,
        account: str | int | None = None,
    ) -> BuyingPowerResponse:
        self.account = account
        return BuyingPowerResponse.model_validate(
            {"currency": currency, "cashBuyingPower": "100000"}
        )

    def create_order(
        self,
        request: OrderCreateRequest,
        *,
        account: str | int | None = None,
    ) -> OrderResponse:
        self.account = account
        self.created_request = request
        return OrderResponse.model_validate({"orderId": "order-1", "clientOrderId": "client-1"})

    def modify_order(
        self,
        order_id: str,
        request: OrderModifyRequest,
        *,
        account: str | int | None = None,
    ) -> OrderOperationResponse:
        self.account = account
        self.modified_order_id = order_id
        self.modified_request = request
        return OrderOperationResponse.model_validate({"orderId": order_id})

    def cancel_order(
        self,
        order_id: str,
        *,
        account: str | int | None = None,
    ) -> OrderOperationResponse:
        self.account = account
        self.canceled_order_id = order_id
        return OrderOperationResponse.model_validate({"orderId": order_id})


class _FakeClient:
    def __init__(self) -> None:
        self.accounts = _Accounts()
        self.market_data = _MarketData()
        self.assets = _Assets()
        self.orders = _Orders()
        self.closed = False

    def get_supported_openapi_version(self) -> str:
        return "1.2.32"

    def get_latest_openapi_version(self) -> str:
        return "1.2.32"


class _FakeClientContext(AbstractContextManager[_FakeClient]):
    def __init__(self, client: _FakeClient) -> None:
        self.client = client

    def __enter__(self) -> _FakeClient:
        return self.client

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.client.closed = True


class _Community:
    stock_code: str | None = None
    sort: str | None = None
    cursor: int | str | None = None
    count: int | None = None
    comment_id: int | str | None = None
    reply_sort: str | None = None
    last_like_count: int | None = None

    def get_stock_comments(
        self,
        stock_code: str,
        *,
        sort: str = "POPULAR",
        cursor: int | str | None = None,
        count: int | None = None,
    ) -> dict[str, object]:
        self.stock_code = stock_code
        self.sort = sort
        self.cursor = cursor
        self.count = count
        return {
            "results": [{"commentId": 1002, "message": {"message": "Community comment body"}}],
            "key": 1002,
            "totalCount": 7,
            "hasNext": True,
        }

    def get_comment_replies(
        self,
        comment_id: int | str,
        *,
        sort: str = "POPULAR",
        cursor: int | str | None = None,
        last_like_count: int | None = None,
    ) -> dict[str, object]:
        self.comment_id = comment_id
        self.reply_sort = sort
        self.cursor = cursor
        self.last_like_count = last_like_count
        return {
            "results": [
                {
                    "commentId": 1004,
                    "parentId": 1002,
                    "message": {"message": "Community reply body"},
                }
            ],
            "key": None,
            "totalCount": 1,
            "hasNext": False,
        }


class _FakeExtensionsClient:
    def __init__(self) -> None:
        self.community = _Community()
        self.closed = False


class _FakeExtensionsClientContext(AbstractContextManager[_FakeExtensionsClient]):
    def __init__(self, client: _FakeExtensionsClient) -> None:
        self.client = client

    def __enter__(self) -> _FakeExtensionsClient:
        return self.client

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.client.closed = True


def test_tools_dump_sdk_models_with_official_aliases() -> None:
    client = _FakeClient()
    tools = TossInvestMCPTools(cast(ClientContextFactory, lambda: _FakeClientContext(client)))

    account_result = tools.list_accounts()
    matched_account = tools.find_account_by_number("12345678901")
    price_result = tools.get_price("005930")
    prices_result = tools.get_prices(["005930", "000660"])

    assert account_result == [
        {"accountNo": "12345678901", "accountSeq": 1, "accountType": "BROKERAGE"}
    ]
    assert matched_account == {
        "accountNo": "12345678901",
        "accountSeq": 1,
        "accountType": "BROKERAGE",
    }
    assert price_result == {"symbol": "005930", "lastPrice": "72000", "currency": "KRW"}
    assert prices_result[1]["symbol"] == "000660"
    assert client.closed is True


def test_market_data_tool_does_not_discover_accounts() -> None:
    client = _FakeClient()
    tools = TossInvestMCPTools(cast(ClientContextFactory, lambda: _FakeClientContext(client)))

    assert tools.get_price("005930")["lastPrice"] == "72000"

    assert client.accounts.calls == 0


def test_openapi_version_tools_call_sdk_client() -> None:
    client = _FakeClient()
    tools = TossInvestMCPTools(cast(ClientContextFactory, lambda: _FakeClientContext(client)))

    assert tools.get_supported_openapi_version() == "1.2.32"
    assert tools.get_latest_openapi_version() == "1.2.32"


def test_account_scoped_tools_forward_account_override() -> None:
    client = _FakeClient()
    tools = TossInvestMCPTools(cast(ClientContextFactory, lambda: _FakeClientContext(client)))

    result = tools.get_buying_power(currency="KRW", account_seq="7")

    assert result == {"currency": "KRW", "cashBuyingPower": "100000"}
    assert client.orders.account == "7"


def test_list_orders_defaults_to_open_status() -> None:
    client = _FakeClient()
    tools = TossInvestMCPTools(cast(ClientContextFactory, lambda: _FakeClientContext(client)))

    result = tools.list_orders(account_seq="7")

    assert result == {"orders": [], "hasNext": False}
    assert client.orders.listed_status == "OPEN"
    assert client.orders.account == "7"


def test_live_order_tools_build_sdk_requests_and_forward_account() -> None:
    client = _FakeClient()
    tools = TossInvestMCPTools(cast(ClientContextFactory, lambda: _FakeClientContext(client)))

    created = tools.create_order(
        symbol="005930",
        side="BUY",
        order_type="LIMIT",
        quantity="1",
        price="72000",
        time_in_force="OPG",
        client_order_id="client-1",
        account_seq="7",
    )
    modified = tools.modify_order(
        "order-1",
        order_type="LIMIT",
        quantity="2",
        price="71000",
        account_seq="7",
    )
    canceled = tools.cancel_order("order-1", account_seq="7")

    assert created == {"orderId": "order-1", "clientOrderId": "client-1"}
    assert modified == {"orderId": "order-1"}
    assert canceled == {"orderId": "order-1"}
    assert client.orders.account == "7"
    assert client.orders.created_request is not None
    assert client.orders.created_request.model_dump(by_alias=True, exclude_none=True) == {
        "clientOrderId": "client-1",
        "symbol": "005930",
        "side": "BUY",
        "orderType": "LIMIT",
        "quantity": "1",
        "price": "72000",
        "timeInForce": "OPG",
    }
    assert client.orders.modified_order_id == "order-1"
    assert client.orders.modified_request is not None
    assert client.orders.modified_request.model_dump(by_alias=True, exclude_none=True) == {
        "orderType": "LIMIT",
        "quantity": "2",
        "price": "71000",
    }
    assert client.orders.canceled_order_id == "order-1"


def test_us_limit_order_preserves_explicit_cls_without_inventing_options() -> None:
    client = _FakeClient()
    tools = TossInvestMCPTools(cast(ClientContextFactory, lambda: _FakeClientContext(client)))

    tools.create_order(
        symbol="AAPL",
        side="BUY",
        order_type="LIMIT",
        price="200",
        quantity="1",
        time_in_force="CLS",
    )

    request = client.orders.created_request
    assert request is not None
    assert request.model_dump(by_alias=True, exclude_none=True) == {
        "symbol": "AAPL",
        "side": "BUY",
        "orderType": "LIMIT",
        "price": "200",
        "quantity": "1",
        "timeInForce": "CLS",
    }


@pytest.mark.parametrize(
    "value",
    ["", " ", "0", "000", "0.00", "-0", "-1", "1e2", "NaN", "Infinity", "1_000", " 1", "\uff11"],
)
def test_invalid_order_numbers_never_resolve_an_account_or_open_a_client(value: str) -> None:
    factory = Mock()
    resolver = Mock()
    tools = TossInvestMCPTools(factory, account_resolver=resolver)
    with pytest.raises(ValueError, match="quantity"):
        tools.create_order(symbol="AAPL", side="SELL", order_type="MARKET", quantity=value)
    with pytest.raises(ValueError, match="order_amount"):
        tools.create_order(symbol="AAPL", side="BUY", order_type="MARKET", order_amount=value)
    with pytest.raises(ValueError, match="price"):
        tools.create_order(
            symbol="005930", side="BUY", order_type="LIMIT", quantity="1", price=value
        )
    with pytest.raises(ValueError, match="quantity"):
        tools.modify_order("order-1", order_type="LIMIT", quantity=value, price="72000")
    with pytest.raises(ValueError, match="price"):
        tools.modify_order("order-1", order_type="LIMIT", price=value)
    resolver.assert_not_called()
    factory.assert_not_called()


def test_us_fractional_sell_and_amount_buy_preserve_decimal_text() -> None:
    client = _FakeClient()
    tools = TossInvestMCPTools(cast(ClientContextFactory, lambda: _FakeClientContext(client)))
    tools.create_order(symbol="AAPL", side="SELL", order_type="MARKET", quantity="0.000001")
    sale = client.orders.created_request
    assert sale is not None
    assert sale.quantity == "0.000001"
    assert sale.order_amount is None

    tools.create_order(symbol="AAPL", side="BUY", order_type="MARKET", order_amount="25.50")
    buy = client.orders.created_request
    assert buy is not None
    assert buy.order_amount == "25.50"
    assert buy.quantity is None


def test_quantity_free_us_modification_checks_the_same_account_and_symbol() -> None:
    client = Mock()
    client.orders.get_order.return_value = Mock(order_id="order-1", symbol="AAPL")
    client.stocks.get_stock.return_value = Mock(symbol="AAPL", market="NASDAQ")
    client.orders.modify_order.return_value = OrderOperationResponse.model_validate(
        {"orderId": "order-1"}
    )
    tools = TossInvestMCPTools(lambda: nullcontext(client))
    tools.modify_order("order-1", order_type="LIMIT", price="180.50", account_seq="7")
    client.orders.get_order.assert_called_once_with("order-1", account="7")
    client.stocks.get_stock.assert_called_once_with("AAPL")
    client.orders.modify_order.assert_called_once_with(
        "order-1",
        OrderModifyRequest.model_validate({"orderType": "LIMIT", "price": "180.50"}),
        account="7",
    )


@pytest.mark.parametrize(
    ("returned_id", "symbol", "market"),
    [("other", "AAPL", "NYSE"), ("order-1", "MSFT", "NASDAQ"), ("order-1", "AAPL", "UNKNOWN")],
)
def test_unverified_order_cannot_be_modified_without_quantity(
    returned_id: str, symbol: str, market: str
) -> None:
    client = Mock()
    client.orders.get_order.return_value = Mock(order_id=returned_id, symbol="AAPL")
    client.stocks.get_stock.return_value = Mock(symbol=symbol, market=market)
    tools = TossInvestMCPTools(lambda: nullcontext(client))
    with pytest.raises(ValueError, match=r"verify|verified"):
        tools.modify_order("order-1", order_type="LIMIT", price="180")
    client.orders.modify_order.assert_not_called()


def test_stock_comments_tool_uses_extensions_client() -> None:
    client = _FakeClient()
    extensions_client = _FakeExtensionsClient()
    tools = TossInvestMCPTools(
        cast(ClientContextFactory, lambda: _FakeClientContext(client)),
        extensions_client_factory=cast(
            ExtensionsClientContextFactory,
            lambda: _FakeExtensionsClientContext(extensions_client),
        ),
    )

    result = tools.get_stock_comments("aapl", sort="RECENT", cursor=1003, count=2)

    assert result == {
        "results": [{"commentId": 1002, "message": {"message": "Community comment body"}}],
        "key": 1002,
        "totalCount": 7,
        "hasNext": True,
    }
    assert extensions_client.community.stock_code == "aapl"
    assert extensions_client.community.sort == "RECENT"
    assert extensions_client.community.cursor == 1003
    assert extensions_client.community.count == 2
    assert extensions_client.closed is True


def test_comment_replies_tool_uses_extensions_client() -> None:
    client = _FakeClient()
    extensions_client = _FakeExtensionsClient()
    tools = TossInvestMCPTools(
        cast(ClientContextFactory, lambda: _FakeClientContext(client)),
        extensions_client_factory=cast(
            ExtensionsClientContextFactory,
            lambda: _FakeExtensionsClientContext(extensions_client),
        ),
    )

    result = tools.get_comment_replies(1002, sort="NEWEST", cursor=1003, last_like_count=12)

    assert result == {
        "results": [
            {
                "commentId": 1004,
                "parentId": 1002,
                "message": {"message": "Community reply body"},
            }
        ],
        "key": None,
        "totalCount": 1,
        "hasNext": False,
    }
    assert extensions_client.community.comment_id == 1002
    assert extensions_client.community.reply_sort == "NEWEST"
    assert extensions_client.community.cursor == 1003
    assert extensions_client.community.last_like_count == 12
    assert extensions_client.closed is True


def test_tools_reuse_account_list_cache_for_account_resolution() -> None:
    client = _FakeClient()
    config = TossInvestMCPServerConfig(
        client_id="client-id",
        client_secret="client-secret",
        account_number="12345678901",
    )
    tools = TossInvestMCPTools(
        cast(ClientContextFactory, lambda: _FakeClientContext(client)),
        account_resolver=config.account_seq_for_tool,
        account_list_cache_getter=config.cached_account_list,
        account_list_observer=config.cache_account_list,
    )

    assert tools.list_accounts()[0]["accountSeq"] == 1
    assert tools.get_holdings()["items"] == []

    assert client.accounts.calls == 1
    assert client.assets.account == 1
