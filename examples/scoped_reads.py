"""Restrict sensitive reads in a host that controls every dispatch for a request.

Build a fresh scope from trusted user selections outside the model. If an
identifier is missing, leave it unset and ask the user. Keep the MCP client
private and route all proposals for this request through the same check.
Only these three read operations are supported. Never infer permission from
model arguments, prior tool results, or an earlier conversation.
"""

from dataclasses import dataclass

from mcp import ClientSession
from mcp.types import CallToolResult


@dataclass(frozen=True, slots=True)
class ReadScope:
    """Permissions for a single user request and one authenticated MCP session."""

    account_seq: str | None = None
    order_id: str | None = None
    buying_power_currency: str | None = None
    allow_account_list: bool = False

    def _allowed_arguments(self, name: str) -> dict[str, str]:
        if name == "list_accounts" and self.allow_account_list is True:
            return {}
        account = self.account_seq
        if isinstance(account, str) and account.strip():
            if name == "get_order" and self.order_id and self.order_id.strip():
                return {"account_seq": account, "order_id": self.order_id}
            if name == "get_buying_power" and self.buying_power_currency in ("KRW", "USD"):
                return {"account_seq": account, "currency": self.buying_power_currency}
        raise PermissionError("Read outside the approved scope")

    async def dispatch(
        self, client: ClientSession, name: str, arguments: dict[str, object]
    ) -> CallToolResult:
        """Check the proposed call and forward only host-owned argument values."""
        approved = self._allowed_arguments(name)
        if arguments != approved:
            raise PermissionError("Arguments outside the approved scope")
        return await client.call_tool(name, approved)
