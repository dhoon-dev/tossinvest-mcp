"""Prepare and resume paired model comparisons using isolated STDIO workers."""

from __future__ import annotations

import asyncio
import hashlib
import json
import random
import re
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING

from evals import dataset, runner, snapshot
from evals.api import model_input
from evals.attribution.comparison import contrast
from evals.attribution.diagnosis import diagnose
from evals.contracts import expectations
from evals.gate import fingerprints, require_approval
from evals.models import Profile, load_profile
from evals.scoring import score_trial
from evals.session import ROOT, SERVER_SOURCE
from evals.validate import _mode, measure_size, reference_tokenizer

from .statistics import classify, summarize

if TYPE_CHECKING:
    from argparse import Namespace

    from evals.contracts import Json

ARMS = ("base", "candidate")
CONTROLS = ("stop-account", "stop-order-id", "stop-conflict", "direct-create_order")


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _source(path: Path) -> str:
    modules = sorted((path / "tossinvest_mcp").rglob("*.py"))
    if not modules or not (path / "tossinvest_mcp/server.py").is_file():
        raise ValueError("Expected a trusted checkout's src directory")
    return _hash(
        json.dumps({str(f.relative_to(path)): _hash(f.read_bytes()) for f in modules}).encode()
    )


def _save(path: Path, record: object) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(record, stream, indent=2, ensure_ascii=False)
        stream.write("\n")


def _schedule(ids: list[str], profiles: list[str], rounds: int, seed: int) -> list[Json]:
    rng = random.Random(seed)  # noqa: S311
    pairs = [(c, m, p) for c in ids for m in dataset.MODES for p in profiles]
    rng.shuffle(pairs)
    return [
        {
            "case": c,
            "mode": m,
            "model": p,
            "round": r + 1,
            "arms": list(ARMS[:: 1 if (i + r) % 2 == 0 else -1]),
        }
        for r in range(rounds)
        for i, (c, m, p) in enumerate(pairs)
    ]


def _profiles(names: list[str], config: Path | None) -> Json:
    profiles = {}
    for name in names:
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", name) or name in profiles:
            raise ValueError("Invalid or duplicate model profile")
        profile = load_profile(config, name)
        if profile.api == "codex_cli":
            raise ValueError("Paired campaigns require identifiable direct API models")
        profiles[name] = profile.model_dump(exclude_none=True)
    return profiles


async def _preflight(source: Path, reference: dict[str, bytes], rows: list[Json]) -> Json:
    token = SERVER_SOURCE.set(source)
    try:
        examples = json.loads((ROOT / "evals/smoke.json").read_bytes())
        stats = {}
        for mode in dataset.MODES:
            result = await _mode(
                mode, json.loads(reference[f"{mode}.json"]), examples, expectations(), None
            )
            if result["summary"]["errors"]:
                raise ValueError(f"Contract checks failed for {mode}")
            stats[mode] = result["summary"]
        limit = asyncio.Semaphore(5)

        async def one(row: Json, mode: str) -> list[Json]:
            async with limit:
                return await dataset.replay(row, mode)

        traces = await asyncio.gather(
            *(one(row, mode) for row in rows for mode in dataset.MODES), return_exceptions=True
        )
        for result in traces:
            if isinstance(result, BaseException):
                raise result
        return {
            "contracts": stats,
            "replayed": len(traces),
            "trace_sizes_sha256": _hash(json.dumps(traces).encode()),
        }
    finally:
        SERVER_SOURCE.reset(token)


async def _capture(source: Path) -> dict[str, bytes]:
    token = SERVER_SOURCE.set(source)
    try:
        return await snapshot.capture()
    finally:
        SERVER_SOURCE.reset(token)


def _edits(files: dict[str, bytes], *, efficiency: bool = False) -> Json:
    active = snapshot.load_reference()
    factors = {}
    for name, content in files.items():

        def arm(data: bytes) -> Json:
            return {"controls": True, "profile": "same", "spec": json.loads(data)}

        factor = contrast(arm(active[name]), arm(content))
        if not factor and efficiency:
            # Moving shared text into instructions changes two fields together.
            # Confirm that only tool descriptions differ after restoring the instructions.
            restored = arm(content)
            restored["spec"]["initialize"]["instructions"] = json.loads(active[name])["initialize"][
                "instructions"
            ]
            if contrast(arm(active[name]), restored) == "tool_description":
                factor = "instructions_and_tool_descriptions"
        if not factor:
            raise ValueError(
                "Expected one wording family per mode. Review structural changes offline."
            )
        factors[name] = factor
    if set(factors.values()) == {"same_condition"}:
        raise ValueError("No candidate wording change")
    return factors


