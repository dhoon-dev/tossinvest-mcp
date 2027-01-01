"""Plan isolated reruns for known mock gaps and combine complete, preselected cohorts."""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
import time
from copy import deepcopy
from dataclasses import asdict
from typing import TYPE_CHECKING

import httpx

from .analysis import analyze
from .contracts import WRITES
from .dataset import MODES, dataset_path, load_dataset, plan_for, replay
from .gate import require_approval
from .runner import Run, _dump, _specs, _trial, read_cases
from .scoring import _arguments, _diff
from .variants import WINDOWS, flexible_field

if TYPE_CHECKING:
    from pathlib import Path

    from .contracts import Json
    from .models import Profile


def _key(trial: Json) -> tuple[str, str, int]:
    return trial["mode"], trial["case_id"], trial["repeat"]


def _records(directory: Path) -> list[Json]:
    return [json.loads(line) for line in (directory / "trials.jsonl").read_bytes().splitlines()]


def _candidate(row: Json, trial: Json, schemas: Json) -> Json | None:
    """Consider only a rejected first read with one reviewed optional field."""
    plan = plan_for(row, trial["mode"])
    if not plan["calls"] or not trial["calls"] or trial["error"]:
        return None
    if any(c["name"] in WRITES for c in [*plan["calls"], *trial["calls"]]) or any(
        r.get("method") == "POST" for r in trial["sdk_requests"]
    ):
        return None
    step, call = plan["calls"][0], trial["calls"][0]
    args = _arguments(call) or {}
    if (
        step["name"] == "list_stocks"
        and step["arguments"].get("market") == "KOSPI"
        and "status" not in step["arguments"]
        and args.get("status") == "ACTIVE"
    ):
        field = "status"
    elif step["name"] in WINDOWS:
        field = flexible_field(row, step, args)
    else:
        return None
    if (
        call["name"] != step["name"]
        or not field
        or _diff(step, call, schemas[call["name"]]) != [field]
        or not (call.get("result") or {}).get("isError")
        or not any(req.get("unmatched") for req in call.get("sdk_requests", []))
    ):
        return None
    candidate = deepcopy(row)
    plan_for(candidate, trial["mode"])["calls"][0]["arguments"] = args
    return candidate


def _provenance(directory: Path) -> Json:
    return {
        file: hashlib.sha256((directory / file).read_bytes()).hexdigest()
        for file in ("manifest.json", "trials.jsonl")
    }


def _save(path: Path, data: Json) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _eligible(
    source: Path, manifest: Json, records: list[Json]
) -> dict[tuple[str, str, int], Json]:
    rows = {r["id"]: r for r in load_dataset(dataset_path(manifest))}
    schemas = {
        t["name"]: t["inputSchema"]
        for mode in manifest["modes"]
        for t in json.loads((source / f"{mode}.json").read_bytes())["tools"]
    }
    return {_key(t): row for t in records if (row := _candidate(rows[t["case_id"]], t, schemas))}


async def plan_rerun(source: Path, output: Path) -> None:
    """Require actual fixture replay with all reference evidence before scheduling a trial."""
    report, _ = analyze([source])
    manifest = json.loads((source / "manifest.json").read_bytes())
    if manifest["repeat"] != 1 or report["runs"]["R1"]["missing"]:
        raise ValueError("Recheck requires a complete run with a single repetition")
    limit = asyncio.Semaphore(4)

    async def check(row: Json, mode: str) -> tuple[str, str]:
        async with limit:
            await replay(row, mode)
        return mode, row["id"]

    candidates = _eligible(source, manifest, _records(source))
    selected = await asyncio.gather(*(check(row, k[0]) for k, row in candidates.items()))
    _write_plan(source, output, selected)


def _write_plan(source: Path, output: Path, selected: list[tuple[str, str]]) -> None:
    version = dataset_path(json.loads((source / "manifest.json").read_bytes()))
    lines = version.read_text(encoding="utf-8").splitlines()
    output.mkdir(parents=True, exist_ok=False)
    for mode in MODES:
        subset = [line for line in lines if (mode, json.loads(line)["id"]) in selected]
        if subset:
            (output / f"{mode}.jsonl").write_text("\n".join(subset) + "\n", encoding="utf-8")
    _save(output / "plan.json", {"source": _provenance(source), "selected": sorted(selected)})


TRANSIENT = {"http_502", "http_503", "http_504", "http_429", "transport_error", "timeout"}


def _can_retry(trial: Json, *, auth_restored: bool = False) -> bool:
    return (
        (trial["error"] in TRANSIENT or (auth_restored and trial["error"] == "http_401"))
        and not any(c["name"] in WRITES for c in trial["calls"])
        and not any(r.get("method") == "POST" for r in trial["sdk_requests"])
    )


