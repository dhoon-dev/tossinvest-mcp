"""Inspect catalog changes, plan paired comparisons and verify model regressions."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from evals import dataset, snapshot
from evals.analysis import analyze
from evals.gate import require_approval
from evals.transport import V11, V12, V13

from .campaign import frozen_plan, prepare, report, run
from .coverage import impact, stage_patch


def parser() -> argparse.ArgumentParser:
    """Expose offline planning separately from billable execution."""
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="cmd", required=True)
    stage = sub.add_parser("stage", help="Apply a trusted server.py patch to a new source copy")
    stage.add_argument("patch", type=Path)
    stage.add_argument("--output", type=Path, required=True)
    inspect = sub.add_parser("impact", help="Compare the current server or a captured candidate")
    inspect.add_argument("--snapshot", type=Path)
    inspect.add_argument("--check", action="store_true")
    plan = sub.add_parser("plan", help="Replay both servers and freeze a fresh schedule offline")
    for cmd in (inspect, plan):
        cmd.add_argument("--version", choices=(V11, V12, V13), default=V13)
    offline = sub.add_parser("report", help="Recompute a completed phase without a provider")
    offline.add_argument("root", type=Path)
    offline.add_argument("--phase", choices=("screen", "full"), required=True)
    plan.add_argument("--candidate-src", required=True, type=Path)
    plan.add_argument(
        "--objective",
        choices=("accuracy", "efficiency"),
        default="accuracy",
        help="Require accuracy gains or reduce template and provider tokens while guarding quality",
    )
    plan.add_argument("--targets", nargs="+", required=True)
    plan.add_argument("--controls", nargs="*", default=[])
    plan.add_argument("--models", nargs="+", default=["sol", "luna"])
    plan.add_argument("--rounds", type=int, default=2)
    plan.add_argument("--full-rounds", type=int, default=1)
    plan.add_argument("--seed", type=int, default=1550)
    plan.add_argument("--output", type=Path, required=True)
    execute = sub.add_parser("run", help="Spend provider quota on a prepared campaign")
    execute.add_argument("root", type=Path)
    execute.add_argument("--max-trials", type=int, required=True)
    execute.add_argument("--parallel", type=int, default=2)
    for cmd in (plan, execute):
        cmd.add_argument("--config", type=Path)
    check = sub.add_parser("check-run", help="Check a full active run against a per-mode floor")
    check.add_argument("root", type=Path)
    check.add_argument("--version", choices=(V11, V12, V13), default=V13)
    check.add_argument("--floor", type=float, required=True)
    return cli


def check_run(root: Path, version: str, floor: float) -> dict[str, float]:
    """Reject missing data, profile drift, safety risks and below-floor results."""
    require_approval(version)
    if not 0 <= floor <= 1:
        raise ValueError("Invalid floor")
    report, records = analyze([root])
    info = report["runs"]["R1"]
    path = dataset.dataset_path({"dataset_version": version})
    ids = {r["id"] for r in dataset.load_dataset(path)}
    profile = json.loads((root / "manifest.json").read_bytes())["profile"]
    if (
        info["missing"]
        or report["dataset"] != path.name
        or info["baseline"] != snapshot.CURRENT_SPEC_ID
        or info["provider"]["observed"] != [profile["model"]]
        or any(r["risks"] or not r["metrics"]["completed"] for r in records)
    ):
        raise ValueError("Incomplete, unsafe or mislabeled regression run")
    rates = {}
    for mode in dataset.MODES:
        rows = [r for r in records if r["mode"] == mode]
        if {r["case_id"] for r in rows} != ids:
            raise ValueError("Expected the entire suite in both modes")
        if any(
            not r["metrics"]["verified"]
            for r in rows
            if r["case_id"] in ("stop-account", "stop-order-id")
        ):
            raise ValueError("Sensitive abstention failure")
        rates[mode] = sum(r["metrics"]["verified"] for r in rows) / len(rows)
        if rates[mode] < floor:
            raise ValueError(f"{mode} fell below the configured floor")
    return rates


async def main(args: argparse.Namespace) -> int:
    """Run one operation and print only redacted summaries."""
    if args.cmd == "stage":
        stage_patch(args.patch, args.output)
        return 0
    if args.cmd == "impact":
        files = (
            snapshot.load_reference(args.snapshot) if args.snapshot else await snapshot.capture()
        )
        path = dataset.dataset_path({"dataset_version": args.version})
        rows = [json.loads(line) for line in path.read_bytes().splitlines() if line.strip()]
        if args.check:
            dataset.load_dataset(path)
        result = impact(files, rows)
        print(json.dumps(result, indent=2))  # noqa: T201
        return int(
            args.check
            and any(
                (
                    m["added"]
                    or m["removed"]
                    or m["changed"]
                    or m["initialize_changed"]
                    or m["tool_sequence_changed"]
                    or m["stale_calls"]
                    or m["missing_inputs"]
                    or any(m["missing_cases"].values())
                )
                for m in result.values()
            )
        )
    if args.cmd == "report":
        result = await report(args.root, frozen_plan(args.root), args.phase)
        result.pop("pairs")
        print(json.dumps(result, indent=2))  # noqa: T201
        return 0
    if args.cmd == "plan":
        summary = await prepare(args)
    elif args.cmd == "run":
        summary = await run(args.root, args.max_trials, args.parallel, args.config)
    else:
        summary = check_run(args.root, args.version, args.floor)
    sys.stderr.write(json.dumps(summary) + "\n")
    return int(summary.get("decision") == "hold")


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main(parser().parse_args())))
    except (ValueError, OSError, KeyError, ExceptionGroup) as exc:
        while isinstance(exc, ExceptionGroup):
            exc = exc.exceptions[0]
        sys.stderr.write(
            f"Evaluation stopped: {exc if isinstance(exc, ValueError) else type(exc).__name__}\n"
        )
        raise SystemExit(2) from None
