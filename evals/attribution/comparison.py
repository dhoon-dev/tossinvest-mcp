"""Describe repeated observations and paired differences without assigning causality."""

from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from itertools import combinations
from typing import TYPE_CHECKING

from evals.contracts import equal_json

if TYPE_CHECKING:
    from evals.contracts import Json


def _factors(spec: Json) -> Json:
    residual = deepcopy(spec)
    descriptions = {}
    parameters = {}
    for tool in residual["tools"]:
        name = tool["name"]
        descriptions[name] = tool.pop("description", None)
        for field, schema in tool["inputSchema"]["properties"].items():
            parameters[f"{name}.{field}"] = schema.pop("description", None)
    return {
        "instructions": residual["initialize"].pop("instructions", None),
        "tool_description": descriptions,
        "parameter_description": parameters,
        "other_metadata": residual,
    }


def contrast(left: Json, right: Json) -> str | None:
    """Allow a profile difference or a single metadata family with matching controls."""
    if not left["controls"] or left["controls"] != right["controls"]:
        return None
    a, b = _factors(left["spec"]), _factors(right["spec"])
    changes = [k for k in a if not equal_json(a[k], b[k])]
    if left["profile"] != right["profile"]:
        return None if changes else "profile"
    if not changes:
        return "same_condition"
    if len(changes) == 1 and changes[0] != "other_metadata":
        return changes[0]
    return None


def _strength(factor: str | None, counts: list[int], paired: int, scheduled: int) -> str:
    """Rank associations for investigation, never a causal explanation."""
    if not factor or all(counts):
        return "unresolved"
    if factor == "same_condition":
        return "confirmed"
    if paired == scheduled == max(counts) and paired >= 2:
        return "probable"
    return "possible"


type Groups = dict[tuple[str, str, str], dict[str, dict[int, bool]]]


def _repetitions(scores: list[Json], failures: list[Json]) -> Groups:
    groups: Groups = defaultdict(lambda: defaultdict(dict))
    for row in scores:
        if row["metrics"]["completed"]:
            groups[row["case_id"], row["mode"], row["tool"]][row["run"]][row["repeat"]] = row[
                "metrics"
            ]["verified"]
    for item in failures:
        key = item["case_id"], item["mode"], item["tool"]
        runs = groups.get(key, {})
        observed = runs.get(item["run"], {})
        item["repeats"] = {"passes": sum(observed.values()), "completed": len(observed)}
        if item["repeat"] in observed and any(observed.values()):
            item["hypotheses"]["within_run_variation"] = "confirmed"
    return groups


def comparisons(
    scores: list[Json], failures: list[Json], conditions: dict[tuple[str, str], Json]
) -> list[Json]:
    """Compare completed outcomes only within a case, mode and repetition."""
    groups = _repetitions(scores, failures)
    contrasts = {
        (a, b, mode): contrast(conditions[a, mode], conditions[b, mode])
        for (a, mode), (b, other) in combinations(conditions, 2)
        if mode == other
    }
    results = []
    by_key = {(f["run"], f["case_id"], f["mode"], f["repeat"]): f for f in failures}
    for (case, mode, tool), runs in groups.items():
        for a, b in combinations(runs, 2):
            factor = contrasts[a, b, mode]
            common = sorted(runs[a].keys() & runs[b].keys())
            gains = [i for i in common if runs[b][i] and not runs[a][i]]
            losses = [i for i in common if runs[a][i] and not runs[b][i]]
            if not common or not (gains or losses):
                continue
            level = _strength(
                factor, [len(gains), len(losses)], len(common), conditions[a, mode]["repeat"]
            )
            if level != "unresolved":
                association = (
                    "between_run_variation"
                    if factor == "same_condition"
                    else f"{factor}_association"
                )
                for label, indices in ((a, gains), (b, losses)):
                    for index in indices:
                        item = by_key[label, case, mode, index]
                        item["hypotheses"][f"{association}_{a}_{b}"] = level
            results.append(
                {
                    "case_id": case,
                    "mode": mode,
                    "tool": tool,
                    "runs": [a, b],
                    "factor": factor,
                    "strength": level,
                    "paired": len(common),
                    "gains": gains,
                    "losses": losses,
                }
            )
    return results