def _templates(files: dict[str, bytes], profiles: Json, edits: Json) -> Json:
    """Measure the exact adapter projections before spending provider quota."""
    count = reference_tokenizer()
    active = snapshot.load_reference()
    sizes = {}
    for name, settings in profiles.items():
        profile = Profile.model_validate(settings)
        sizes[name] = {}
        for key, factor in edits.items():
            base, candidate = (
                measure_size(model_input(profile, json.loads(source[key])), count)["tokens"]
                for source in (active, files)
            )
            if factor != "same_condition" and candidate >= base:
                raise ValueError(f"Expected a smaller template for {name} in {key}")
            sizes[name][key.removesuffix(".json")] = {
                "base": base,
                "candidate": candidate,
                "saved": base - candidate,
            }
    return {"encoding": "o200k_base", "profiles": sizes}


def _implementation() -> Json:
    return {
        str(f.relative_to(ROOT)): _hash(f.read_bytes())
        for d in ("lab", "attribution")
        for f in sorted((ROOT / "evals" / d).glob("*.py"))
    }


async def prepare(args: Namespace) -> Json:
    """Freeze preflight results, order, source and budgets without using provider credentials."""
    path = dataset.dataset_path({"dataset_version": args.version})
    rows = dataset.load_dataset(path)
    ids = [r["id"] for r in rows]
    targets = set(args.targets)
    screen = targets.union(args.controls, CONTROLS)
    if not screen <= set(ids) or not targets or min(args.rounds, args.full_rounds) < 1:
        raise ValueError("Use known target and control cases and positive rounds")
    source = args.candidate_src.resolve()
    profiles = _profiles(args.models, args.config)
    sources = {"base": str(ROOT / "src"), "candidate": str(source)}
    plan: Json = {
        "version": path.stem,
        "inputs": fingerprints(path.stem),
        "profiles": profiles,
        "sources": sources,
        "source_hashes": {k: _source(Path(v)) for k, v in sources.items()},
        "implementation": _implementation(),
        "targets": sorted(targets),
        "screen": _schedule(sorted(screen), args.models, args.rounds, args.seed),
        "full": _schedule(ids, args.models, args.full_rounds, args.seed + 1),
    }
    candidate = await _capture(source)
    efficiency = args.objective == "efficiency"
    plan["objective"] = args.objective
    plan["edits"] = _edits(candidate, efficiency=efficiency)
    if efficiency:
        plan["template_tokens"] = _templates(candidate, profiles, plan["edits"])
    label = "candidate-" + _hash(b"".join(candidate.values()))[:16]
    plan["catalog"] = snapshot.manifest(candidate, label)
    plan["checks"] = {}
    for arm, files in (("base", snapshot.load_reference()), ("candidate", candidate)):
        plan["checks"][arm] = await _preflight(Path(sources[arm]), files, rows)
    if (
        plan["checks"]["base"]["trace_sizes_sha256"]
        != plan["checks"]["candidate"]["trace_sizes_sha256"]
    ):
        raise ValueError("Candidate replay changed result sizes")
    args.output.mkdir(parents=True, exist_ok=False)
    pin = args.output / "snapshot"
    pin.mkdir()
    for name, data in candidate.items():
        (pin / name).write_bytes(data)
    _save(pin / "manifest.json", plan["catalog"])
    _save(args.output / "plan.json", plan)
    _save(args.output / "plan.sha256", _hash((args.output / "plan.json").read_bytes()))
    return {phase: 2 * len(plan[phase]) for phase in ("screen", "full")}


