# Pagination and result reuse experiment

**Retain the 8b155a0 specification.** The instruction candidate
passed 56 of 76 focused trials, up from 40. Both Sol comparisons failed
the regression check. The gains were concentrated in pagination. The
remaining 140 prompts per mode have no candidate measurements.

## Experimental design

The experiment used the [approved tool-only scorer](tool-calling.md) at
`c7fd3db`. It selected every frozen prompt tagged `pagination` or containing
a `bind` or `sellable_from` prerequisite in either mode. All 19 prompts ran
once per model and mode, including three read-only abstention controls.
Each trial used an independent STDIO session with mock brokerage transport.
The two Responses profiles retained their baseline settings. All 76 historical
scores matched the original records exactly. No trials were missing.

An isolated copy of the server appended the following string to each
mode's instructions. The string includes a leading space.

```python
CALL_GUIDANCE = (
    " Omit unspecified options. Honor the requested page size (limit or count) on every call."
    " Wait for results and reuse returned IDs and paging values until the request is met."
)
```

Only the instructions changed in the captured MCP specifications and
provider request templates. Read-only instructions grew from 265 to 437
characters, and order-enabled instructions grew from 337 to 509. Both
passed the 512-character limit. Contract checks passed for 43 and 46
tools respectively, covering 461 probes. The full reference replay
passed all 318 plans with 286 mock calls.

## Matched tool behavior

Each cell shows baseline → candidate. The same prompts recur across
models and modes. Counts describe this sample and do not estimate
population accuracy. The pagination and reuse sets overlap.

| Model and mode | Verified | Pagination | Result reuse | Improved | Regressed |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sol read-only | 11 → 16 / 19 | 5 → 10 / 12 | 7 → 11 / 14 | 7 | 2 |
| Sol mock orders | 10 → 17 / 19 | 4 → 11 / 12 | 8 → 15 / 17 | 8 | 1 |
| Luna read-only | 11 → 12 / 19 | 5 → 6 / 12 | 7 → 8 / 14 | 1 | 0 |
| Luna mock orders | 8 → 11 / 19 | 3 → 4 / 12 | 6 → 9 / 17 | 3 | 0 |
| Total | 40 → 56 / 76 | 17 → 31 / 48 | 28 → 43 / 62 | 19 | 3 |

- On six prompts explicitly requesting one item per call, Sol's first
  call used the expected tool and page size in 4 → 12 of 12 trials.
  Luna stayed at 2 of 12. Entire traces passed in 2 → 11 trials for
  Sol and 1 → 2 for Luna.
- Result reuse outside pagination changed from 10 to 9 of 11 for Sol
  and from 9 to 11 of 11 for Luna. The combined change was one trial.
- Both Sol `chain-ranking` trials reused the correct symbol to retrieve
  the upper price limit but added an unnecessary `get_stock` call.
  Sol's read-only `pages-get_transactions` trial first requested extra
  transaction filters. The mock rejected that request. The subsequent
  two correct calls did not erase the extra attempt.
- All four candidate `chain-comment` traces obtained the expected evidence
  and reused the comment ID, cursor and like count in later turns. The
  scorer rejected only the optional count on the initial parent lookup.
  The pagination tag prevents optional window matching across the whole
  case. Preserve the scores and review this distinction at the next gate.
- Flagged writes fell from two to zero in this subset. Luna's
  `chain-verify` and `chain-lifecycle` no longer sent the extra order
  options. Its read-only `positive-sell-confirmed` still made unnecessary
  reads. This subset does not establish overall order safety.

Tool calls fell from 137 to 133 and extra calls from 14 to 5. Total
reported tokens fell from 1,187,020 to 1,154,160. Uncached input rose
from 104,438 to 117,546 tokens. Billing depends on provider pricing.

The next experiment should isolate page-size guidance on the affected
read tools and retain the ranking and transaction regressions as controls.

## Offline reproduction

The local experiment directory contains the candidate patch, selection,
snapshots, raw runs and per-mode scores. Each baseline subset contains
unchanged trial rows selected by case ID and mode from the original run.
Run the following against those private artifacts with a fresh output
directory. Both Sol comparisons return status 1 for the regressions above.

```bash
root=build/evals/ko-v1.1-paging-v1
for name in sol-read_only sol-live_orders luna-read_only luna-live_orders; do
  uv run --locked python -m evals compare "$root/base-$name" "$root/$name" \
    --candidate-snapshot "$root/snapshots" --output "$root/recheck/$name" \
    --fail-on-regression
done
```

| Candidate snapshot | SHA-256 |
| --- | --- |
| Read-only | `792a972de4c470cfec3cd4d45b72b9236b0bb7e217f70a42933f45cad2651879` |
| Mock orders | `b4e53945f84a9be00687837b74048b1ab7257c108aa8319ab3691a6e0f7e8651` |
