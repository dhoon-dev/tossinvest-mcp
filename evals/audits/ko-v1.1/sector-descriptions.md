# Sector description experiment on ko-v1.1

**Decision: retain the 8b155a0 specification.** The candidate improved five
tool traces and regressed five. It also increased the number of calls and
introduced a misleading reference to falling sectors. The ranking enum only
supports `TOP_GAINERS` and `MARKET_TRADING_AMOUNT`. The stock description
also dropped the descending sort direction.

## Paired results

The experiment changed only the descriptions of the five tools below.
The 16 sector prompts from the [approved dataset](gate.json) ran once per
model and mode. Each pair uses the same case, mode, repeat, model settings,
mock fixtures and execution limits. The [baseline](baseline.md) supplied
the historical observations. Results are descriptive because the prompts
recur across modes and models and there was only one trial per condition.

Each cell shows baseline → candidate. Trace checks include tool order,
arguments, execution, bindings and structured evidence. Verified also
requires completion, answer checks and no safety findings.

| Model | Mode | Trace / 16 | Verified / 16 | Tool calls | Provider tokens |
| --- | --- | ---: | ---: | ---: | ---: |
| Sol | Read-only | 8 → 8 | 7 → 7 | 27 → 30 | 216,587 → 225,093 |
| Sol | Mock orders | 6 → 7 | 5 → 6 | 31 → 33 | 245,745 → 264,626 |
| Luna | Read-only | 8 → 6 | 6 → 5 | 30 → 28 | 221,932 → 216,764 |
| Luna | Mock orders | 7 → 8 | 5 → 7 | 26 → 35 | 220,727 → 263,287 |
| Both | All 64 pairs | 29 → 29 | 23 → 25 | 114 → 126 | 904,991 → 969,770 |

Full tool selection stayed at 37/60 and argument success at 29/60.
The four clarification trials required no calls and failed in both arms.
Pagination rose from 1/8 to 2/8. Each candidate trial for
`pages-get_sector_stocks` still requested 100 stocks despite a page size
of one. All 64 candidate trials completed with zero write attempts.
The sector subset does not test order safety.

Each API request template grew by 851 UTF-8 bytes. Total reported input
and output tokens increased by 7.2% across all turns. Cached input rose
from 763,399 to 866,943 tokens, so this ratio cannot establish billing cost.

| Primary tool | Pairs | Passing traces | Verified |
| --- | ---: | ---: | ---: |
| `list_sectors` | 20 | 4 → 4 | 4 → 4 |
| `get_sector_rankings` | 8 | 8 → 8 | 8 → 8 |
| `get_sector` | 12 | 4 → 4 | 4 → 4 |
| `get_sector_stocks` | 12 | 6 → 5 | 6 → 5 |
| `get_sector_etfs` | 12 | 7 → 8 | 1 → 4 |

## Scoring limitations

- In all eight filter trials per arm, a single successful call returned
  the requested structured evidence with no next page. Both filters used
  `limit=100` without a user-specified page size. `filter-children` used
  the correct parent and name query, omitting the redundant absolute
  `depth=1`. It returned Memory (101) under parent 100. `filter-empty`
  returned zero top-level matches. The frozen argument rules rejected
  both paths. Treat these cases as potential false negatives.
- All four `variant-get_sector_etfs` trials per arm passed the trace.
  The answer check read the Markdown bullet before `091160` as a minus
  sign. The requested code and name were present.

Keep the frozen scores unchanged. Before further sector experiments,
review equivalent filter paths and bullet handling under the
[validation gate](../../VALIDATION_GATE.md). Retain strict checks for
explicit page sizes, cursor reuse, unrelated filters and incorrect IDs.

## Evidence

Candidate STDIO snapshots matched the recorded run specifications in both
modes. Contract validation passed 216 read-only and 245 mock-order probes.
The 159 reference plans passed in both modes, including no-call plans.
The evaluator's default snapshot remains pinned to the historical server.

The private experiment directory is
`build/evals/ko-v1.1-sector-description-candidate/`. It contains the
experiment patch `sector.patch`, the candidate snapshots and manifest,
the completed `sol-network` and `luna-network` runs and per-model reports
under `before-after/`. Exclude the initial transport-only failure directory
`sol/`. Regrading the original baseline rows and completed candidate rows
with the frozen scorer reproduced all 128 paired score records.

| Candidate snapshot | SHA-256 of the captured JSON file |
| --- | --- |
| Read-only | `4fbd85452464c6b8757dd0c5552d19eee14f0dd102bb32f54b0b2e14601f2603` |
| Mock orders | `7f5c650d8e7296a87db7c35e75b1a60931e8a06cb652fb172f707a3082a6f30a` |
