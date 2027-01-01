"""Render offline contract results without logging payloads or credentials."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

    from .contracts import Json


def summary(report: Json) -> str:
    """Give the CLI a concise result and identify each failing check."""
    lines = []
    for mode, result in report["modes"].items():
        stats = result["summary"]
        lines.append(
            f"{mode}: {stats['passed']}/{stats['tools']} tools passed, "
            f"{stats['probes']} probes, {stats['errors']} errors"
        )
        warnings = ", ".join(f"{k}={n}" for k, n in stats["warnings"].items())
        lines.append(f"  Warnings by tool count: {warnings or 'none'}")
        for name, details in {"server": result["server"], **result["tools"]}.items():
            lines.extend(f"  {name}: {error}" for error in details["errors"])
    return "\n".join(lines) + "\n"


def _size(value: Json) -> str:
    return f"{value.get('bytes', '—')} / {value.get('tokens', '—')}"


def _tool_table(tools: Json) -> list[str]:
    rows = [
        "| Tool | Errors | Probes | Described inputs | Definition | Response | Warnings |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for name, tool in tools.items():
        sizes = tool["sizes"]
        rows.append(
            f"| `{name}` | {len(tool['errors'])} | {tool['probes']} | "
            f"{tool['described']}/{tool['parameters']} | {_size(sizes.get('definition', {}))} | "
            f"{_size(sizes.get('response', {}))} | {', '.join(tool['warnings'])} |"
        )
    return rows


def markdown(report: Json) -> str:
    """Show per-mode outcomes, category totals, tool sizes and actionable findings."""
    rows = [
        "# Offline MCP contract evaluation",
        "",
        f"Reference commit `{report['baseline']}`",
        "",
        f"Total errors **{report['errors']}**. Warnings are advisory. "
        "Each registered tool has one positive example. Probes are additional calls.",
        "",
        "Sizes are UTF-8 bytes / reference tokens. "
        f"Reference tokenization is {report['tokenizer'] or 'disabled'}. "
        "Measurements exclude provider formatting and billing.",
    ]
    for mode, result in report["modes"].items():
        stats = result["summary"]
        rows.extend(
            [
                "",
                f"## {mode}",
                "",
                f"**{stats['passed']}/{stats['tools']} tools passed** · {stats['probes']} probes · "
                f"{stats['errors']} errors · "
                f"{stats['described']}/{stats['parameters']} inputs described",
                "",
                f"Instructions {_size(result['sizes']['instructions'])} · "
                f"Tool list {_size(result['sizes']['tools'])}",
                "",
                "| Category | Passed | Probes | Errors | Described inputs |",
                "|---|---:|---:|---:|---:|",
            ]
        )
        for group, item in result["categories"].items():
            rows.append(
                f"| {group} | {item['passed']}/{item['tools']} | {item['probes']} | "
                f"{item['errors']} | {item['described']}/{item['parameters']} |"
            )
        rows.extend(
            ["", "### Tool details", "", *_tool_table(result["tools"]), "", "### Findings", ""]
        )
        for name, details in {"server": result["server"], **result["tools"]}.items():
            rows.extend(f"- **Error** `{name}` — {error}" for error in details["errors"])
            for code, message in details["warnings"].items():
                if code not in {
                    "extra_arguments",
                    "parameter_descriptions",
                    "open_items",
                    "open_output",
                }:
                    rows.append(f"- `{name}` — {message}")
        for code, n in stats["warnings"].items():
            rows.append(f"- `{code}` affects {n} {'tool' if n == 1 else 'tools'}")
        rows.extend(["", "### Repeated guidance", ""])
        rows.extend(
            f"- {entry['occurrences']} occurrences · {_size(entry['size'])} per occurrence "
            f"· {entry['text']}"
            for entry in result["repetitions"]
        )
    return "\n".join(rows) + "\n"


def save_report(report: Json, output: Path) -> None:
    """Create a new directory so reports cannot overwrite a reference or earlier run."""
    output.mkdir(parents=True, exist_ok=False)
    (output / "contracts.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (output / "contracts.md").write_text(markdown(report), encoding="utf-8")
