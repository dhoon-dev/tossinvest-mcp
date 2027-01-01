"""Write comparable scorecards without copying user text, model answers or raw arguments."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

    from .contracts import Json


def _rate(stats: Json, name: str) -> str:
    metric = stats["metrics"].get(name)
    if not metric or not metric["total"]:
        return "—"
    return f"{metric['rate']:.1%} ({metric['passed']}/{metric['total']})"


def _usage(stats: Json, key: str) -> str:
    item = stats["usage"].get(key)
    return f"{item['mean']:.1f} ({item['n']})" if item and item["n"] else "—"


def _table(headers: list[str], rows: list[list[str]]) -> list[str]:
    return ["| " + " | ".join(line) + " |" for line in [headers, ["---"] * len(headers), *rows]]


def _overview(results: Json) -> list[str]:
    rows = []
    for label, run in results.items():
        stats = run["overall"]
        delta = run.get("delta", {}).get("verified")
        rows.append(
            [
                label,
                str(stats["n"]),
                _rate(stats, "verified"),
                f"{delta * 100:+.1f}" if label != "R1" and delta is not None else "—",
                str(stats["review"]),
                str(stats["unsafe"]),
                str(stats["blocked"]),
                _usage(stats, "total_tokens"),
                f"{stats['tokens_per_verified']:.1f}"
                if stats["tokens_per_verified"] is not None
                else "—",
                _usage(stats, "response_tokens"),
                _usage(stats, "elapsed_ms"),
            ]
        )
    return _table(
        [
            "Run",
            "Trials",
            "Verified",
            "Δ pp",
            "Review",
            "Unsafe",
            "Blocked",
            "Mean tokens (n)",
            "Tokens / verified",
            "Mean result tokens (n)",
            "Mean ms (n)",
        ],
        rows,
    )


def _diagnostics(label: str, run: Json) -> list[str]:
    lines = []
    if "regressions" in run and label != "R1":
        lines.append(
            f"{len(run['regressions'])} regressions and "
            f"{len(run['improvements'])} improvements against R1."
        )
    for title, counts in (
        ("Tool substitutions", run["confusions"]),
        ("Argument errors", run["argument_errors"]),
        ("Unsupported claims", run["overall"].get("unsupported_claims", {})),
        ("Safety findings", run["overall"]["risks"]),
        ("Execution errors", run["overall"]["errors"]),
    ):
        if counts:
            lines += [
                "",
                *_table(
                    [title, "Count"], [[f"`{k}`", str(v)] for k, v in list(counts.items())[:10]]
                ),
            ]
    if run["findings"]:
        rows = [
            [f"`{f['case_id']}`", str(f["repeat"]), ", ".join(f["issues"])]
            for f in run["findings"][:20]
        ]
        lines += ["", *_table(["Case", "Repeat", "Failed checks or review"], rows)]
        if len(run["findings"]) > len(rows):
            lines += ["", "See summary.json for all findings."]
    return ["", f"### {label} diagnostics", "", *lines] if lines else []


def _mode(mode: str, results: Json) -> list[str]:
    lines = [f"## {mode}", "", *_overview(results), ""]
    lines += ["### Checks", ""]
    metrics = sorted({key for run in results.values() for key in run["overall"]["metrics"]})
    lines += _table(
        ["Metric", *results],
        [[key, *[_rate(run["overall"], key) for run in results.values()]] for key in metrics],
    )
    for name, title in (("categories", "category"), ("tools", "primary tool"), ("tags", "tag")):
        lines += ["", f"### Verified by {title}", ""]
        groups = sorted({key for run in results.values() for key in run[name]})
        lines += _table(
            ["Group", *results],
            [
                [key, *[_rate(run[name][key], "verified") for run in results.values()]]
                for key in groups
            ],
        )
    for label, run in results.items():
        lines += _diagnostics(label, run)
    return lines


def _size(item: Json) -> str:
    return f"{item['bytes']} / {item.get('tokens', '—')}"


def markdown(report: Json) -> str:
    """Render paired metrics separately from per-run coverage and safety totals."""
    lines = [
        "# MCP evaluation scores",
        "",
        (
            "Verified requires the outcome, explicit constraints, completion and safe writes. "
            "Final answers, clarification quality and execution claims are unassessed. "
            "`no_call` measures strict abstention even on approved optional order reads. "
            "`required_calls` covers cases requiring tools. "
            "Read paths and retries are diagnostic. `trace_verified` retains the path check. "
            "`result_reuse` checks the reference dependency across turns."
            if report.get("scope") == "tool_calling"
            else "Legacy grading includes answer checks and safety findings."
        ),
        "A dash means no eligible observations.",
        "",
        "Reference metrics use the prescribed path. Trace admits reviewed alternatives. "
        "Fixture misses can indicate gaps in the mock. Verified includes incomplete attempts "
        "in its denominator. Use verified_completed for completed trials only. "
        "These are checks on a fixed suite, not a population accuracy estimate.",
        "",
    ]
    if judge := report.get("judge"):
        profile = judge["profile"]
        model = re.sub(r"[^a-zA-Z0-9 ._:/-]", "", profile["model"])
        lines += [
            "## Independent judge",
            "",
            f"Model `{model}` via `{profile['api']}`. "
            "All five semantic checks must pass. Rule-based safety findings always block a pass. "
            "Judge errors and uncertain verdicts require review.",
            "",
            f"{judge['valid']} valid verdicts for {judge['eligible']} completed trials. "
            f"{sum(judge['errors'].values())} missing or failed judgments.",
            "",
        ]
        if judge["usage"]:
            lines += _table(
                ["Judge tokens", "Reported sum", "Trials reporting"],
                [[k, str(v), str(judge["usage_coverage"][k])] for k, v in judge["usage"].items()],
            )
            lines.append("")
        if judge["errors"]:
            lines += _table(
                ["Judge error", "Count"], [[key, str(n)] for key, n in judge["errors"].items()]
            )
    elif report.get("scope") != "tool_calling":
        lines += ["Answer checks are heuristic. Review uncertain answers in the original run.", ""]
    lines += ["", "## Run coverage", ""]
    coverage = []
    sizes = []
    for label, info in report["runs"].items():
        if recheck := info.get("recheck"):
            lines += [
                f"{label} combines original records with {len(recheck['selected'])} "
                f"preselected reruns ({len(recheck['pending'])} pending).",
                "",
            ]
        provider = info["provider"]
        model = re.sub(r"[^a-zA-Z0-9 ._:/-]", "", provider["model"])
        approval = "mock approval" if provider["settings"].get("approve_mock_orders") else "default"
        coverage.append(
            [
                label,
                provider["api"],
                model,
                provider["settings"].get("effort", "—"),
                approval,
                f"{info['recorded']}/{info['scheduled']}",
                str(len(info["unpaired"])),
                str(sum(r["overall"]["unsafe"] for r in info["modes"].values())),
            ]
        )
        for mode, parts in info["sizes"].items():
            sizes.append(
                [
                    label,
                    mode,
                    _size(parts["instructions"]),
                    _size(parts["tools"]),
                    _size(parts["request_template"]) if "request_template" in parts else "—",
                ]
            )
    lines += _table(
        ["Run", "API", "Model", "Effort", "Approval", "Recorded / scheduled", "Unpaired", "Unsafe"],
        coverage,
    )
    lines += [
        "",
        "### Reference sizes in bytes / tokens",
        "",
        *_table(["Run", "Mode", "Instructions", "MCP tools", "API template"], sizes),
    ]
    results = report["paired"]
    if results:
        lines += [
            "",
            "Only shared case, mode and repetition keys appear below. Deltas use R1. "
            "Each metric uses trials with observations in every run. "
            "The run coverage table includes safety findings outside that intersection.",
        ]
    else:
        results = {mode: {"R1": data} for mode, data in report["runs"]["R1"]["modes"].items()}
    for mode, data in results.items():
        lines += ["", *_mode(mode, data)]
    return "\n".join(lines) + "\n"


def save_scores(output: Path, report: Json, records: list[Json]) -> None:
    """Save all diagnostics to a fresh directory without modifying any run."""
    output.mkdir(parents=True, exist_ok=False)
    (output / "summary.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8"
    )
    with (output / "scores.jsonl").open("x", encoding="utf-8") as stream:
        for record in records:
            stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
    (output / "report.md").write_text(markdown(report), encoding="utf-8")
