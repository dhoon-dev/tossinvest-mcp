"""Verify the reviewed ko-v1.1 inputs before spending provider quota."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .snapshot import BASELINE, BASELINE_COMMIT
from .transport import V11, fixture_hashes

ROOT = Path(__file__).parent
REVIEW = ROOT / "audits" / V11
DECISION = REVIEW / "gate.json"


def fingerprints() -> dict[str, object]:
    """Identify the dataset, scorer, mock, audit and pinned server used in review."""
    files = [
        ROOT.parent / "uv.lock",
        ROOT / "datasets" / f"{V11}.jsonl",
        ROOT / "datasets" / "ko-v1-checks.json",
        ROOT / "datasets" / f"{V11}-checks.json",
        REVIEW / "report.md",
        *sorted(BASELINE.glob("*.json")),
        *sorted(ROOT.glob("*.py")),
    ]
    return {
        "commit": BASELINE_COMMIT,
        "fixtures": fixture_hashes(V11),
        "sha256": {
            str(p.relative_to(ROOT.parent)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in files
        },
    }


def require_approval(version: str) -> None:
    """Historical v1 runs keep their existing policy. New v1.1 runs require review."""
    if version == "ko-v1":
        return
    decision = json.loads(DECISION.read_bytes())
    if (
        version != V11
        or decision.get("version") != version
        or decision.get("status") != "pass"
        or decision.get("human_adjudication") != "approved"
        or decision.get("inputs") != fingerprints()
    ):
        raise ValueError(f"{version} requires a matching approved validation gate")
