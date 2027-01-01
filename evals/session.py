"""Start a fresh mock-only MCP server for each evaluation context."""

from __future__ import annotations

import json
import sys
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from mcp.types import InitializeResult

ROOT = Path(__file__).resolve().parents[1]


SERVER_SOURCE: ContextVar[Path] = ContextVar("server_source", default=ROOT / "src")


def worker_parameters(
    trace: Path, *, mock_orders: bool, resolve_account: bool, order_state: str = "initial"
) -> StdioServerParameters:
    """Use exactly the same offline worker for Codex and direct API trials."""
    args = ["-m", "evals.worker", "--trace", str(trace)]
    if mock_orders:
        args.append("--mock-orders")
    if resolve_account:
        args.append("--resolve-account")
    if order_state != "initial":
        args.extend(["--order-state", order_state])
    return StdioServerParameters(
        command=sys.executable, args=args, cwd=ROOT, env={"PYTHONPATH": str(SERVER_SOURCE.get())}
    )


@dataclass(frozen=True)
class Session:
    """A connected MCP client with its initialization result and SDK request trace."""

    client: ClientSession
    initialization: InitializeResult
    trace_path: Path

    def requests(self) -> list[dict[str, object]]:
        """Read synthetic HTTP exchanges in order, excluding OAuth."""
        return [
            json.loads(line) for line in self.trace_path.read_text(encoding="utf-8").splitlines()
        ]


@asynccontextmanager
async def open_session(
    *, mock_orders: bool = False, resolve_account: bool = False, order_state: str = "initial"
) -> AsyncGenerator[Session]:
    """Spawn a new worker without inheriting provider or brokerage credentials."""
    with TemporaryDirectory() as directory:
        trace = Path(directory) / "requests.jsonl"
        trace.touch()
        params = worker_parameters(
            trace, mock_orders=mock_orders, resolve_account=resolve_account, order_state=order_state
        )
        async with (
            stdio_client(params) as (reader, writer),
            ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=20)) as client,
        ):
            yield Session(client, await client.initialize(), trace)
