"""Report affected cases for both modes, including removed tools and changed inputs."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

from jsonschema import Draft202012Validator

from evals.contracts import equal_json
from evals.dataset import MODES, plan_for
from evals.session import ROOT
from evals.snapshot import load_reference

if TYPE_CHECKING:
    from evals.contracts import Json


def _changed(a: Json, b: Json) -> list[str]:
    return sorted(
        key
        for key in a.keys() | b.keys()
        if key not in a or key not in b or not equal_json(a[key], b[key])
    )


def _refs(row: Json, mode: str) -> set[str]:
    return {
        row["tool"],
        *row.get("distractors", []),
        *(s["name"] for s in plan_for(row, mode)["calls"]),
    }


def _impact(old: Json, new: Json, rows: list[Json], mode: str) -> Json:
    a = {t["name"]: t for t in old["tools"]}
    b = {t["name"]: t for t in new["tools"]}
    if len(a) != len(old["tools"]) or len(b) != len(new["tools"]):
        raise ValueError("Duplicate tool name")
    changed = _changed(a, b)
    properties = {n: t["inputSchema"]["properties"] for n, t in b.items()}
    missing = {(name, key) for name, props in properties.items() for key in props}
    invalid = []
    for row in rows:
        for step in plan_for(row, mode)["calls"]:
            name = step["name"]
            args = step["arguments"]
            missing.difference_update(
                (name, key) for key, value in args.items() if value is not None
            )
            if (
                name not in b
                or args.keys() - properties[name].keys()
                or not Draft202012Validator(b[name]["inputSchema"]).is_valid(args)
            ):
                invalid.append(row["id"])
    global_change = not equal_json(old["initialize"], new["initialize"])
    order_changed = list(a) != list(b)
    return {
        "added": sorted(b.keys() - a.keys()),
        "removed": sorted(a.keys() - b.keys()),
        "changed": {n: _changed(a[n], b[n]) for n in changed if n in a and n in b},
        "inputs": {
            n: _changed(
                a.get(n, {}).get("inputSchema", {}).get("properties", {}), properties.get(n, {})
            )
            for n in changed
        },
        "initialize_changed": global_change,
        "tool_sequence_changed": order_changed,
        "affected": [
            r["id"]
            for r in rows
            if global_change or order_changed or _refs(r, mode).intersection(changed)
        ],
        "directly_affected": [r["id"] for r in rows if _refs(r, mode).intersection(changed)],
        "stale_calls": sorted(set(invalid)),
        "missing_inputs": sorted(f"{n}.{k}" for n, k in missing),
        "missing_cases": {
            tag: sorted(
                b.keys()
                - {r["tool"] for r in rows if tag in r["tags"] and plan_for(r, mode)["calls"]}
            )
            for tag in ("direct", "variant")
        },
    }


def impact(files: dict[str, bytes], rows: list[Json]) -> Json:
    """Compare a candidate capture to the pinned active contract before changing the pin."""
    active = load_reference()
    return {
        mode: _impact(
            json.loads(active[f"{mode}.json"]), json.loads(files[f"{mode}.json"]), rows, mode
        )
        for mode in MODES
    }


def stage_patch(patch: Path, output: Path) -> None:
    """Apply a trusted server wording patch to a fresh source copy only."""
    output.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        shutil.copytree(ROOT / "src", work / "src", ignore=shutil.ignore_patterns("__pycache__"))
        data = patch.read_bytes()
        target = "src/tossinvest_mcp/server.py"

        def apply(flags: list[str]) -> subprocess.CompletedProcess[bytes]:
            command = ["git", "apply", *flags, "-"]
            try:
                return subprocess.run(  # noqa: S603
                    command, cwd=work, input=data, check=True, capture_output=True
                )
            except subprocess.CalledProcessError:
                raise ValueError("Cannot apply candidate patch to this checkout") from None

        stat = apply(["--numstat"])
        if not re.fullmatch(rb"\d+\t\d+\t" + re.escape(target.encode()) + rb"\n", stat.stdout):
            raise ValueError("Expected one server.py patch")
        apply([])
        if (work / target).is_symlink() or not (work / target).is_file():
            raise ValueError("Expected a regular server module")
        shutil.copytree(work / "src", output / "src")
