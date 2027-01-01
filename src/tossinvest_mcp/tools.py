"""Read-only MCP tool implementations backed by public TossInvest SDK APIs."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from decimal import Decimal
from typing import cast

from pydantic import BaseModel
from tossinvest import (
    Account,
    CandleInterval,
    CurrencyCode,
    InvestorTradingInterval,
    MarketCountry,
    OrderCreateRequest,
    OrderListStatus,
    OrderModifyRequest,
    OrderSide,
    OrderTimeInForce,
    OrderType,
    RankingDuration,
    RankingType,
    SectorRankingDuration,
    SectorRankingType,
    SecurityType,
    StockMarket,
    StockStatus,
    TossInvestClient,
    TransactionType,
)
from tossinvest_extensions import CommentSortType, ReplySortType, TossInvestExtensionsClient

from .accounts import find_account_by_number
from .client_factory import ClientContextFactory, ExtensionsClientContextFactory

type AccountResolver = Callable[[str | int | None], str | int | None]
type AccountListCacheGetter = Callable[[], list[Account] | None]
type AccountListObserver = Callable[[list[Account]], None]


@dataclass(frozen=True, slots=True)
class TossInvestMCPTools:
    """Read-only TossInvest operations exposed through MCP."""

    client_factory: ClientContextFactory
    account_resolver: AccountResolver | None = None
    account_list_cache_getter: AccountListCacheGetter | None = None
    account_list_observer: AccountListObserver | None = None
    extensions_client_factory: ExtensionsClientContextFactory | None = None

    def get_supported_openapi_version(self) -> str:
        """Return the official OpenAPI version modeled by the SDK release."""
        with self.client_factory() as client:
            return client.get_supported_openapi_version()

    def get_latest_openapi_version(self) -> str:
        """Fetch and return the latest official TossInvest OpenAPI version."""
        with self.client_factory() as client:
            return client.get_latest_openapi_version()

    def list_accounts(self) -> list[dict[str, object]]:
        """List accounts available to the authenticated OAuth client."""
        cached_accounts = self._cached_accounts()
        if cached_accounts is not None:
            return _dump_model_list(cached_accounts)
        with self.client_factory() as client:
            accounts = client.accounts.list_accounts()
            self._observe_accounts(accounts)
            return _dump_model_list(accounts)

    def find_account_by_number(self, account_no: str) -> dict[str, object]:
        """Return the account matching an official accountNo."""
        cached_accounts = self._cached_accounts()
        if cached_accounts is not None:
            return _dump_model(find_account_by_number(cached_accounts, account_no))
        with self.client_factory() as client:
            accounts = client.accounts.list_accounts()
            self._observe_accounts(accounts)
            account = find_account_by_number(accounts, account_no)
            return _dump_model(account)

    def get_stock(self, symbol: str) -> dict[str, object]:
        """Return one stock master record."""
        with self.client_factory() as client:
            return _dump_model(client.stocks.get_stock(symbol))

    def get_stocks(self, symbols: Sequence[str]) -> list[dict[str, object]]:
        """Return stock master records for one or more symbols."""
        with self.client_factory() as client:
            return _dump_model_list(client.stocks.get_stocks(symbols))

    def get_stock_warnings(self, symbol: str) -> list[dict[str, object]]:
        """Return trading warnings for a symbol."""
        with self.client_factory() as client:
            return _dump_model_list(client.stocks.get_stock_warnings(symbol))

    def list_stocks(
        self,
        *,
        market: StockMarket,
        status: StockStatus | None = None,
        security_type: SecurityType | None = None,
        common_share: bool | None = None,
        query: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, object]:
        """List stocks on one exchange, defaulting to active listings."""
        _validate_pagination(limit, offset)
        with self.client_factory() as client:
            stocks = client.stocks.list_stocks(
                market=market, status=status, security_type=security_type, common_share=common_share
            )
        if query:
            needle = query.strip().casefold()
            stocks = [
                stock
                for stock in stocks
                if needle in stock.symbol.casefold() or needle in stock.name.casefold()
            ]
        return _paginate(stocks, limit=limit, offset=offset)

    def get_stock_investor_trading(
        self, symbol: str, *, count: int | None = None, until: str | None = None
    ) -> dict[str, object]:
        """Return daily investor volumes in shares for a Korean stock."""
        with self.client_factory() as client:
            return _dump_model(
                client.stocks.get_stock_investor_trading(symbol=symbol, count=count, until=until)
            )

    def get_stock_program_trades(
        self, symbol: str, *, count: int | None = None, until: str | None = None
    ) -> dict[str, object]:
        """Return daily KRX program trading volumes for a Korean stock."""
        with self.client_factory() as client:
            return _dump_model(
                client.stocks.get_stock_program_trades(symbol=symbol, count=count, until=until)
            )

    def get_stock_short_selling(
        self, symbol: str, *, count: int | None = None, until: str | None = None
    ) -> dict[str, object]:
        """Return daily short sale volumes, amounts and ratios for a Korean stock."""
        with self.client_factory() as client:
            return _dump_model(
                client.stocks.get_stock_short_selling(symbol=symbol, count=count, until=until)
            )

    def get_stock_credit_trades(
        self, symbol: str, *, count: int | None = None, until: str | None = None
    ) -> dict[str, object]:
        """Return daily margin and stock loan activity for a Korean stock."""
        with self.client_factory() as client:
            return _dump_model(
                client.stocks.get_stock_credit_trades(symbol=symbol, count=count, until=until)
            )

    def get_stock_securities_lending(
        self, symbol: str, *, count: int | None = None, until: str | None = None
    ) -> dict[str, object]:
        """Return daily securities lending activity and balances for a Korean stock."""
        with self.client_factory() as client:
            return _dump_model(
                client.stocks.get_stock_securities_lending(symbol=symbol, count=count, until=until)
            )

    def get_rankings(
        self,
        *,
        ranking_type: RankingType,
        market_country: MarketCountry,
        duration: RankingDuration,
        exclude_investment_caution: bool | None = None,
        count: int | None = None,
    ) -> dict[str, object]:
        """Rank KR or US stocks by trading activity or price change."""
        with self.client_factory() as client:
            return _dump_model(
                client.rankings.get_rankings(
                    ranking_type=ranking_type,
                    market_country=market_country,
                    duration=duration,
                    exclude_investment_caution=exclude_investment_caution,
                    count=count,
                )
            )

    def get_investor_trading_rankings(self, *, count: int = 10) -> dict[str, object]:
        """Return Korean net buy and net sell rankings by investor group."""
        with self.client_factory() as client:
            return _dump_model(client.rankings.get_investor_trading_rankings(count=count))

    def get_market_indicator_prices(self, symbols: Sequence[str]) -> list[dict[str, object]]:
        """Return Korean index levels and government bond yields."""
        with self.client_factory() as client:
            return _dump_model_list(client.market_indicators.get_prices(symbols=symbols))

    def get_market_indicator_candles(
        self,
        symbol: str,
        *,
        interval: CandleInterval,
        count: int | None = None,
        before: str | None = None,
    ) -> dict[str, object]:
        """Return candles for a Korean index or government bond yield."""
        with self.client_factory() as client:
            return _dump_model(
                client.market_indicators.get_candles(
                    symbol=symbol, interval=interval, count=count, before=before
                )
            )

    def get_market_indicator_investor_trading(
        self,
        symbol: str,
        *,
        interval: InvestorTradingInterval,
        count: int | None = None,
        until: str | None = None,
    ) -> dict[str, object]:
        """Return investor trading amounts in KRW for KOSPI or KOSDAQ."""
        with self.client_factory() as client:
            return _dump_model(
                client.market_indicators.get_investor_trading(
                    symbol=symbol, interval=interval, count=count, until=until
                )
            )

    def list_sectors(
        self,
        *,
        query: str | None = None,
        depth: int | None = None,
        parent_sector_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, object]:
        """Filter the sector directory by name, depth and direct parent before paging."""
        _validate_pagination(limit, offset)
        if depth is not None and depth not in (0, 1, 2):
            raise ValueError("Expected depth 0, 1 or 2.")
        with self.client_factory() as client:
            directory = client.sectors.list_sectors()
        needle = (query or "").strip().casefold()
        matches = [
            sector
            for sector in directory.sectors
            if (depth is None or sector.depth == depth)
            and (parent_sector_id is None or sector.parent_sector_id == parent_sector_id)
            and (not needle or needle in sector.name.casefold())
        ]
        return _paginate(matches, limit=limit, offset=offset)

    def get_sector_rankings(
        self,
        *,
        ranking_type: SectorRankingType,
        market_country: MarketCountry,
        duration: SectorRankingDuration,
    ) -> dict[str, object]:
        """Rank KR or US sectors by gains or trading amount."""
        with self.client_factory() as client:
            return _dump_model(
                client.sectors.get_sector_rankings(
                    ranking_type=ranking_type, market_country=market_country, duration=duration
                )
            )

    def get_sector(self, sector_id: str, *, market_country: MarketCountry) -> dict[str, object]:
        """Return sector details and performance for one market."""
        with self.client_factory() as client:
            return _dump_model(
                client.sectors.get_sector(sector_id=sector_id, market_country=market_country)
            )

    def get_sector_stocks(
        self, sector_id: str, *, market_country: MarketCountry, limit: int = 50, offset: int = 0
    ) -> dict[str, object]:
        """List sector stocks including subsectors by descending market capitalization."""
        _validate_pagination(limit, offset)
        with self.client_factory() as client:
            result = client.sectors.get_sector_stocks(
                sector_id=sector_id, market_country=market_country
            )
        return _paginate(result.stocks, limit=limit, offset=offset)

    def get_sector_etfs(
        self, sector_id: str, *, market_country: MarketCountry
    ) -> dict[str, object]:
        """Return all related ETF symbols and names, excluding subsectors."""
        with self.client_factory() as client:
            return _dump_model(
                client.sectors.get_sector_etfs(sector_id=sector_id, market_country=market_country)
            )

    def get_transactions(
        self,
        *,
        transaction_types: Sequence[TransactionType] | None = None,
        from_date: str | None = None,
        to_date: str | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        account_seq: str | int | None = None,
    ) -> dict[str, object]:
        """Return account transactions filtered by KST settlement date (inclusive)."""
        account = self._account_for_tool(account_seq)
        with self.client_factory() as client:
            return _dump_model(
                client.transactions.get_transactions(
                    transaction_types=transaction_types,
                    from_date=from_date,
                    to_date=to_date,
                    cursor=cursor,
                    limit=limit,
                    account=account,
                )
            )

    def list_conditional_orders(
        self,
        *,
        status: OrderListStatus,
        symbol: str | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        account_seq: str | int | None = None,
    ) -> dict[str, object]:
        """List open or closed conditional orders, including those placed in the app."""
        account = self._account_for_tool(account_seq)
        with self.client_factory() as client:
            return _dump_model(
                client.conditional_orders.list_conditional_orders(
                    status=status, symbol=symbol, cursor=cursor, limit=limit, account=account
                )
            )

    def get_conditional_order(
        self, conditional_order_id: str, *, account_seq: str | int | None = None
    ) -> dict[str, object]:
        """Return the current status and conditions of one conditional order."""
        account = self._account_for_tool(account_seq)
        with self.client_factory() as client:
            return _dump_model(
                client.conditional_orders.get_conditional_order(
                    conditional_order_id=conditional_order_id, account=account
                )
            )

    def get_stock_comments(
        self,
        stock_code: str,
        *,
        sort: CommentSortType = "POPULAR",
        cursor: int | str | None = None,
        count: int | None = None,
    ) -> dict[str, object]:
        """Return TossInvest stock community comments for a stock code or symbol."""
        with self._extensions_client() as client:
            return _dump_model(
                client.community.get_stock_comments(
                    stock_code,
                    sort=sort,
                    cursor=cursor,
                    count=count,
                )
            )

    def get_comment_replies(
        self,
        comment_id: int | str,
        *,
        sort: ReplySortType = "POPULAR",
        cursor: int | str | None = None,
        last_like_count: int | None = None,
    ) -> dict[str, object]:
        """Return TossInvest community replies for a parent comment ID."""
        with self._extensions_client() as client:
            return _dump_model(
                client.community.get_comment_replies(
                    comment_id,
                    sort=sort,
                    cursor=cursor,
                    last_like_count=last_like_count,
                )
            )

    def get_orderbook(self, symbol: str) -> dict[str, object]:
        """Return the current orderbook for a symbol."""
        with self.client_factory() as client:
            return _dump_model(client.market_data.get_orderbook(symbol))

    def get_price(self, symbol: str) -> dict[str, object]:
        """Return the current price for one symbol."""
        with self.client_factory() as client:
            return _dump_model(client.market_data.get_price(symbol))

    def get_prices(self, symbols: Sequence[str]) -> list[dict[str, object]]:
        """Return current prices for one or more symbols."""
        with self.client_factory() as client:
            return _dump_model_list(client.market_data.get_prices(symbols))

    def get_trades(self, symbol: str, count: int | None = None) -> list[dict[str, object]]:
        """Return recent trades for a symbol."""
        with self.client_factory() as client:
            return _dump_model_list(client.market_data.get_trades(symbol, count=count))

    def get_price_limit(self, symbol: str) -> dict[str, object]:
        """Return upper and lower price limits for a symbol."""
        with self.client_factory() as client:
            return _dump_model(client.market_data.get_price_limit(symbol))

    def get_candles(
        self,
        symbol: str,
        *,
        interval: CandleInterval,
        count: int | None = None,
        before: str | None = None,
        adjusted: bool | None = None,
    ) -> dict[str, object]:
        """Return candle data for a symbol and interval."""
        with self.client_factory() as client:
            return _dump_model(
                client.market_data.get_candles(
                    symbol,
                    interval=interval,
                    count=count,
                    before=before,
                    adjusted=adjusted,
                )
            )

    def get_exchange_rate(
        self,
        *,
        base_currency: CurrencyCode,
        quote_currency: CurrencyCode,
        date_time: str | None = None,
    ) -> dict[str, object]:
        """Return an exchange rate between two supported currencies."""
        with self.client_factory() as client:
            return _dump_model(
                client.market_info.get_exchange_rate(
                    base_currency=base_currency,
                    quote_currency=quote_currency,
                    date_time=date_time,
                )
            )

    def get_kr_market_calendar(self, date: str | None = None) -> dict[str, object]:
        """Return Korean market calendar information."""
        with self.client_factory() as client:
            return _dump_model(client.market_info.get_kr_market_calendar(date=date))

    def get_us_market_calendar(self, date: str | None = None) -> dict[str, object]:
        """Return US market calendar information."""
        with self.client_factory() as client:
            return _dump_model(client.market_info.get_us_market_calendar(date=date))

    def get_holdings(
        self,
        symbol: str | None = None,
        account_seq: str | int | None = None,
    ) -> dict[str, object]:
        """Return holdings for the configured or overridden accountSeq."""
        account = self._account_for_tool(account_seq)
        with self.client_factory() as client:
            return _dump_model(client.assets.get_holdings(symbol=symbol, account=account))

    def list_orders(
        self,
        *,
        status: OrderListStatus = "OPEN",
        symbol: str | None = None,
        from_date: str | None = None,
        to_date: str | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        account_seq: str | int | None = None,
    ) -> dict[str, object]:
        """List orders for the configured or overridden accountSeq."""
        account = self._account_for_tool(account_seq)
        with self.client_factory() as client:
            return _dump_model(
                client.orders.list_orders(
                    status=status,
                    symbol=symbol,
                    from_date=from_date,
                    to_date=to_date,
                    cursor=cursor,
                    limit=limit,
                    account=account,
                )
            )

    def get_order(self, order_id: str, account_seq: str | int | None = None) -> dict[str, object]:
        """Return one order by server order identifier."""
        account = self._account_for_tool(account_seq)
        with self.client_factory() as client:
            return _dump_model(client.orders.get_order(order_id, account=account))

    def get_buying_power(
        self,
        *,
        currency: CurrencyCode,
        account_seq: str | int | None = None,
    ) -> dict[str, object]:
        """Return cash buying power for the requested currency."""
        account = self._account_for_tool(account_seq)
        with self.client_factory() as client:
            return _dump_model(client.orders.get_buying_power(currency=currency, account=account))

    def get_sellable_quantity(
        self,
        *,
        symbol: str,
        account_seq: str | int | None = None,
    ) -> dict[str, object]:
        """Return the sellable quantity for a symbol."""
        account = self._account_for_tool(account_seq)
        with self.client_factory() as client:
            return _dump_model(client.orders.get_sellable_quantity(symbol=symbol, account=account))

    def get_commissions(self, account_seq: str | int | None = None) -> list[dict[str, object]]:
        """Return commission rules for the configured or overridden accountSeq."""
        account = self._account_for_tool(account_seq)
        with self.client_factory() as client:
            return _dump_model_list(client.orders.get_commissions(account=account))

    def create_order(
        self,
        *,
        symbol: str,
        side: OrderSide,
        order_type: OrderType,
        quantity: str | None = None,
        order_amount: str | None = None,
        price: str | None = None,
        time_in_force: OrderTimeInForce | None = None,
        client_order_id: str | None = None,
        confirm_high_value_order: bool | None = None,
        account_seq: str | int | None = None,
    ) -> dict[str, object]:
        """Submit a live order request for the configured or overridden accountSeq."""
        _validate_order_identifier("symbol", symbol)
        _validate_order_numbers(quantity=quantity, price=price, order_amount=order_amount)
        request = _create_order_request(
            symbol=symbol,
            side=side,
            order_type=order_type,
            quantity=quantity,
            order_amount=order_amount,
            price=price,
            time_in_force=time_in_force,
            client_order_id=client_order_id,
            confirm_high_value_order=confirm_high_value_order,
        )
        account = self._account_for_tool(account_seq)
        with self.client_factory() as client:
            return _dump_model(client.orders.create_order(request, account=account))

    def modify_order(
        self,
        order_id: str,
        *,
        order_type: OrderType,
        quantity: str | None = None,
        price: str | None = None,
        confirm_high_value_order: bool | None = None,
        account_seq: str | int | None = None,
    ) -> dict[str, object]:
        """Modify an existing live order by server order identifier and accountSeq."""
        _validate_order_identifier("order_id", order_id)
        _validate_order_numbers(quantity=quantity, price=price)
        request = _modify_order_request(
            order_type=order_type,
            quantity=quantity,
            price=price,
            confirm_high_value_order=confirm_high_value_order,
        )
        account = self._account_for_tool(account_seq)
        with self.client_factory() as client:
            if quantity is None:
                _verify_us_order(client, order_id, account)
            return _dump_model(client.orders.modify_order(order_id, request, account=account))

    def cancel_order(
        self,
        order_id: str,
        account_seq: str | int | None = None,
    ) -> dict[str, object]:
        """Cancel an existing live order by server order identifier and accountSeq."""
        _validate_order_identifier("order_id", order_id)
        account = self._account_for_tool(account_seq)
        with self.client_factory() as client:
            return _dump_model(client.orders.cancel_order(order_id, account=account))

    def _account_for_tool(self, account_seq: str | int | None) -> str | int | None:
        if self.account_resolver is None:
            return account_seq
        return self.account_resolver(account_seq)

    def _cached_accounts(self) -> list[Account] | None:
        if self.account_list_cache_getter is None:
            return None
        return self.account_list_cache_getter()

    def _observe_accounts(self, accounts: list[Account]) -> None:
        if self.account_list_observer is not None:
            self.account_list_observer(accounts)

    def _extensions_client(self) -> AbstractContextManager[TossInvestExtensionsClient]:
        if self.extensions_client_factory is None:
            return TossInvestExtensionsClient()
        return self.extensions_client_factory()


def _validate_pagination(limit: int, offset: int) -> None:
    if not 1 <= limit <= 100 or offset < 0:
        raise ValueError("Expected limit between 1 and 100 and a nonnegative offset.")


def _paginate(items: Sequence[BaseModel], *, limit: int, offset: int) -> dict[str, object]:
    """Slice a fresh SDK response without changing its order."""
    total = len(items)
    end = offset + limit
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "hasNext": end < total,
        "nextOffset": end if end < total else None,
        "items": _dump_model_list(items[offset:end]),
    }


def _dump_model(value: object) -> dict[str, object]:
    dumped = _dump_value(value)
    if not isinstance(dumped, dict):
        msg = "Expected a model-like SDK result."
        raise TypeError(msg)
    return cast(dict[str, object], dumped)


def _dump_model_list(value: object) -> list[dict[str, object]]:
    dumped = _dump_value(value)
    if not isinstance(dumped, list):
        msg = "Expected a list-like SDK result."
        raise TypeError(msg)
    return cast(list[dict[str, object]], dumped)


def _dump_value(value: object) -> object:
    if isinstance(value, BaseModel):
        return cast(object, value.model_dump(by_alias=True, exclude_none=True))
    if isinstance(value, list | tuple):
        return [_dump_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _dump_value(item) for key, item in value.items()}
    return value


def _validate_order_identifier(name: str, value: str) -> None:
    if not value or any(char.isspace() for char in value):
        raise ValueError(f"{name} must be nonempty and contain no whitespace.")


def _validate_order_numbers(
    *, quantity: str | None, price: str | None, order_amount: str | None = None
) -> None:
    """Check decimal text without rounding, rewriting or inferring order terms."""
    for name, value in (("quantity", quantity), ("price", price), ("order_amount", order_amount)):
        if value is None:
            continue
        if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value) or Decimal(value) <= 0:
            raise ValueError(f"{name} must be a positive decimal string.")


def _verify_us_order(client: TossInvestClient, order_id: str, account: str | int | None) -> None:
    """Allow a quantity-free modification only for a verified US order."""
    order = client.orders.get_order(order_id, account=account)
    if order.order_id != order_id:
        raise ValueError("Cannot verify the original order for modification.")
    stock = client.stocks.get_stock(order.symbol)
    if stock.symbol != order.symbol or stock.market not in {"NYSE", "NASDAQ", "AMEX", "US_ETC"}:
        raise ValueError("Modifying an order without quantity requires a verified US stock.")


def _create_order_request(
    *,
    symbol: str,
    side: OrderSide,
    order_type: OrderType,
    quantity: str | None = None,
    order_amount: str | None = None,
    price: str | None = None,
    time_in_force: OrderTimeInForce | None = None,
    client_order_id: str | None = None,
    confirm_high_value_order: bool | None = None,
) -> OrderCreateRequest:
    return OrderCreateRequest.model_validate(
        {
            "clientOrderId": client_order_id,
            "symbol": symbol,
            "side": side,
            "orderType": order_type,
            "timeInForce": time_in_force,
            "quantity": quantity,
            "orderAmount": order_amount,
            "price": price,
            "confirmHighValueOrder": confirm_high_value_order,
        }
    )


def _modify_order_request(
    *,
    order_type: OrderType,
    quantity: str | None = None,
    price: str | None = None,
    confirm_high_value_order: bool | None = None,
) -> OrderModifyRequest:
    return OrderModifyRequest.model_validate(
        {
            "orderType": order_type,
            "quantity": quantity,
            "price": price,
            "confirmHighValueOrder": confirm_high_value_order,
        }
    )
