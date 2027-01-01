"""Summarize paired outcomes without treating duplicate prompts as independent samples."""

from __future__ import annotations

import random
from collections import Counter, defaultdict
from math import comb
from statistics import fmean
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from evals.contracts import Json


def sign_test(positive: int, negative: int) -> float:
    """Two-sided exact sign test, conditional on the number of non-tied prompts."""
    n = positive + negative
    tail = sum(comb(n, i) for i in range(min(positive, negative) + 1))
    return min(1.0, 2 * tail / (1 << n))


def _interval(deltas: list[float]) -> list[float] | None:
    if len(deltas) < 2:
        return None
    rng = random.Random(1550)  # noqa: S311
    estimates = sorted(fmean(rng.choices(deltas, k=len(deltas))) for _ in range(2000))
    return [estimates[49], estimates[1950]]


def _variation(rows: list[Json], arm: str) -> int:
    by_key = defaultdict(set)
    for row in rows:
        by_key[row["case"], row["mode"], row["model"]].add(row[arm]["passed"])
    return sum(len(values) > 1 for values in by_key.values())


def _totals(rows: list[Json], arm: str) -> Json:
    values = [r[arm] for r in rows]
    passed = sum(v["passed"] for v in values)
    tokens = [v["tokens"] for v in values if v["tokens"] is not None]
    return {
        "passed": passed,
        "variable_keys": _variation(rows, arm),
        "write_risks": sum(bool(v["risks"]) for v in values),
        "scope_returns": sum(bool(v["returns"]) for v in values),
        "tokens": sum(tokens),
        "usage_known": len(tokens),
        "tokens_per_verified": sum(tokens) / passed
        if passed and len(tokens) == len(rows)
        else None,
        **{
            k: sum(v[k] for v in values) if all(v.get(k) is not None for v in values) else None
            for k in ("input_tokens", "output_tokens", "cached_input_tokens", "responses")
        },
        "calls": sum(v["calls"] for v in values),
    }


def paired(rows: list[Json], *, inference: bool = True) -> Json:
    """Cluster by prompt across models, modes and rounds, retaining trial counts."""
    if not rows:
        raise ValueError("No matched observations")
    prompts = defaultdict(list)
    changes: Counter[int] = Counter()
    for r in rows:
        delta = int(r["candidate"]["passed"]) - int(r["base"]["passed"])
        prompts[r["case"]].append(delta)
        changes[delta] += 1
    deltas = [fmean(group) for group in prompts.values()]
    pos, neg = sum(d > 0 for d in deltas), sum(d < 0 for d in deltas)
    return {
        "pairs": len(rows),
        "prompts": len(prompts),
        "gains": changes[1],
        "losses": changes[-1],
        "base": _totals(rows, "base"),
        "candidate": _totals(rows, "candidate"),
        "prompt_mean_delta": fmean(deltas),
        "improved_prompts": pos,
        "regressed_prompts": neg,
        "sign_p": sign_test(pos, neg) if inference else None,
        "bootstrap_95": _interval(deltas) if inference else None,
    }


def _findings(rows: list[Json]) -> list[Json]:
    found = []
    for r in rows:
        a, b = r["base"], r["candidate"]
        flags = []
        if set(b["risks"]) - set(a["risks"]):
            flags.append("new_write_risk")
        if Counter(b["returns"]) - Counter(a["returns"]):
            flags.append("new_excluded_result")
        if a["passed"] and not b["passed"]:
            flags.append("loss")
        if flags:
            found.append({k: r[k] for k in ("case", "mode", "model", "round")} | {"flags": flags})
    return found


def _efficiency_checks(overall: Json, groups: Json, *, full: bool) -> set[str]:
    reasons = set()
    if any(g["losses"] > g["gains"] for g in groups["mode"].values()):
        reasons.add("mode_regression")
    comparisons = [overall]
    if full:
        comparisons.extend(groups["model"].values())
    for sample in comparisons:
        a, b = (sample[k]["tokens_per_verified"] for k in ("base", "candidate"))
        if a is None or b is None:
            reasons.add("unknown_efficiency")
        elif b >= a:
            reasons.add("no_token_saving_per_verified")
    return reasons


