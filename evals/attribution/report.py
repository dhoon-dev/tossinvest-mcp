"""Build a redacted investigation queue from validated raw runs."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING

from evals.analysis import analyze
from evals.api import model_input
from evals.contracts import equal_json
from evals.dataset import DATASET, load_dataset
from evals.models import Profile
from evals.recheck import _key

from .comparison import comparisons
from .diagnosis import diagnose

if TYPE_CHECKING:
    from evals.contracts import Json


def _condition(directory: Path, mode: str, run: Json) -> Json:
    spec = json.loads((directory / f"{mode}.json").read_bytes())
    profile = Profile.model_validate(
        json.loads((directory / "manifest.json").read_bytes())["profile"]
    )
    controls = None
    if profile.api != "codex_cli":
        template = json.loads((directory / f"{mode}.model.json").read_bytes())
        if not equal_json(template, model_input(profile, spec)):
            raise ValueError("Provider template differs from pinned specification and profile")
        observed = run["provider"]["observed"]
        if run["mock_policy_sha256"] and observed == [profile.model]:
            controls = (run["mock_policy_sha256"], run["limits"], profile.api, profile.base_url)
    return {
        "profile": profile,
        "spec": spec,
        "controls": controls,
        "repeat": run["limits"]["repeat"],
    }


def _summary(rows: list[Json], failures: list[Json]) -> Json:
    return {
        "recorded": len(rows),
        "verified": sum(s["metrics"]["verified"] for s in rows),
        "incomplete": sum(not s["metrics"]["completed"] for s in rows),
        "failed": len(failures),
        "signals": Counter(key for f in failures for key in f["signals"]),
        "routes": Counter(f["next_check"] for f in failures),
        "hypotheses": Counter(k for f in failures for k in f["hypotheses"]),
        "unresolved": sum(not f["hypotheses"] for f in failures),
        "by_tool": Counter(f["tool"] for f in failures),
        "by_category": Counter(f["category"] for f in failures),
    }


async def attribute(
    runs: list[Path], *, candidate: Path | None = None, check_mock: bool = False
) -> tuple[Json, list[Json]]:
    """Recompute frozen scores and inspect failed trials without changing any verdict."""
    report, rows = analyze(runs, candidate=candidate)
    cases = {r["id"]: r for r in load_dataset(DATASET.with_name(report["dataset"]))}
    failures = []
    conditions = {}
    sources = {}
    for directory, (label, run) in zip(runs, report["runs"].items(), strict=True):
        raw = (directory / "trials.jsonl").read_bytes()
        if hashlib.sha256(raw).hexdigest() != run["trials_sha256"]:
            raise ValueError("Trial data changed during analysis")
        trials = {_key(t): t for t in map(json.loads, raw.splitlines())}
        for mode in run["modes"]:
            conditions[label, mode] = _condition(directory, mode, run)
        sources[label] = {
            k: run[k]
            for k in (
                "provider",
                "baseline",
                "spec_sha256",
                "manifest_sha256",
                "trials_sha256",
                "mock_policy_sha256",
                "limits",
                "missing",
                "unpaired",
            )
        }
        for score in rows:
            if score["run"] != label or score["metrics"]["verified"]:
                continue
            spec = conditions[label, score["mode"]]["spec"]
            tools = {t["name"]: t for t in spec["tools"]}
            failures.append(
                await diagnose(
                    cases[score["case_id"]],
                    trials[_key(score)],
                    score,
                    tools,
                    check_mock=check_mock,
                )
            )
    differences = comparisons(rows, failures, conditions)
    for label, info in sources.items():
        info["modes"] = {
            mode: _summary(
                [s for s in rows if s["run"] == label and s["mode"] == mode],
                [f for f in failures if f["run"] == label and f["mode"] == mode],
            )
            for mode in report["runs"][label]["modes"]
        }
    return {
        "format": 1,
        "scoring": {
            k: report[k] for k in ("version", "scope", "scorer_sha256", "dataset", "dataset_sha256")
        },
        "check_mock": check_mock,
        "runs": sources,
        "differences": differences,
    }, failures


def save(output: Path, report: Json, failures: list[Json]) -> None:
    """Write trial-level evidence separately from counts and paired observations."""
    output.mkdir(parents=True, exist_ok=False)
    lines = [
        "# Failure attribution",
        "",
        "Signals can overlap. Associations do not establish causation.",
        "Missing trials have no verdict. Incomplete trials retain safety findings.",
        "",
        "| Run | Profile | Mode | Recorded | Verified | Failed | Incomplete | Missing |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for label, run in report["runs"].items():
        for mode, stats in run["modes"].items():
            missing = sum(key[0] == mode for key in run["missing"])
            lines.append(
                f"| {label} | {run['provider']['model']} | {mode} | {stats['recorded']} | "
                f"{stats['verified']} | {stats['failed']} | {stats['incomplete']} | {missing} |"
            )
    lines.extend(
        [
            "",
            "## Investigation queue",
            "",
            "| Run | Mode | Case | Repeat | Signals | Fields | Hypotheses | Next check |",
            "| --- | --- | --- | ---: | --- | --- | --- | --- |",
        ]
    )
    for f in failures:
        reasons = ", ".join(f"{k} ({v})" for k, v in f["hypotheses"].items()) or "unresolved"
        lines.append(
            f"| {f['run']} | {f['mode']} | {f['case_id']} | {f['repeat']} | "
            f"{', '.join(f['signals'] + f['risks'])} | {', '.join(f['fields'])} | "
            f"{reasons} | {f['next_check']} |"
        )
    (output / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (output / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (output / "failures.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in failures), encoding="utf-8"
    )