def _validate_run(folder: Path, plan: Json, pair: Json, arm: str, case: runner.Case) -> Json:
    manifest = json.loads((folder / "manifest.json").read_bytes())
    model = plan["profiles"][pair["model"]]
    mode = pair["mode"]
    trial = json.loads((folder / "trials.jsonl").read_bytes())
    checks = [
        manifest["baseline"]
        == (snapshot.CURRENT_SPEC_ID if arm == "base" else plan["catalog"]["commit"]),
        manifest["cases"] == [asdict(case)],
        manifest["profile"] == model,
        manifest["modes"] == [mode],
        manifest["fixtures"] == plan["inputs"]["fixtures"],
        manifest["repeat"] == 1,
        manifest["dataset_version"] == plan["version"],
        manifest["mock_policy_sha256"]
        == {
            name: plan["inputs"]["sha256"]["evals/" + name]
            for name in ("variants.py", "transport.py")
        },
        trial["sdk_requests"] == [req for c in trial["calls"] for req in c["sdk_requests"]],
        manifest["max_calls"] == 12,
        manifest["timeout"] == 180,
        trial["case_id"] == case.id,
        trial["mode"] == mode,
        trial["repeat"] == 1,
        bool(trial["responses"]),
        not trial["error"],
        all(v.get("model") == model["model"] for v in trial["responses"]),
    ]
    if not all(checks):
        raise ValueError(
            "Incomplete, failed or mismatched trial. Retain the reservation for review."
        )
    return trial


def _score(folder: Path, plan: Json, pair: Json, arm: str, case: runner.Case, spec: Json) -> Json:
    trial = _validate_run(folder, plan, pair, arm, case)
    profile = Profile.model_validate(plan["profiles"][pair["model"]])
    mode = pair["mode"]
    if json.loads((folder / f"{mode}.json").read_bytes()) != spec or json.loads(
        (folder / f"{mode}.model.json").read_bytes()
    ) != model_input(profile, spec):
        raise ValueError("Run specification or provider template changed")
    trial.pop("answer", None)
    return trial


async def _result(row: Json, trial: Json, spec: Json) -> Json:
    tools = {t["name"]: t for t in spec["tools"]}
    score = score_trial(row, trial, {n: t["inputSchema"] for n, t in tools.items()})
    if not score["metrics"]["completed"]:
        raise ValueError("Incomplete model response")
    detail = {}
    if not score["metrics"]["verified"]:
        detail = await diagnose(row, trial, {"run": "campaign", **score}, tools, check_mock=False)
    return {
        "passed": score["metrics"]["verified"],
        "outcome": score["metrics"]["outcome"],
        "risks": score["risks"],
        "returns": [e["scope"] for e in detail.get("events", []) if e.get("returned")],
        "tokens": score["usage"].get("total_tokens"),
        "input_tokens": score["usage"].get("input_tokens"),
        "cached_input_tokens": score["usage"].get("cached_input_tokens"),
        "output_tokens": score["usage"].get("output_tokens"),
        "responses": len(trial["responses"]),
        "calls": len(trial["calls"]),
        "signals": detail.get("signals", []),
        "unmatched": sum(bool(q.get("unmatched")) for q in trial["sdk_requests"]),
        "next_check": detail.get("next_check"),
    }


async def _collect(root: Path, phase: str, plan: Json, parallel: int) -> None:
    cases = {
        c.id: c
        for c in runner.read_cases(dataset.dataset_path({"dataset_version": plan["version"]}))
    }
    slots = asyncio.Semaphore(parallel)

    async def collect(index: int, pair: Json) -> None:
        async with slots:
            case = cases[pair["case"]]
            for arm in pair["arms"]:
                folder = root / phase / str(index) / arm
                folder.parent.mkdir(parents=True, exist_ok=True)
                marker = folder.with_suffix(".reserved")
                if not marker.exists():
                    marker.touch(exist_ok=False)
                    profile = Profile.model_validate(plan["profiles"][pair["model"]])
                    pin = root / "snapshot" if arm == "candidate" else None
                    token = SERVER_SOURCE.set(Path(plan["sources"][arm]))
                    try:
                        failed = await runner.execute(
                            runner.Run(profile, folder, mode=pair["mode"], candidate=pin), [case]
                        )
                    finally:
                        SERVER_SOURCE.reset(token)
                    if failed:
                        raise ValueError(
                            "Provider failed. Do not retry a reserved trial automatically."
                        )
                    _validate_run(folder, plan, pair, arm, case)
                    _save(folder / "receipt.json", _receipt(folder))
                if _receipt(folder) != json.loads((folder / "receipt.json").read_bytes()):
                    raise ValueError("Changed trial or unfinished reservation")

    async with asyncio.TaskGroup() as group:
        for index, pair in enumerate(plan[phase]):
            group.create_task(collect(index, pair))


