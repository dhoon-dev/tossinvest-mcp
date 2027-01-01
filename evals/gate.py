"""Verify the selected review and input hashes before spending provider quota."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .snapshot import (
    BASELINE,
    BASELINE_COMMIT,
    COMPACT_GUIDANCE,
    CURRENT,
    CURRENT_SPEC_ID,
    ORDER_GUIDANCE,
)
from .transport import V11, V12, V13, fixture_hashes

ROOT = Path(__file__).parent
REVIEW = ROOT / "audits" / V11
DECISION = REVIEW / "gate.json"
DECISION_V12 = ROOT / "audits" / V12 / "gate.json"


def fingerprints(version: str = V11) -> dict[str, object]:
    """Identify the dataset, scorer, mock, audit and pinned server used in review."""
    if version not in (V11, V12, V13):
        raise ValueError("Unrecognized dataset version")
    files = [
        ROOT.parent / "uv.lock",
        ROOT / "datasets" / f"{version}.jsonl",
        ROOT / "datasets" / "ko-v1-checks.json",
        ROOT / "datasets" / f"{V11}-checks.json",
        ROOT / "audits" / version / "report.md",
        *sorted(BASELINE.glob("*.json")),
        *sorted(ORDER_GUIDANCE.glob("*.json")),
        *sorted(COMPACT_GUIDANCE.glob("*.json")),
        *sorted(CURRENT.glob("*.json")),
        *sorted(ROOT.glob("*.py")),
    ]
    return {
        "commit": BASELINE_COMMIT,
        "active_spec": CURRENT_SPEC_ID,
        "fixtures": fixture_hashes(version),
        "sha256": {
            str(p.relative_to(ROOT.parent)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in files
        },
    }


def require_approval(version: str) -> None:
    """Historical v1 runs keep their policy. Later versions need separate reviews."""
    if version == "ko-v1":
        return
    path = {V11: DECISION, V12: DECISION_V12, V13: ROOT / "audits" / V13 / "gate.json"}.get(version)
    if path is None:
        raise ValueError("Unrecognized dataset version")
    if not path.is_file():
        raise ValueError(f"{version} requires a matching approved validation gate")
    decision = json.loads(path.read_bytes())
    if (
        decision.get("version") != version
        or decision.get("status") != "pass"
        or decision.get("human_adjudication") != "approved"
        or decision.get("inputs") != fingerprints(version)
    ):
        raise ValueError(f"{version} requires a matching approved validation gate")
