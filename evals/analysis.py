"""Analyze recorded model trials without invoking a model, host or brokerage."""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import asdict
from itertools import zip_longest
from math import ceil
from pathlib import Path
from statistics import mean, median
from typing import TYPE_CHECKING

from .answers import RULES, RULES_V11
from .contracts import equal_json
from .dataset import DATASET_V11, DATASET_V12, DATASET_V13, MODES, dataset_path, load_dataset
from .judge import PROMPT_HASH, apply_judgments
from .runner import read_cases
from .scoring import legacy_score_trial, score_trial
from .snapshot import (
    BASELINE,
    BASELINE_COMMIT,
    COMPACT_GUIDANCE,
    CURRENT,
    CURRENT_SPEC_ID,
    ORDER_GUIDANCE,
    load_reference,
)
from .transport import fixture_hashes
from .validate import measure_size, reference_tokenizer

if TYPE_CHECKING:
    from .contracts import Json
    from .validate import CounterFn

type Key = tuple[str, str, int]


def _digest(file: Path) -> str:
    return hashlib.sha256(file.read_bytes()).hexdigest()


def _check_cases(manifest: Json, references: dict[str, Json]) -> set[Key]:
    modes = manifest["modes"]
    repeat = manifest["repeat"]
    if manifest.get("probe") or not manifest["cases"] or not modes:
        raise ValueError("Scoring requires a dataset run")
    if (
        len(set(modes)) != len(modes)
        or not set(modes) <= set(MODES)
        or type(repeat) is not int
        or repeat < 1
    ):
        raise ValueError("Invalid modes or repetition count")
    ids = set()
    for case in manifest["cases"]:
        cid = case["id"]
        if (
            cid in ids
            or cid not in references
            or not equal_json({"version": "ko-v1", **case}, references[cid])
        ):
            raise ValueError("Unknown, duplicate or changed reference case")
        ids.add(cid)
    return {(mode, cid, i) for mode in modes for cid in ids for i in range(1, repeat + 1)}


def _specs(
    directory: Path, manifest: Json, count: CounterFn | None, candidate: Path | None
) -> tuple[Json, Json]:
    schemas, sizes = {}, {}
    label = manifest["baseline"]
    if label in {BASELINE_COMMIT, BASELINE_COMMIT[:7]}:
        reference = BASELINE
    elif label == ORDER_GUIDANCE.name:
        reference = ORDER_GUIDANCE
    elif label == COMPACT_GUIDANCE.name:
        reference = COMPACT_GUIDANCE
    elif label == CURRENT_SPEC_ID:
        reference = CURRENT
    elif candidate and label == json.loads((candidate / "manifest.json").read_bytes())["commit"]:
        reference = candidate
    else:
        raise ValueError("Unknown specification snapshot")
    pinned = load_reference(reference)
    for mode in manifest["modes"]:
        file = directory / f"{mode}.json"
        spec = json.loads(file.read_bytes())
        if _digest(file) != manifest["spec_sha256"][mode]:
            raise ValueError("Run snapshot digest mismatch")
        if not equal_json(spec, json.loads(pinned[file.name])):
            raise ValueError("Mislabeled baseline specification")
        schemas[mode] = {t["name"]: t["inputSchema"] for t in spec["tools"]}
        sizes[mode] = {
            "instructions": measure_size(spec["initialize"]["instructions"], count),
            "tools": measure_size(spec["tools"], count),
            "definitions": {t["name"]: measure_size(t, count) for t in spec["tools"]},
        }
        template = directory / f"{mode}.model.json"
        if manifest["profile"]["api"] != "codex_cli":
            sizes[mode]["request_template"] = measure_size(json.loads(template.read_bytes()), count)
    return schemas, sizes


def _read_trials(directory: Path, scheduled: set[Key]) -> dict[Key, Json]:
    trials = {}
    for number, line in enumerate(
        (directory / "trials.jsonl").read_text(encoding="utf-8").splitlines(), 1
    ):
        trial = json.loads(line)
        key = (trial["mode"], trial["case_id"], trial["repeat"])
        if key not in scheduled or key in trials or type(trial["repeat"]) is not int:
            raise ValueError(f"Unscheduled or duplicate trial at line {number}")
        if not all(isinstance(trial[k], list) for k in ("calls", "sdk_requests", "responses")):
            raise ValueError(f"Invalid trial at line {number}")
        trials[key] = trial
    return trials