def _replacements(
    source: Path, selected: set[tuple[str, str, int]], reruns: Path
) -> tuple[dict, Json]:
    attempts = {}
    provenance: Json = {}
    original = json.loads((source / "manifest.json").read_bytes())
    for mode in sorted({k[0] for k in selected}):
        directory = reruns / mode
        report, _ = analyze([directory])
        info = report["runs"]["R1"]
        manifest = json.loads((directory / "manifest.json").read_bytes())
        if (
            info["missing"]
            or manifest["modes"] != [mode]
            or dataset_path(manifest) != dataset_path(original)
            or any(
                manifest[k] != original[k] for k in ("profile", "max_calls", "timeout", "repeat")
            )
        ):
            raise ValueError("Incomplete rerun or incompatible settings")
        for suffix in (".json", ".model.json"):
            path = source / (mode + suffix)
            if path.exists() and json.loads(path.read_bytes()) != json.loads(
                (directory / path.name).read_bytes()
            ):
                raise ValueError("Rerun specification or provider template mismatch")
        provenance[mode] = {**_provenance(directory), "mock_policy": manifest["mock_policy_sha256"]}
        attempts.update({_key(t): t for t in _records(directory)})
    if attempts.keys() != selected:
        raise ValueError("Rerun set differs from plan")
    history = reruns / "network-retries.jsonl"
    if history.exists():
        data = history.read_bytes()
        provenance["retry_sha256"] = hashlib.sha256(data).hexdigest()
        for line in data.splitlines():
            trial = json.loads(line)
            key = _key(trial)
            previous = attempts.get(key)
            if (
                not previous
                or type(trial["repeat"]) is not int
                or not _can_retry(previous, auth_restored=trial.get("auth_restored") is True)
            ):
                raise ValueError("Unscheduled retry or attempt to replace a non-retryable result")
            attempts[key] = trial
    return attempts, provenance


def _inputs(source: Path, plan: Path, reruns: Path) -> tuple[Json, list[Json], dict]:
    report, _ = analyze([source])
    selection = json.loads((plan / "plan.json").read_bytes())
    records = _records(source)
    manifest = json.loads((source / "manifest.json").read_bytes())
    if (
        selection["source"] != _provenance(source)
        or manifest["repeat"] != 1
        or report["runs"]["R1"]["missing"]
    ):
        raise ValueError("Changed or incomplete source")
    selected = set(_eligible(source, manifest, records))
    if not selected or selection["selected"] != sorted([m, c] for m, c, _ in selected):
        raise ValueError("Plan does not match eligible mock failures")
    replacements, provenance = _replacements(source, selected, reruns)
    manifest["recheck"] = {**selection, "reruns": provenance}
    return manifest, records, replacements


def combine(source: Path, plan: Path, reruns: Path, output: Path) -> None:
    """Keep the first non-transient outcome for every planned case, including failures."""
    manifest, records, replacements = _inputs(source, plan, reruns)
    pending = sorted(key for key, t in replacements.items() if _can_retry(t, auth_restored=True))
    output.mkdir(parents=True, exist_ok=False)
    for mode in manifest["modes"]:
        for suffix in (".json", ".model.json"):
            path = source / (mode + suffix)
            if path.exists():
                (output / path.name).write_bytes(path.read_bytes())
    manifest["recheck"]["pending"] = pending
    _save(output / "manifest.json", manifest)
    with (output / "trials.jsonl").open("x", encoding="utf-8") as stream:
        for record in records:
            trial = replacements.get(_key(record), record)
            stream.write(json.dumps(trial, ensure_ascii=False, allow_nan=False) + "\n")


async def retry_pending(
    source: Path,
    plan: Path,
    reruns: Path,
    profile: Profile,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    auth_restored: bool = False,
) -> int:
    """Resume failed read trials only, stopping on the first provider error."""
    manifest, _, attempts = _inputs(source, plan, reruns)
    if profile.model_dump(exclude_none=True) != manifest["profile"] or profile.api == "codex_cli":
        raise ValueError("Select the original API profile")
    if not isinstance(transport, httpx.MockTransport):
        require_approval(dataset_path(manifest).stem)
    cases = {c.id: c for c in read_cases(dataset_path(manifest))}
    key = profile.credential()
    for mode in MODES:
        jobs = [
            cases[cid]
            for (m, cid, _), t in attempts.items()
            if m == mode and _can_retry(t, auth_restored=auth_restored)
        ]
        if not jobs:
            continue
        run = Run(
            profile,
            reruns / mode,
            mode=mode,
            timeout=manifest["timeout"],
            max_calls=manifest["max_calls"],
        )
        spec = (await _specs(run))[mode]
        for case in jobs:
            start = time.monotonic()
            trial = await _trial(run, case, mode, spec, key, transport)
            record = {
                "case_id": case.id,
                "mode": mode,
                "repeat": 1,
                "elapsed_ms": round((time.monotonic() - start) * 1000),
                **asdict(trial),
            }
            if attempts[mode, case.id, 1]["error"] == "http_401":
                record["auth_restored"] = True
            with (reruns / "network-retries.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(_dump(record, key) + "\n")
            sys.stderr.write(f"{mode} {case.id}: {trial.error or 'completed'}\n")
            if trial.error:
                return 1
    return 0
