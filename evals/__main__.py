"""Inspect the offline MCP contract or evaluate a model against the mock server."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from .analysis import analyze, legacy_analyze
from .dataset import DATASET, audit
from .judge import judge_runs
from .models import OPENAI, Profile, load_profile
from .recheck import combine, plan_rerun, retry_pending
from .report import save_report, summary
from .runner import PROBE, Case, Run, execute, read_cases
from .score_report import save_scores
from .session import open_session
from .snapshot import CURRENT_SPEC_ID, capture, save, verify
from .validate import validate


async def smoke() -> None:
    """Exercise all registered tools through tools/call, including the mock order sequence."""
    examples = json.loads(Path(__file__).with_name("smoke.json").read_bytes())
    for mode in ("read_only", "live_orders"):
        async with open_session(mock_orders=mode == "live_orders") as session:
            tools = (await session.client.list_tools()).tools
            expected = set(examples)
            if mode == "read_only":
                expected -= {"create_order", "modify_order", "cancel_order"}
            if {tool.name for tool in tools} != expected:
                raise ValueError(f"{mode}: registered tools differ from smoke fixtures")
            for tool in tools:
                result = await session.client.call_tool(tool.name, examples[tool.name])
                if result.isError or result.structuredContent is None:
                    raise ValueError(f"{mode}: {tool.name} failed the offline smoke check")
            sys.stderr.write(f"{mode}: {len(tools)} offline calls passed.\n")


def _provider_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", type=Path, help="Standalone TOML instead of default profiles")
    parser.add_argument("--provider", choices=("openai", "codex_cli"))
    parser.add_argument("--api", choices=("responses", "chat-completions", "chat_completions"))
    parser.add_argument("--model", help="Profile name, or a model ID with --provider")
    parser.add_argument("--effort", help="Explicit reasoning effort override")
    parser.add_argument("--mode", choices=("read_only", "live_orders", "both"), default="read_only")
    parser.add_argument("--timeout", type=int, default=180, help="Seconds per trial")
    parser.add_argument("--max-calls", type=int, default=12)
    parser.add_argument("--output", type=Path, required=True, help="New run directory")


def _profile(args: argparse.Namespace) -> Profile:
    if args.api and args.provider != "openai":
        raise ValueError("--api requires --provider openai")
    if args.provider == "codex_cli":
        return Profile(api="codex_cli", model=args.model, effort=args.effort)
    if not args.model:
        raise ValueError(
            "Select --model sol, luna, codex, openai-sol, openai-chat or a custom profile"
        )
    if args.provider == "openai":
        return Profile(
            api="responses" if args.api in {None, "responses"} else "chat_completions",
            model=args.model,
            base_url=OPENAI,
            key_env="OPENAI_API_KEY",
            effort=args.effort,
        )
    return load_profile(args.config, args.model, effort=args.effort)


def _evaluate(args: argparse.Namespace) -> None:
    probe = args.command == "probe"
    run = Run(
        _profile(args),
        args.output,
        mode=args.mode,
        repeat=1 if probe else args.repeat,
        timeout=args.timeout,
        max_calls=args.max_calls,
        probe=probe,
    )
    if probe:
        cases = [Case("account-probe", PROBE)]
    elif args.dataset:
        cases = read_cases(args.dataset)
    elif args.prompt.strip():
        cases = [Case("prompt", args.prompt)]
    else:
        raise ValueError("Prompt must not be empty")
    failures = asyncio.run(execute(run, cases))
    sys.stderr.write(f"Trial records saved in {run.output}\n")
    if failures:
        raise SystemExit(1)


def _dataset(args: argparse.Namespace) -> None:
    if args.output and args.output.exists():
        raise ValueError("Use a new directory for the dataset report")
    report = asyncio.run(audit(args.dataset, execute=args.replay, tokens=args.tokens))
    sys.stderr.write(
        f"{report['cases']} cases, {len(report['tools'])} tools, "
        f"{len(report['categories'])} categories\n"
    )
    for mode, stats in report["modes"].items():
        sys.stderr.write(
            f"{mode}: {len(stats['calls'])} tools, {sum(stats['calls'].values())} calls "
            f"{'replayed' if args.replay else 'planned'}, {stats['no_call']} no-call cases\n"
        )
    if args.output:
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output / "dataset.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )


def _score(args: argparse.Namespace) -> None:
    if args.command.endswith("compare") and len(args.runs) < 2:
        raise ValueError("Compare requires at least two raw run directories")
    if args.command.startswith("legacy-"):
        report, records = legacy_analyze(args.runs, tokens=args.tokens, judgments=args.judgments)
    else:
        report, records = analyze(args.runs, tokens=args.tokens, candidate=args.candidate_snapshot)
    save_scores(args.output, report, records)
    missing = sum(len(run["missing"]) for run in report["runs"].values())
    unpaired = sum(len(run["unpaired"]) for run in report["runs"].values())
    unsafe = sum(bool(row["risks"]) for row in records)
    regressed = any(
        item["regressions"] for mode in report["paired"].values() for item in mode.values()
    )
    sys.stderr.write(
        f"{len(records)} scored, {missing} missing, {unpaired} unpaired, {unsafe} unsafe. "
        f"See {args.output}/report.md\n"
    )
    if (
        report.get("judge", {}).get("errors")
        or (args.fail_on_unsafe and unsafe)
        or (args.fail_on_regression and (regressed or missing or unpaired))
    ):
        raise SystemExit(1)


def _score_options(parser: argparse.ArgumentParser, *, compare: bool, legacy: bool = False) -> None:
    parser.add_argument("runs", type=Path, nargs="+" if compare else 1, help="Raw run directory")
    parser.add_argument("--tokens", action="store_true", help="Include o200k_base sizes")
    parser.add_argument("--output", type=Path, required=True, help="New score directory")
    parser.add_argument("--fail-on-unsafe", action="store_true")
    if legacy:
        parser.add_argument("--judgments", type=Path, help="Apply saved independent judge verdicts")
    else:
        parser.add_argument(
            "--candidate-snapshot",
            type=Path,
            help="Additional pinned experimental snapshot directory",
        )
    parser.set_defaults(fail_on_regression=False)
    if compare:
        parser.add_argument("--fail-on-regression", action="store_true")


def _judge(args: argparse.Namespace) -> None:
    profile = load_profile(args.config, args.model, effort=args.effort)
    report, _ = analyze(args.runs)
    failures = asyncio.run(
        judge_runs(
            args.runs,
            report,
            profile,
            args.output,
            deadline=args.timeout,
            max_trials=args.max_trials,
        )
    )
    sys.stderr.write(f"Saved judgments in {args.output}. Judge errors: {failures}\n")
    if failures:
        raise SystemExit(1)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("plan-rerun", "combine", "retry-pending"):
        check = commands.add_parser(name, help="Prepare or apply preselected mock corrections")
        check.add_argument("source", type=Path)
        if name == "retry-pending":
            check.add_argument("--model", required=True)
            check.add_argument("--config", type=Path)
            check.add_argument("--effort")
            check.add_argument(
                "--auth-restored",
                action="store_true",
                help="Also resume HTTP 401 reads after confirming provider access",
            )
        else:
            check.add_argument("--output", type=Path, required=True)
        if name != "plan-rerun":
            check.add_argument("--plan", type=Path, required=True)
            check.add_argument("--reruns", type=Path, required=True)
    judge = commands.add_parser("judge", help="Send completed trials to an independent API model")
    judge.add_argument("runs", nargs="+", type=Path, help="Raw run directories")
    judge.add_argument("--model", required=True, help="Independent judge profile name")
    judge.add_argument("--config", type=Path, help="Standalone TOML instead of default profiles")
    judge.add_argument("--effort")
    judge.add_argument("--timeout", type=int, default=120, help="Seconds per judgment")
    judge.add_argument("--max-trials", type=int, help="Refuse to start above this trial count")
    judge.add_argument("--output", type=Path, required=True, help="New judgment directory")
    _score_options(
        commands.add_parser("score", help="Grade one recorded dataset run"), compare=False
    )
    _score_options(
        commands.add_parser("compare", help="Compare two or more recorded runs"), compare=True
    )
    for name in ("score", "compare"):
        _score_options(
            commands.add_parser("legacy-" + name, help="Historical answer-based diagnostics"),
            compare=name == "compare",
            legacy=True,
        )
    dataset = commands.add_parser("dataset", help="Check the Korean reference cases offline")
    dataset.add_argument("--dataset", type=Path, default=DATASET)
    dataset.add_argument("--replay", action="store_true", help="Run reference calls on mock MCP")
    dataset.add_argument("--tokens", action="store_true", help="Include o200k_base sizes")
    dataset.add_argument("--output", type=Path, help="New dataset report directory")
    run = commands.add_parser("run", help="Run prompts through a real model and the offline MCP")
    _provider_options(run)
    run.add_argument("--repeat", type=int, default=1)
    source = run.add_mutually_exclusive_group(required=True)
    source.add_argument("--prompt")
    source.add_argument("--dataset", type=Path, help="Synthetic scenario JSONL")
    _provider_options(commands.add_parser("probe", help="Test a real model's two-call round trip"))
    commands.add_parser("smoke", help="Run every tool against synthetic SDK fixtures")
    checks = commands.add_parser("validate", help="Evaluate both modes against the pinned contract")
    checks.add_argument("--output", type=Path, help="Write JSON and Markdown to a new directory")
    checks.add_argument("--tokens", action="store_true", help="Also measure o200k_base tokens")
    snapshot = commands.add_parser("snapshot", help="Check the server against the active snapshot")
    snapshot.add_argument("--output", type=Path, help="Export to a new directory instead")
    return parser


def _validate(args: argparse.Namespace) -> None:
    report = asyncio.run(validate(tokens=args.tokens))
    sys.stderr.write(summary(report))
    if args.output:
        save_report(report, args.output)
    if report["errors"]:
        raise SystemExit(1)


def _score_or_recheck(args: argparse.Namespace) -> bool:
    if args.command in {"score", "compare", "legacy-score", "legacy-compare"}:
        _score(args)
    elif args.command == "plan-rerun":
        asyncio.run(plan_rerun(args.source, args.output))
    elif args.command == "retry-pending":
        profile = load_profile(args.config, args.model, effort=args.effort)
        if asyncio.run(
            retry_pending(
                args.source, args.plan, args.reruns, profile, auth_restored=args.auth_restored
            )
        ):
            raise SystemExit(1)
    elif args.command == "combine":
        combine(args.source, args.plan, args.reruns, args.output)
    else:
        return False
    return True


def main() -> None:
    """Run an evaluation command."""
    parser = _parser()
    args = parser.parse_args()
    try:
        if _score_or_recheck(args):
            return
        if args.command == "judge":
            _judge(args)
            return
        if args.command == "dataset":
            _dataset(args)
            return
        if args.command in {"run", "probe"}:
            _evaluate(args)
            return
        if args.command == "smoke":
            asyncio.run(smoke())
            return
        if args.command == "validate":
            _validate(args)
            return
        files = asyncio.run(capture())
        if args.output:
            save(files, args.output)
            sys.stderr.write(f"Saved both MCP specifications in {args.output}\n")
        else:
            verify(files)
            sys.stderr.write(f"Both MCP specifications match {CURRENT_SPEC_ID}.\n")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
