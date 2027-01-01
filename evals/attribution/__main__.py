"""Investigate format 5 failures using saved trials and optional offline read checks."""

import argparse
import asyncio
import sys
from pathlib import Path

from .report import attribute, save


def main() -> None:
    """Keep diagnostics separate from the approved scoring commands."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+", help="Raw dataset run directories")
    parser.add_argument("--candidate-snapshot", type=Path)
    parser.add_argument("--check-mock", action="store_true", help="Replay eligible reads offline")
    parser.add_argument("--output", type=Path, required=True, help="New report directory")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a new attribution directory")
    try:
        report, failures = asyncio.run(
            attribute(args.runs, candidate=args.candidate_snapshot, check_mock=args.check_mock)
        )
        save(args.output, report, failures)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    sys.stderr.write(f"{len(failures)} failed trials. See {args.output}/report.md\n")


if __name__ == "__main__":
    main()
