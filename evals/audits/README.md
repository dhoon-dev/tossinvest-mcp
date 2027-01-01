# Evaluation evidence index

Use the [maintenance guide](../MAINTENANCE.md) for new work. This directory
keeps reviewed decisions, original comparisons, failure evidence and the
inputs needed to verify a reported aggregate. Experimental patches remain
outside the production package.

## Start with the question

| Question | Evidence |
| --- | --- |
| What changed in the current catalog? | [SDK 1.4.0 review](sdk-1.4.0.md) and [active snapshot](../snapshots/candidate-2f556047f6b7ed28/manifest.json) |
| How did Sol and Luna perform on the compact catalog? | [Adopted guidance and safety findings](ko-v1.3/efficiency/README.md) and [original ko-v1.3 baseline](ko-v1.3/baseline.md) |
| Can shorter descriptions save tokens safely? | [ko-v1.3 paired comparisons](ko-v1.3/efficiency/README.md) and [reproduction steps](ko-v1.3/efficiency/method.md) |
| What changed in the latest Korean suite? | [Input coverage and safety review](ko-v1.3/report.md) and [decision](ko-v1.3/gate.json) |
| Which suite is used for provider campaigns? | [Current ko-v1.3 decision](ko-v1.3/gate.json) and [prior ko-v1.2 decision](ko-v1.2/gate.json) |
| What did the original catalog score? | [Frozen ko-v1.1 baseline](ko-v1.1/baseline.md) and [verified outcome rules](ko-v1.1/report.md) |
| What justified changing order guidance? | [Order comparisons](ko-v1.2/order-cycles-v5/README.md) and [modification risk](ko-v1.2/modify-regression-v5/README.md) |
| Which failures recurred on the order guidance catalog? | [Matched failures](ko-v1.2/recurrence-v5/README.md) and [paired read regressions](ko-v1.2/read-cycles-v5/README.md) |
| Did field wording improve page handling? | [Seven phases](ko-v1.2/paging-v5/README.md), [fixture gaps](ko-v1.2/paging-v5/diagnosis.md) and [reproduction](ko-v1.2/paging-v5/reproduce.md) |
| Where are the description references? | [Research notes](../tool-description-research.md) and [46-tool review](ko-v1.1/catalog-v5/README.md) |

The historical CSVs are redacted observations or summaries. Some contain
multiple profiles, rounds and reused controls. Do not add their totals
together. Estimate a change within a phase using the matching case, mode,
profile and repetition. Earlier answer-based analyses have historical
value only. Use the format 5 tool verdict for new work.

## Revision map

Use the **Checkout** column in a full clone of `main`. Each checkout has
the same Git tree as its historical checkpoint, including the dependency
lock. Reports and manifests retain their original identifiers, which may
only resolve in local backups. Use Python 3.12 for these historical runs.

| Original group end | Historical checkpoint | Checkout | Scope |
| --- | --- | --- | --- |
| `8b155a0` | `8b155a0` | `b00d1e9` | Original 46-tool catalog |
| `21d3cee` | `cf34e84` | `556327b` | Evaluation framework and format 5 baseline |
| `3fb884c` | `8c29546` | `8a21967` | Order input protection |
| `b3933d5` | `cbe4b78` | `38db885` | Failure attribution and catalog audit |
| `c51f0aa` | `b79470b` | `47d4e8d` | Strict account overrides |
| `c89fed4` | `a6a3c5a` | `cbb99ef` | Order comparisons and ko-v1.2 |
| `8831910` | `67bcec0` | `5e3b92c` | Approved order guidance |
| `8ae8764` | `96ea043` | `401edc6` | Recurrence and paging reports |
| `233a47c` | `233a47c` | `5534f07` | ko-v1.3 efficiency comparison control |

The server source stayed identical from `c51f0aa` through `c89fed4`,
and from `8831910` through `8ae8764`. For example, use `401edc6` to
reproduce the paging server formerly labeled `548ccb3`. Snapshot
digests remain the authority for what the provider received.

For the adopted [compact guidance](ko-v1.3/efficiency/README.md), use
checkout `72e8444` with Python 3.12. Run the [SDK 1.4.0 checks](sdk-1.4.0.md)
on `main` with Python 3.13 or newer.

## Local retention

The original workstation retains a local backup branch named
`backup/pre-eval-cleanup-8ae8764`. Private raw records are excluded
from Git. Historical paths in earlier methods describe the layout
inside the optional local archive `build/archive/evaluations-8ae8764.tar.gz`.
Check its companion SHA-256 file from the repository root. Extract only
the required run into a fresh private directory, preserving its relative
paths. Never upload the archive or replay old launch scripts. Regenerable
scratch files, caches, test probes and working copies are unnecessary
for public verification. Keep files pinned by `local_artifacts_sha256`
available on the original workstation. CI checks the tracked gate inputs.
