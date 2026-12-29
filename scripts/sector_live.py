"""Measure read-only sector responses through FastMCP with one SDK client."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import logging
import sys
from contextlib import nullcontext
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import CallToolResult
from tossinvest import TossInvestError

from tossinvest_mcp.config import TossInvestMCPServerConfig
from tossinvest_mcp.server import create_server


async def measure(server: FastMCP, name: str, **args: object) -> dict[str, Any]:
    response: object = await server.call_tool(name, args)
    if not isinstance(response, tuple):
        raise ValueError("Expected a structured MCP response.")
    content, data = response
    if not isinstance(content, list) or not isinstance(data, dict):
        raise ValueError("Invalid MCP result.")
    result = CallToolResult(content=content, structuredContent=data)
    size = len(result.model_dump_json(by_alias=True, exclude_none=True).encode())
    print(f"{name}: {size:,} bytes (MCP result)")
    return data


async def compare_stocks(server: FastMCP, sector_id: str, country: str) -> None:
    snapshots = []
    for i in range(2):
        await asyncio.sleep(3)
        page = await measure(
            server, "get_sector_stocks", sector_id=sector_id, market_country=country, limit=100
        )
        symbols = [s["symbol"] for s in page["items"]]
        if len(symbols) != min(100, page["total"]):
            raise ValueError("Incorrect page length.")
        snapshots.append(symbols)
        print(f"{country} #{i + 1}: {len(symbols)} of {page['total']} stocks")
    first, second = snapshots
    if not first or not second:
        print("Insufficient data to compare rankings.")
        return
    print("Same first page:", first == second)
    if len(first) > 50 and len(second) > 50:
        print(
            "Duplicates across positions 1-50 and 51-100:", len(set(first[:50]) & set(second[50:]))
        )


async def check(
    config: TossInvestMCPServerConfig, *, sector_id: str | None = None, etfs_only: bool = False
) -> None:
    with config.create_client() as sdk:
        server = create_server(config, client_factory=lambda: nullcontext(sdk))
        if sector_id is None:
            directory = await measure(server, "list_sectors")
            rows = directory["items"]
            print(f"{len(rows)} of {directory['total']} sectors")
            if not rows:
                raise ValueError("Empty sector directory.")
            sector = rows[0]
            sector_id = str(sector["sectorId"])
            print(f"Sector: {sector['name']} ({sector_id})")
        else:
            print(f"Sector ID: {sector_id}")
        for country in ("KR", "US"):
            await asyncio.sleep(3)
            result = await measure(
                server, "get_sector_etfs", sector_id=sector_id, market_country=country
            )
            print(f"{country}: {len(result['etfs'])} ETFs (direct members only)")
            if not etfs_only:
                await compare_stocks(server, sector_id, country)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sector-id", help="Use this sector ID instead of the first sector.")
    parser.add_argument("--etfs-only", action="store_true", help="Skip stock comparisons.")
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    if not sys.stdin.isatty():
        sys.exit("Run in an interactive terminal.")
    key = getpass.getpass("Toss client ID: ")
    secret = getpass.getpass("Toss client secret: ")
    if not key or not secret:
        sys.exit("Both fields are required.")
    config = TossInvestMCPServerConfig(key, secret, max_retries=0)
    try:
        asyncio.run(check(config, sector_id=args.sector_id, etfs_only=args.etfs_only))
    except (ToolError, TossInvestError, ValueError) as exc:
        while exc.__cause__:
            exc = exc.__cause__
        sys.exit(
            f"Check failed: {type(exc).__name__}, HTTP status {getattr(exc, 'status_code', None)}"
        )


if __name__ == "__main__":
    main()
