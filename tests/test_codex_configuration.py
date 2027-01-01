from __future__ import annotations

import re
import tomllib
from pathlib import Path

from tossinvest_mcp.config import TossInvestMCPServerConfig
from tossinvest_mcp.server import create_server


def _order_prompts() -> set[str]:
    guide = Path(__file__).resolve().parents[1] / "docs" / "codex.md"
    blocks = re.findall(r"```toml\n(.*?)```", guide.read_text(encoding="utf-8"), re.DOTALL)
    configs = [tomllib.loads(block) for block in blocks]
    servers = [config["mcp_servers"]["tossinvest"] for config in configs]
    assert any("url" in server for server in servers)
    assert any(
        "stdio" in server.get("args", []) and "--enable-live-orders" not in server["args"]
        for server in servers
    )
    for server in servers:
        assert server["default_tools_approval_mode"] == "prompt"
        assert all(tool["approval_mode"] == "prompt" for tool in server.get("tools", {}).values())

    (live,) = [
        config
        for config in configs
        if "--enable-live-orders" in config["mcp_servers"]["tossinvest"].get("args", [])
    ]
    assert live["approval_policy"] == "on-request"
    assert live["approvals_reviewer"] == "user"
    stdio = live["mcp_servers"]["tossinvest"]
    assert "--allow-stdio-live-orders" in stdio["args"]

    return set(stdio["tools"])


async def test_codex_examples_require_approval_for_registered_order_tools() -> None:
    read_only = create_server(TossInvestMCPServerConfig("offline", "offline"))
    enabled = create_server(
        TossInvestMCPServerConfig(
            "offline", "offline", enable_live_orders=True, allow_stdio_live_orders=True
        )
    )
    writes = {tool.name for tool in await enabled.list_tools()} - {
        tool.name for tool in await read_only.list_tools()
    }
    assert writes == {"create_order", "modify_order", "cancel_order"}
    assert _order_prompts() == writes
