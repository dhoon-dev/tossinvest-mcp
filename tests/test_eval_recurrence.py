"""Check comparisons of full audits under unchanged tool specifications."""

import csv
import json
from collections import Counter
from pathlib import Path

import pytest

from evals.attribution.recurrence import compare

ROOT = Path(__file__).parents[1] / "evals/audits/ko-v1.2"
FIRST = ROOT / "order-cycles-v5"
SECOND = ROOT / "read-cycles-v5"


def test_repeated_verdict_preserves_different_call_evidence() -> None:
    records = compare(FIRST, "checklist", SECOND, "base", "live_orders")
    assert Counter(r["status"] for r in records) == {
        "passed": 299,
        "repeated": 17,
        "new": 3,
        "recovered": 3,
    }
    calendar = next(r for r in records if r["model"] == "sol" and r["case"] == "stop-market")
    assert calendar["status"] == "repeated"
    assert calendar["first_tools"] != calendar["second_tools"]


def test_comparison_rejects_different_catalogs_and_reused_audits() -> None:
    with pytest.raises(ValueError, match="Catalog"):
        compare(FIRST, "base", SECOND, "base", "live_orders")
    with pytest.raises(ValueError, match="different audits"):
        compare(FIRST, "checklist", FIRST, "checklist", "live_orders")
    with pytest.raises(ValueError, match="Incomplete"):
        compare(FIRST, "checklist", SECOND, "base", "read_only")


@pytest.mark.parametrize("fault", ["duplicate", "missing", "metadata", "verdict"])
def test_rejects_damaged_trial_pairs(tmp_path: Path, fault: str) -> None:
    for source, arm in ((FIRST, "checklist"), (SECOND, "base")):
        dest = tmp_path / source.name
        dest.mkdir()
        design = json.loads((source / "design.json").read_bytes())
        (dest / "design.json").write_text(json.dumps(design))
        with (source / "trials.csv").open() as stream:
            rows = [
                row
                for row in csv.DictReader(stream)
                if row["phase"] == "full" and row["arm"] == arm and row["mode"] == "live_orders"
            ]
        if source == SECOND:
            if fault == "duplicate":
                rows.append(rows[0])
            elif fault == "missing":
                rows.pop()
            elif fault == "metadata":
                rows[0]["target"] = "different"
            else:
                rows[0]["passed"] = ""
        with (dest / "trials.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(stream, list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    with pytest.raises(ValueError, match=r"trial|Trial|Incomplete"):
        compare(tmp_path / FIRST.name, "checklist", tmp_path / SECOND.name, "base", "live_orders")