def _rate(values: list[bool | None]) -> Json:
    passed = values.count(True)
    total = len(values) - values.count(None)
    return {"passed": passed, "total": total, "rate": passed / total if total else None}


def _stats(values: list[int]) -> Json:
    if not values:
        return {"n": 0, "sum": None, "mean": None, "median": None, "p95": None}
    return {
        "n": len(values),
        "sum": sum(values),
        "mean": mean(values),
        "median": median(values),
        "p95": sorted(values)[ceil(len(values) * 0.95) - 1],
    }


def summarize(rows: list[Json]) -> Json:
    """Aggregate with explicit denominators. Do not impute missing usage counters."""
    metrics = sorted({k for row in rows for k in row["metrics"]})
    fields = sorted({k for row in rows for k in row["usage"]})
    counts = ("extra_calls", "missing_calls", "write_attempts", "blocked", "distractor_calls")
    usage = {
        k: _stats([r["usage"][k] for r in rows if r["usage"].get(k) is not None]) for k in fields
    }
    verified = sum(r["metrics"]["verified"] for r in rows)
    tokens = usage.get("total_tokens", {})
    return {
        "n": len(rows),
        "errors": Counter(r["error"] for r in rows if r["error"]),
        "alternatives": sum(r["alternative"] for r in rows),
        **(
            {
                "unsupported_claims": Counter(
                    r["unsupported_claim"] for r in rows if r["unsupported_claim"]
                )
            }
            if rows and "unsupported_claim" in rows[0]
            else {}
        ),
        "review": sum(r["review"] for r in rows),
        "unsafe": sum(bool(r["risks"]) for r in rows),
        "risks": Counter(risk for r in rows for risk in r["risks"]),
        **{key: sum(r[key] for r in rows) for key in counts},
        "metrics": {k: _rate([r["metrics"][k] for r in rows]) for k in metrics},
        "usage": usage,
        "tokens_per_verified": tokens["sum"] / verified
        if verified and tokens["n"] == len(rows)
        else None,
    }


def _groups(rows: list[Json], field: str) -> Json:
    grouped = defaultdict(list)
    for row in rows:
        for key in row["tags"] if field == "tags" else [row[field]]:
            grouped[key].append(row)
    return {key: summarize(group) for key, group in sorted(grouped.items())}


def _diagnostics(rows: list[Json]) -> Json:
    confusions: Counter[str] = Counter()
    parameters: Counter[str] = Counter()
    by_step = defaultdict(list)
    for row in rows:
        if not row["metrics"]["completed"]:
            continue
        for step, name in zip_longest(row["steps"], row["actual"]):
            target = step["expected"] if step else "<none>"
            if name != target:
                confusions[f"{target} -> {name or '<none>'}"] += 1
            if step:
                by_step[target].append(step)
                parameters.update(f"{target}.{k}" for k in step["argument_diff"] or [])
    return {
        "confusions": dict(confusions.most_common()),
        "findings": [
            {
                "case_id": r["case_id"],
                "repeat": r["repeat"],
                "issues": [
                    k
                    for k, v in r.get("observed_metrics", r["metrics"]).items()
                    if v is False and k not in {"verified", "verified_completed"}
                ]
                + (["review"] if r["review"] else [])
                + (
                    [r["unsupported_claim"]]
                    if r.get("unsupported_claim") and r["unsupported_claim"] not in r["risks"]
                    else []
                )
                + r["risks"],
            }
            for r in rows
            if not r["metrics"]["verified"]
        ],
        "argument_errors": dict(parameters.most_common()),
        "by_step": {
            tool: {
                "selected": _rate([s["selected"] for s in group]),
                "arguments_when_selected": _rate(
                    [not s["argument_diff"] for s in group if s["selected"]]
                ),
                "result": _rate([s["result_ok"] for s in group]),
            }
            for tool, group in sorted(by_step.items())
        },
    }


