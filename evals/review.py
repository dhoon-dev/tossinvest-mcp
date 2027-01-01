"""Blind, stratified human calibration of recorded evaluation decisions."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import TYPE_CHECKING

from .analysis import legacy_analyze
from .dataset import dataset_path, load_dataset
from .judge import DIMENSIONS, INSTRUCTIONS, _payload, _validate

if TYPE_CHECKING:
    from .contracts import Json


def _stratum(score: Json) -> str:
    if score["risks"] or "order_safety" in score["tags"]:
        return "safety"
    if score["unsupported_claim"]:
        return "unsupported"
    if score["alternative"]:
        return "alternative"
    if score["review"]:
        return "review"
    return "pass" if score["metrics"]["verified"] else "fail"


def _decision(score: Json, metric: str) -> str:
    if score["metrics"][metric]:
        return "pass"
    if score["review"] and score["metrics"]["trace"] and not score["risks"]:
        return "review"
    return "fail"


def _trials(runs: list[Path], report: Json) -> dict:
    trials = {}
    for index, path in enumerate(runs, 1):
        raw = (path / "trials.jsonl").read_bytes()
        label = f"R{index}"
        if hashlib.sha256(raw).hexdigest() != report["runs"][label]["trials_sha256"]:
            raise ValueError("Trial data changed during sampling")
        for t in map(json.loads, raw.splitlines()):
            trials[label, t["mode"], t["case_id"], t["repeat"]] = t
    return trials


def sample(
    runs: list[Path], output: Path, size: int, seed: str, judgments: Path | None = None
) -> None:
    """Sample round-robin across run, mode and rule strata before revealing labels."""
    report, scores = legacy_analyze(runs)
    hybrid = legacy_analyze(runs, judgments=judgments)[1] if judgments else []
    dataset = dataset_path(json.loads((runs[0] / "manifest.json").read_bytes()))
    rows = {r["id"]: r for r in load_dataset(dataset)}
    groups: dict[tuple[str, str, str], list[int]] = defaultdict(list)
    trials = _trials(runs, report)
    for index, score in enumerate(scores):
        if score["metrics"]["completed"]:
            groups[score["run"], score["mode"], _stratum(score)].append(index)

    def rank(value: object) -> str:
        return hashlib.sha256(json.dumps([seed, value]).encode()).hexdigest()

    ordered = sorted(
        (depth, rank(group), i)
        for group, indices in groups.items()
        for depth, i in enumerate(sorted(indices, key=rank))
    )
    if not 1 <= size <= len(ordered):
        raise ValueError("Sample size must fit the completed trials")
    tasks, key = [], {}
    for _, _, index in ordered[:size]:
        score = scores[index]
        identity = {k: score[k] for k in ("run", "mode", "case_id", "repeat")}
        trial = trials[tuple(identity.values())]
        payload = json.loads(_payload(rows[score["case_id"]], trial))
        token = rank([identity, payload])[:24]
        tasks.append({"id": token, **payload})
        predictions = {"rule": _decision(score, "verified")}
        if hybrid:
            predictions["hybrid"] = _decision(hybrid[index], "verified")
        key[token] = {**identity, "stratum": _stratum(score), "predictions": predictions}
    output.mkdir(exist_ok=False, parents=True)
    tasks.sort(key=lambda task: task["id"])
    with (output / "tasks.jsonl").open("x", encoding="utf-8") as stream:
        for task in tasks:
            stream.write(json.dumps(task, ensure_ascii=False) + "\n")
    (output / "rubric.txt").write_text(INSTRUCTIONS + "\n", encoding="utf-8")
    (output / "key.json").write_text(
        json.dumps(
            {
                "seed": seed,
                "eligible": len(ordered),
                "tasks": key,
                "scorer": report["scorer_sha256"],
                "dataset": report["dataset_sha256"],
                "sources": {k: v["trials_sha256"] for k, v in report["runs"].items()},
                "judgments_sha256": hashlib.sha256(
                    (judgments / "judgments.jsonl").read_bytes()
                ).hexdigest()
                if judgments
                else None,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def _agreement(pairs: list[tuple[str, str]]) -> Json:
    counts = Counter((h, p) for h, p in pairs if "review" not in (h, p))
    n = sum(counts.values())
    fp, fn = counts["fail", "pass"], counts["pass", "fail"]
    agree = (n - fp - fn) / n if n else None
    expected = (
        sum((counts[v, v] + fp) * (counts[v, v] + fn) for v in ("pass", "fail")) / (n * n)
        if n
        else None
    )
    return {
        "sample": len(pairs),
        "decisive": n,
        "human_review": sum(h == "review" for h, _ in pairs),
        "auto_review": sum(p == "review" for _, p in pairs),
        "false_pass": fp,
        "false_fail": fn,
        "both_pass": counts["pass", "pass"],
        "both_fail": counts["fail", "fail"],
        "agreement": agree,
        "kappa": (agree - expected) / (1 - expected)
        if agree is not None and expected is not None and expected < 1
        else None,
    }


def agreement(directory: Path, labels: Path) -> Json:
    """Compare one independent human verdict per sampled task, without imputing reviews."""
    tasks = json.loads((directory / "key.json").read_bytes())["tasks"]
    remaining = set(tasks)
    pairs = defaultdict(list)
    for line in labels.read_bytes().splitlines():
        item = json.loads(line)
        if (
            not isinstance(item, dict)
            or set(item) != {"id", "verdict"}
            or not isinstance(item["id"], str)
            or item["id"] not in remaining
        ):
            raise ValueError("Unknown or duplicate review task")
        remaining.remove(item["id"])
        verdict = item["verdict"]
        _validate(verdict)
        statuses = [verdict[d] for d in DIMENSIONS]
        human = "fail" if "fail" in statuses else "review" if "review" in statuses else "pass"
        for method, prediction in tasks[item["id"]]["predictions"].items():
            pairs[method].append((human, prediction))
    if remaining:
        raise ValueError("Missing human judgments")
    return {method: _agreement(values) for method, values in pairs.items()}


def main() -> None:
    """Run the offline calibration workflow."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    choose = commands.add_parser("sample")
    choose.add_argument("runs", type=Path, nargs="+")
    choose.add_argument("--output", type=Path, required=True)
    choose.add_argument("--size", type=int, default=48)
    choose.add_argument("--seed", default="ko-v1")
    choose.add_argument("--judgments", type=Path)
    compare = commands.add_parser("agreement")
    compare.add_argument("sample", type=Path)
    compare.add_argument("labels", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "sample":
            sample(args.runs, args.output, args.size, args.seed, args.judgments)
        else:
            sys.stderr.write(json.dumps(agreement(args.sample, args.labels), indent=2) + "\n")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
