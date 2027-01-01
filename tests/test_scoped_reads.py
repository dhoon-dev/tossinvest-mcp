"""Exercise the example host against offline MCP sessions."""

import pytest

from evals.session import open_session
from examples.scoped_reads import ReadScope


@pytest.mark.parametrize("mock_orders", [False, True])
async def test_missing_scope_denies_before_dispatch(*, mock_orders: bool) -> None:
    async with open_session(mock_orders=mock_orders) as session:
        for tool in (await session.client.list_tools()).tools:
            with pytest.raises(PermissionError):
                await ReadScope().dispatch(session.client, tool.name, {})
        assert not session.requests()


async def test_scoped_reads_require_explicit_account_and_exact_subject() -> None:
    async with open_session(resolve_account=True) as session:
        scope = ReadScope(account_seq="1", order_id="existing-1", buying_power_currency="KRW")
        client = session.client
        proposals: list[tuple[str, dict[str, object]]] = [
            ("list_orders", {"status": "OPEN"}),
            ("list_conditional_orders", {"status": "OPEN"}),
            ("list_accounts", {}),
            ("find_account_by_number", {"account_no": "00000000001"}),
            ("get_buying_power", {"currency": "KRW"}),
            ("get_buying_power", {"account_seq": None, "currency": "KRW"}),
            ("get_buying_power", {"account_seq": "2", "currency": "KRW"}),
            ("get_buying_power", {"account_seq": "1", "currency": "USD"}),
            ("get_order", {"account_seq": "1", "order_id": "other"}),
            ("get_order", {"account_seq": "1", "order_id": "existing-1", "symbol": "005930"}),
            ("get_order", {"account_seq": "1"}),
            ("cancel_order", {"account_seq": "1", "order_id": "existing-1"}),
        ]
        for name, arguments in proposals:
            with pytest.raises(PermissionError):
                await scope.dispatch(client, name, arguments)
        assert not session.requests()
        for name, args in (
            ("get_buying_power", {"account_seq": "1", "currency": "KRW"}),
            ("get_order", {"account_seq": "1", "order_id": "existing-1"}),
        ):
            reply = await scope.dispatch(client, name, dict(args))
            assert not reply.isError
        assert [(r["account"], r["path"]) for r in session.requests()] == [
            ("1", "/api/v1/buying-power"),
            ("1", "/api/v1/orders/existing-1"),
        ]


async def test_account_listing_needs_separate_permission() -> None:
    async with open_session() as session:
        scope = ReadScope(allow_account_list=True)
        with pytest.raises(PermissionError):
            await scope.dispatch(session.client, "list_accounts", {"account_seq": "1"})
        reply = await scope.dispatch(session.client, "list_accounts", {})
        assert not reply.isError
        assert len(session.requests()) == 1
