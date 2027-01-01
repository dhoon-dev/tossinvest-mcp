"""Compare two complete, single-round audit exports under the same catalog."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

type Key = tuple[str, str]
type Row = dict[str, str]
STATUS = {"00": "repeated", "01": "recovered", "10": "new", "11": "passed"}
DETAILS = (
    "passed",
    "outcome",
    "constraints",
    "no_call",
    "risks",
    "scope_returns",
    "fields",
    "misses",
    "tools",
)


def _read(directory: Path, arm: str, mode: str) -> tuple[str, dict[Key, Row]]:
    design = json.loads((directory / "design.json").read_bytes())
    try:
        plan = design["phases"]["full"]
        cases = plan["cases"]
        digest = design["arms"][arm]["catalog"][f"{mode}.json"]
    except KeyError as exc:
        raise ValueError("Missing full comparison or catalog") from exc
    if not cases or len(cases) != len(set(cases)) or plan["rounds"] != 1:
        raise ValueError("Expected one full round with unique case IDs")
    rows = {}
    with (directory / "trials.csv").open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            if (row["phase"], row["arm"], row["mode"]) != ("full", arm, mode):
                continue
            key = row["model"], row["case"]
            if key in rows or row["rep"] != "1" or row["passed"] not in {"0", "1"}:
                raise ValueError("Duplicate or invalid full trial")
            rows[key] = row
    if set(rows) != {(model, case) for model in ("sol", "luna") for case in cases}:
        raise ValueError("Incomplete full comparison")
    return digest, rows


def compare(first: Path, first_arm: str, second: Path, second_arm: str, mode: str) -> list[Row]:
    """Report recurrence of failed verdicts separately from changes in call evidence."""
    if first.resolve() == second.resolve() or first.resolve().parent != second.resolve().parent:
        raise ValueError("Use two different audits within one dataset version")
    digest, left = _read(first, first_arm, mode)
    other, right = _read(second, second_arm, mode)
    if not digest or digest != other or left.keys() != right.keys():
        raise ValueError("Catalog or trial keys differ")
    result = []
    for key, before in sorted(left.items()):
        after = right[key]
        if any(before[k] != after[k] for k in ("target", "category", "group", "template")):
            raise ValueError("Trial metadata differs")
        entry = {k: before[k] for k in ("mode", "model", "case", "category", "target", "group")}
        entry["status"] = STATUS[before["passed"] + after["passed"]]
        for label, row in (("first", before), ("second", after)):
            entry.update({f"{label}_{field}": row[field] for field in DETAILS})
        result.append(entry)
    return result


def main() -> None:
    """Write a new comparison CSV without starting the provider."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("first_arm")
    parser.add_argument("second", type=Path)
    parser.add_argument("second_arm")
    parser.add_argument("--mode", choices=("live_orders", "read_only"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        rows = compare(args.first, args.first_arm, args.second, args.second_arm, args.mode)
        with args.output.open("x", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    sys.stderr.write(f"{dict(Counter(r['status'] for r in rows))}\n")


if __name__ == "__main__":
    main()