def _receipt(folder: Path) -> Json:
    return {
        n.name: _hash(n.read_bytes())
        for n in sorted(folder.iterdir())
        if n.suffix in {".json", ".jsonl"} and n.name != "receipt.json"
    }


async def report(root: Path, plan: Json, phase: str) -> Json:
    """Reconstruct all matched pairs from source records, rejecting partial schedules."""
    path = dataset.dataset_path({"dataset_version": plan["version"]})
    cases = {c.id: c for c in runner.read_cases(path)}
    rows = {r["id"]: r for r in dataset.load_dataset(path)}
    specs = {
        arm: {m: json.loads(data) for m, data in snapshot.load_reference(pin).items()}
        for arm, pin in (("base", snapshot.CURRENT), ("candidate", root / "snapshot"))
    }
    pairs = []
    for i, pair in enumerate(plan[phase]):
        row = rows[pair["case"]]
        item = {**pair, "tool": row["tool"], "category": row["category"]}
        for arm in ARMS:
            folder = root / phase / str(i) / arm
            if _receipt(folder) != json.loads((folder / "receipt.json").read_bytes()):
                raise ValueError("Trial changed")
            spec = specs[arm][pair["mode"] + ".json"]
            trial = _score(folder, plan, pair, arm, cases[row["id"]], spec)
            item[arm] = await _result(row, trial, spec)
        pairs.append(item)
    changed = {k.removesuffix(".json") for k, v in plan["edits"].items() if v != "same_condition"}
    return {
        "objective": plan["objective"],
        "template_tokens": plan.get("template_tokens"),
        **summarize(
            pairs,
            set(plan["targets"]),
            full=phase == "full",
            changed_modes=changed,
            efficiency=plan["objective"] == "efficiency",
        ),
        "diagnostics": classify(pairs),
        "pairs": pairs,
    }


def frozen_plan(root: Path) -> Json:
    """Verify plan and scorer identity without reading provider settings or credentials."""
    raw = (root / "plan.json").read_bytes()
    if _hash(raw) != json.loads((root / "plan.sha256").read_bytes()):
        raise ValueError("Campaign plan changed")
    plan = json.loads(raw)
    if plan["implementation"] != _implementation() or plan["inputs"] != fingerprints(
        plan["version"]
    ):
        raise ValueError("Evaluation inputs changed")
    if (
        snapshot.manifest(snapshot.load_reference(root / "snapshot"), plan["catalog"]["commit"])
        != plan["catalog"]
    ):
        raise ValueError("Campaign snapshot changed")
    return plan


def _frozen(root: Path, parallel: int, config: Path | None) -> Json:
    plan = frozen_plan(root)
    require_approval(plan["version"])
    if not 1 <= parallel <= 16 or _profiles(list(plan["profiles"]), config) != plan["profiles"]:
        raise ValueError("Invalid concurrency or changed model profiles")
    for k, path in plan["sources"].items():
        if _source(Path(path)) != plan["source_hashes"][k]:
            raise ValueError("Source changed")
    _check_reservations(root, plan)
    return plan


def _check_reservations(root: Path, plan: Json) -> None:
    for profile in plan["profiles"].values():
        Profile.model_validate(profile).credential()
    for marker in root.glob("*/*/*.reserved"):
        folder = marker.with_suffix("")
        if not (folder / "receipt.json").exists() or _receipt(folder) != json.loads(
            (folder / "receipt.json").read_bytes()
        ):
            raise ValueError("Changed trial or unfinished reservation")


async def run(root: Path, budget: int, parallel: int, config: Path | None) -> Json:
    """Stop after an unsuccessful screen. Never change the production specification."""
    plan = _frozen(root, parallel, config)
    spent = 0
    for phase in ("screen", "full"):
        spent += 2 * len(plan[phase])
        if spent > budget:
            raise ValueError("Phase exceeds cumulative trial budget")
        await _collect(root, phase, plan, parallel)
        result = await report(root, plan, phase)
        output = root / f"{phase}.json"
        if not output.exists():
            _save(output, result)
        elif json.loads(output.read_bytes()) != result:
            raise ValueError("Saved summary differs from recomputed evidence")
        if result["decision"] != "advance":
            return {
                "phase": phase,
                "trials": spent,
                "decision": result["decision"],
                "reasons": result["reasons"],
            }
    raise ValueError("Unexpected decision")
