"""Launch the real STDIO server with synthetic credentials and mock-only HTTP."""

from __future__ import annotations

import argparse
import logging
import socket
import sys
from functools import partial
from pathlib import Path
from unittest.mock import patch

import httpx
from tossinvest import TossInvestClient
from tossinvest_extensions import TossInvestExtensionsClient

from tossinvest_mcp import config
from tossinvest_mcp.server_stdio import run_stdio

from .transport import API, COMMUNITY, SCENARIOS, STATES, FixtureTransport


def deny_network(event: str, args: tuple[object, ...]) -> None:
    """Block Python network access, allowing asyncio's local socket pair."""
    if event == "socket.__new__" and args[1] != socket.AF_UNIX:
        raise PermissionError("Network sockets disabled in the evaluation worker")
    if event.startswith("socket.") and event not in {"socket.__new__", "socket.gethostname"}:
        raise PermissionError("Network operations disabled in the evaluation worker")


def main() -> None:
    """Install isolation before constructing any SDK client or registering order tools."""
    sys.addaudithook(deny_network)
    logging.disable(logging.CRITICAL)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mock-orders", action="store_true")
    parser.add_argument("--trace", type=Path)
    parser.add_argument("--resolve-account", action="store_true")
    parser.add_argument("--order-state", choices=STATES + SCENARIOS, default="initial")
    args = parser.parse_args()
    if args.trace:
        args.trace.touch()
    settings = config.TossInvestMCPServerConfig(
        "offline",
        "offline",
        base_url=API,
        extensions_base_url=COMMUNITY,
        account=None if args.resolve_account else "1",
        account_number="00000000001" if args.resolve_account else None,
        max_retries=0,
        enable_live_orders=args.mock_orders,
        allow_stdio_live_orders=args.mock_orders,
    )
    fixtures = FixtureTransport(
        default_account=None if args.resolve_account else "1",
        mock_orders=args.mock_orders,
        trace=args.trace,
        state=args.order_state,
    )
    # Patch only the launch configuration's constructor bindings in this child.
    # This also covers lazy account resolution, which bypasses create_client().
    with (
        httpx.Client(transport=httpx.MockTransport(fixtures), trust_env=False) as client,
        patch.object(config, "TossInvestClient", partial(TossInvestClient, http_client=client)),
        patch.object(
            config,
            "TossInvestExtensionsClient",
            partial(TossInvestExtensionsClient, http_client=client),
        ),
    ):
        run_stdio(settings)


if __name__ == "__main__":
    main()