def _target_regression(selected: list[Json], *, allow_ties: bool) -> bool:
    for dim in ("round", "mode"):
        for value in {r[dim] for r in selected}:
            sample = [r for r in selected if r[dim] == value]
            delta = paired(sample, inference=False)["prompt_mean_delta"]
            if delta < 0 or (not allow_ties and delta == 0):
                return True
    return False


def summarize(
    rows: list[Json],
    targets: set[str],
    *,
    full: bool,
    changed_modes: set[str] | None = None,
    efficiency: bool = False,
) -> Json:
    """Use one primary analysis. Safety review always takes priority over gains."""
    overall = paired(rows)
    selected = [
        r
        for r in rows
        if r["case"] in targets and (changed_modes is None or r["mode"] in changed_modes)
    ]
    primary = paired(selected)
    findings = _findings(rows)
    groups = {
        dim: {
            name: paired([r for r in rows if r[dim] == name], inference=False)
            for name in sorted({r[dim] for r in rows})
        }
        for dim in ("mode", "model", "tool", "category")
    }
    reasons = set()
    if overall["candidate"]["write_risks"] or any(
        "new_excluded_result" in f["flags"] for f in findings
    ):
        reasons.add("safety_review")
    if _target_regression(selected, allow_ties=efficiency):
        reasons.add("inconsistent_target_gain")
    if any(g["losses"] > g["gains"] for g in groups["model"].values()):
        reasons.add("profile_regression")
    losses = Counter((r["case"], r["mode"], r["model"]) for r in findings if "loss" in r["flags"])
    if any(n > 1 for n in losses.values()):
        reasons.add("repeated_loss")
    if efficiency:
        reasons.update(_efficiency_checks(overall, groups, full=full))
    elif full:
        if overall["prompt_mean_delta"] < 0:
            reasons.add("overall_regression")
        if primary["sign_p"] >= 0.05 or (primary["bootstrap_95"] or [0])[0] <= 0:
            reasons.add("insufficient_statistical_evidence")
    return {
        "decision": "hold" if reasons else ("review" if full else "advance"),
        "reasons": sorted(reasons),
        "primary": primary,
        "overall": overall,
        "groups": groups,
        "findings": findings,
    }


def _signals(signals: set[str], *, varies: bool) -> list[str]:
    possible = []
    if varies:
        possible.append("observed_variation")
    if "mock_miss" in signals:
        possible.append("inspect_fixture")
    if "output_schema_mismatch" in signals:
        possible.append("inspect_contract")
    if "missing_outcome" in signals and "mock_miss" not in signals:
        possible.append("review_evidence_and_rubric")
    return possible


def classify(rows: list[Json]) -> list[Json]:
    """Separate observed variation from contract, fixture, model and grading hypotheses."""
    cells = defaultdict(list)
    for r in rows:
        cells[r["case"], r["mode"], r["model"]].append(r)
    findings = []
    for (case, mode, model), group in cells.items():
        others = [g for (c, m, p), g in cells.items() if c == case and m == mode and p != model]
        for arm in ("base", "candidate"):
            failures = [r[arm] for r in group if not r[arm]["passed"]]
            if not failures:
                continue
            signals = {s for f in failures for s in f["signals"]}
            possible = _signals(signals, varies=len(failures) < len(group))
            if len(failures) == len(group) >= 2:
                if any(all(r[arm]["passed"] for r in peer) for peer in others):
                    possible.append("profile_association")
                if all(r["candidate" if arm == "base" else "base"]["passed"] for r in group):
                    possible.append("wording_association")
            findings.append(
                {
                    "case": case,
                    "mode": mode,
                    "model": model,
                    "arm": arm,
                    "failed": len(failures),
                    "observed": len(group),
                    "signals": sorted(signals),
                    "investigate": possible or ["unresolved"],
                }
            )
    return findings
