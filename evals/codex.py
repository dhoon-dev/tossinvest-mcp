"""Run one ephemeral Codex CLI session with a required mock-only MCP server."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

from .api import observation
from .models import ProviderError
from .session import worker_parameters

if TYPE_CHECKING:
    from .contracts import Json
    from .models import Profile, Trial

SERVER = "tossinvest_eval"


def command(
    profile: Profile,
    trace: Path,
    *,
    mock_orders: bool,
    resolve_account: bool,
    order_state: str = "initial",
) -> list[str]:
    """Construct CLI overrides as TOML values without invoking a shell or changing saved config."""
    executable = shutil.which("codex")
    if not executable:
        raise ProviderError("codex_not_found")
    worker = worker_parameters(
        trace, mock_orders=mock_orders, resolve_account=resolve_account, order_state=order_state
    )
    approval = (
        'default_tools_approval_mode = "approve", '
        if mock_orders and profile.approve_mock_orders
        else ""
    )
    config = (
        f"mcp_servers={{ {SERVER} = {{ command = {json.dumps(worker.command)}, "
        f"args = {json.dumps(worker.args)}, cwd = {json.dumps(str(worker.cwd))}, "
        f"env = {{ PYTHONPATH = {json.dumps((worker.env or {})['PYTHONPATH'])} }}, "
        f"{approval}required = true }} }}"
    )
    argv = [
        executable,
        "exec",
        "--ephemeral",
        "--json",
        "--ignore-user-config",
        "--skip-git-repo-check",
        "--sandbox",
        "read-only",
        "--web-search",
        "disabled",
        "--no-read-memories",
        "--no-subagents",
        "-c",
        config,
    ]
    for feature in ("apps", "plugins", "shell_tool", "mcp_connection_sharing"):
        argv.extend(["--disable", feature])
    if profile.model:
        argv.extend(["--model", profile.model])
    if profile.effort:
        argv.extend(["--effort", profile.effort])
    return [*argv, "-"]


def _mcp_item(trial: Trial, item: Json, max_calls: int) -> None:
    if item["server"] != SERVER:
        raise ProviderError("unexpected_mcp_server")
    call = next((c for c in trial.calls if c["id"] == item["id"]), None)
    if call is None:
        call = {"id": item["id"], "name": item["tool"], "arguments": item["arguments"]}
        trial.calls.append(call)
        if len(trial.calls) > max_calls:
            raise ProviderError("tool_call_limit")
    call["status"] = item["status"]
    if item.get("error"):
        call["error"] = (
            "approval_unavailable"
            if "approval is unavailable" in item["error"].get("message", "")
            else "host_tool_failed"
        )
    if item.get("result") is not None:
        result = item["result"]
        call["result"] = {
            "content": result.get("content"),
            "structuredContent": result.get("structured_content"),
            "isError": result.get("is_error", item["status"] == "failed"),
        }


def record_event(trial: Trial, event: Json, max_calls: int) -> None:
    """Keep only final text, tool events and usage from the CLI event stream."""
    kind = event["type"]
    if kind in {"item.started", "item.completed"}:
        item = event["item"]
        if item["type"] == "mcp_tool_call":
            _mcp_item(trial, item, max_calls)
        elif item["type"] == "tool_call" and kind == "item.completed":
            trial.calls.append({"id": item["id"], "name": item["tool"], "status": "unresolved"})
            if len(trial.calls) > max_calls:
                raise ProviderError("tool_call_limit")
        elif item["type"] == "agent_message" and kind == "item.completed":
            trial.answer = item["text"].strip()
        elif item["type"] in {"command_execution", "web_search", "file_change", "collab_tool_call"}:
            raise ProviderError("unexpected_host_tool")
    elif kind == "turn.completed":
        usage = event.get("usage") or {}
        details = observation({"usage": usage})
        details["reasoning_tokens"] = usage.get("reasoning_output_tokens")
        trial.responses.append(details)
    elif kind in {"turn.failed", "error"}:
        raise ProviderError("codex_turn_failed")


async def run_codex(
    profile: Profile,
    prompt: str,
    trial: Trial,
    max_calls: int,
    *,
    mock_orders: bool,
    resolve_account: bool,
    order_state: str = "initial",
) -> None:
    """Run the CLI from an empty directory and drain its sanitized worker trace on exit."""
    with TemporaryDirectory() as directory:
        trace = Path(directory) / "sdk.jsonl"
        argv = command(
            profile,
            trace,
            mock_orders=mock_orders,
            resolve_account=resolve_account,
            order_state=order_state,
        )
        env = {
            key: os.environ[key]
            for key in ("PATH", "HOME", "USER", "LANG", "CODEX_HOME", "TMPDIR", "SYSTEMROOT")
            if key in os.environ
        }
        process = await asyncio.create_subprocess_exec(
            *argv,
            cwd=directory,
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            limit=8 * 1024 * 1024,
        )
        try:
            if process.stdin is None or process.stdout is None:
                raise ProviderError("codex_pipes")
            process.stdin.write(prompt.encode())
            await process.stdin.drain()
            process.stdin.close()
            async for line in process.stdout:
                if line.strip():
                    record_event(trial, json.loads(line), max_calls)
            if await process.wait() or not trial.responses or not trial.answer:
                raise ProviderError("codex_incomplete")
            if not trace.exists():
                raise ProviderError("mock_worker_missing")
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
            if trace.exists():
                trial.sdk_requests = [
                    json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines()
                ]