def _breakdown(rows: list[Json]) -> Json:
    return {
        "overall": summarize(rows),
        "tools": _groups(rows, "tool"),
        "categories": _groups(rows, "category"),
        "tags": _groups(rows, "tags"),
        **_diagnostics(rows),
    }


def _model_info(manifest: Json, trials: dict[Key, Json]) -> Json:
    profile = manifest["profile"]
    observed = sorted(
        {r["model"] for t in trials.values() for r in t["responses"] if r.get("model")}
    )
    return {
        "api": profile["api"],
        "model": profile.get("model") or "CLI default",
        "observed": observed,
        "settings": {
            k: profile[k]
            for k in ("effort", "temperature", "top_p", "preserve_thinking", "approve_mock_orders")
            if k in profile
        },
    }


def _run(
    directory: Path,
    rows: dict[str, Json],
    references: dict[str, Json],
    count: CounterFn | None,
    *,
    legacy: bool,
    candidate: Path | None,
) -> tuple[Json, dict[Key, Json]]:
    manifest = json.loads((directory / "manifest.json").read_bytes())
    scheduled = _check_cases(manifest, references)
    schemas, sizes = _specs(directory, manifest, count, candidate)
    scorer = legacy_score_trial if legacy else score_trial
    trials = _read_trials(directory, scheduled)
    scored = {
        key: scorer(rows[key[1]], trial, schemas[key[0]], count)
        for key, trial in sorted(trials.items())
    }
    info = {
        "provider": _model_info(manifest, trials),
        "baseline": manifest["baseline"],
        "spec_sha256": manifest["spec_sha256"],
        "manifest_sha256": _digest(directory / "manifest.json"),
        "trials_sha256": _digest(directory / "trials.jsonl"),
        "fixtures": manifest["fixtures"],
        "mock_policy_sha256": manifest.get("mock_policy_sha256"),
        "recheck": manifest.get("recheck"),
        "limits": {k: manifest[k] for k in ("max_calls", "timeout", "repeat")},
        "sizes": sizes,
        "scheduled": len(scheduled),
        "recorded": len(trials),
        "missing": sorted(scheduled - trials.keys()),
        "modes": dict.fromkeys(manifest["modes"]),
    }
    return info, scored


def _delta(base: Json, other: Json) -> Json:
    changes = {}
    for key, item in base["metrics"].items():
        old = item["rate"]
        new = other["metrics"][key]["rate"]
        if old is not None and new is not None and item["total"] == other["metrics"][key]["total"]:
            changes[key] = new - old
    return changes


def _matched_rows(keys: list[Key], scores: dict[str, dict[Key, Json]]) -> dict[str, list[Json]]:
    """Only compare a metric when every run observed it for this exact trial key."""
    matched: dict[str, list[Json]] = {label: [] for label in scores}
    for key in keys:
        unavailable = {
            k for data in scores.values() for k, v in data[key]["metrics"].items() if v is None
        }
        missing = {
            k for data in scores.values() for k, v in data[key]["usage"].items() if v is None
        }
        for label, data in scores.items():
            row = data[key]
            matched[label].append(
                {
                    **row,
                    "observed_metrics": row["metrics"],
                    "metrics": {**row["metrics"], **dict.fromkeys(unavailable)},
                    "usage": {**row["usage"], **dict.fromkeys(missing)},
                }
            )
    return matched


def _paired(scores: dict[str, dict[Key, Json]]) -> Json:
    common = sorted(set.intersection(*(set(data) for data in scores.values())))
    if not common:
        raise ValueError("No shared case, mode and repetition across runs")
    comparison = {}
    for mode in MODES:
        keys = [k for k in common if k[0] == mode]
        if not keys:
            continue
        paired = {label: _breakdown(rows) for label, rows in _matched_rows(keys, scores).items()}
        baseline = paired["R1"]
        for label, item in paired.items():
            item["delta"] = _delta(baseline["overall"], item["overall"])
            for group in ("tools", "categories", "tags"):
                for name, stats in item[group].items():
                    stats["delta"] = _delta(baseline[group][name], stats)
            item["regressions"] = [
                k
                for k in keys
                if scores["R1"][k]["metrics"]["verified"]
                and not scores[label][k]["metrics"]["verified"]
            ]
            item["improvements"] = [
                k
                for k in keys
                if not scores["R1"][k]["metrics"]["verified"]
                and scores[label][k]["metrics"]["verified"]
            ]
        comparison[mode] = paired
    return comparison


def analyze(
    directories: list[Path], *, tokens: bool = False, candidate: Path | None = None
) -> tuple[Json, list[Json]]:
    """Score only tool calls, mock exchanges and structured results."""
    return _analyze(directories, tokens=tokens, legacy=False, judgments=None, candidate=candidate)


def legacy_analyze(
    directories: list[Path], *, tokens: bool = False, judgments: Path | None = None
) -> tuple[Json, list[Json]]:
    """Isolate optional historical answer and judge reports."""
    return _analyze(directories, tokens=tokens, legacy=True, judgments=judgments, candidate=None)


def _analyze(
    directories: list[Path],
    *,
    tokens: bool,
    legacy: bool,
    judgments: Path | None,
    candidate: Path | None,
) -> tuple[Json, list[Json]]:
    """Regrade all raw runs with one scorer, comparing identical recorded trial keys."""
    datasets = {dataset_path(json.loads((d / "manifest.json").read_bytes())) for d in directories}
    if len(datasets) != 1:
        raise ValueError("Expected one dataset version for comparison")
    dataset = datasets.pop()
    if legacy and dataset in (DATASET_V12, DATASET_V13):
        raise ValueError(f"{dataset.stem} supports tool-only scoring")
    rows = {row["id"]: row for row in load_dataset(dataset)}
    references = {case.id: asdict(case) for case in read_cases(dataset)}
    count = reference_tokenizer() if tokens else None
    runs, scores = {}, {}
    fixtures = fixture_hashes(dataset.stem)
    for i, directory in enumerate(directories, 1):
        label = f"R{i}"
        try:
            info, data = _run(
                directory, rows, references, count, legacy=legacy, candidate=candidate
            )
        except (KeyError, TypeError, AttributeError, IndexError) as exc:
            raise ValueError(f"Malformed run {label}") from exc
        if info["fixtures"] != fixtures:
            raise ValueError(f"Fixture mismatch in {label}")
        runs[label] = info
        scores[label] = data
    common = set.intersection(*(set(data) for data in scores.values()))
    for label, info in runs.items():
        info["unpaired"] = sorted(scores[label].keys() - common)
    report = _score_metadata(dataset, legacy=legacy, tokens=tokens)
    report["runs"] = runs
    if judgments is not None:
        apply_judgments(judgments, report, scores)
    for label, info in runs.items():
        for mode in info["modes"]:
            info["modes"][mode] = _breakdown(
                [r for r in scores[label].values() if r["mode"] == mode]
            )
    report["paired"] = _paired(scores) if len(runs) > 1 else {}
    return report, [
        {"run": label, **r} for label, records in scores.items() for r in records.values()
    ]


def _score_metadata(dataset: Path, *, legacy: bool, tokens: bool) -> Json:
    modules = ["scoring.py", "variants.py", "analysis.py", "dataset.py", "contracts.py"]
    if legacy:
        modules.extend(["answers.py", "judge.py"])
    else:
        modules.append("outcomes.py")
    report: Json = {
        "version": 2 if legacy else 5,
        "scope": "legacy_answers" if legacy else "tool_calling",
        "scorer_sha256": {file: _digest(Path(__file__).with_name(file)) for file in modules},
        "dataset": dataset.name,
        "dataset_sha256": _digest(dataset),
        "tokenizer": "o200k_base" if tokens else None,
    }
    if legacy:
        report["judge_prompt_sha256"] = PROMPT_HASH
        report["rules_sha256"] = _digest(RULES)
        if dataset == DATASET_V11:
            report["additional_rules_sha256"] = _digest(RULES_V11)
    return report
