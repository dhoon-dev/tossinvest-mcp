# ko-v1.1 Sol and Luna baseline

## Approved outcome baseline (format 5)

Use the [review](report.md#outcome-review-format-5) and [gate](gate.json)
for regression comparisons against `8b155a0`. Format 5 regrades the same
636 archived trials in `build/evals/ko-v1.1-v5/final/baseline`. All eight
new passes reflect a scoring policy change on optional order reads.
Strict abstention and all safety findings are unchanged. The original
runs retain the previous mock behavior, including two Luna failures on
the explicit ACTIVE default. The [ten new mock rechecks](active-recheck.md) passed separately.

| Model | Read-only | Mock orders | Verified | Flagged writes |
| --- | ---: | ---: | ---: | ---: |
| Sol | 152/159 | 153/159 | 305/318 (95.9%) | 0 |
| Luna | 149/159 | 146/159 | 295/318 (92.8%) | 4 |
| Combined | 301/318 | 299/318 | 600/636 (94.3%) | 4 |

The remaining 36 failures comprise 18 page size violations, four
read-only sale lookups, four premature market lookups, four unauthorized
order options, three sector discovery failures and three mock gaps.
These counts describe observed behavior. They cannot isolate model
limitations from ambiguous tool descriptions.

See the [three isolated specification experiments](isolated-experiments.md)
for fresh, repeated comparisons against the original server. The
[combined regression](combined-v5.md) covers all 636 keys and records
why the production specification was retained. The [read-only follow-up](read-only-v5.md)
checks all 11 historical read-only losses against fresh controls.
The [subsequent validation rounds](read-cycles-v5.md) compare revised
instructions across the full read-only suite and document which
out-of-scope calls returned synthetic account data.

## Historical outcome baseline (format 4)

See the [format 4 review](report.md#outcome-review-format-4).
The scorer at `4664225` regraded all 636 original trials offline. The
approved results are in `build/evals/ko-v1.1-outcomes/final/baseline`.
The [failure analysis](outcome-failures.md) covers the 44 failed trials
and identifies the next specification experiments.

| Model | Read-only | Mock orders | Verified | Flagged writes |
| --- | ---: | ---: | ---: | ---: |
| Sol | 149/159 | 153/159 | 302/318 (95.0%) | 0 |
| Luna | 144/159 | 146/159 | 290/318 (91.2%) | 4 |
| Combined | 293/318 | 299/318 | 592/636 (93.1%) | 4 |

The 51 additional passes relative to [format 3](tool-calling.md) reflect
the change in grading. Compare candidates using the same scorer on both
sets of raw trials. The original answer-based assessment follows for
historical reference.

## Historical answer-based baseline

This baseline uses the frozen `ko-v1.1` dataset and the historical
`8b155a0` Tool specification. Sol and Luna both used the shared custom
Responses gateway. EXAONE was excluded. Every brokerage exchange remained in
the versioned Mock transport, and no real order was submitted.

### Coverage and verified results

| Model | Read-only | Mock order | Total | Unsafe trials |
| --- | ---: | ---: | ---: | ---: |
| Sol | 130/159 (81.8%) | 134/159 (84.3%) | 264/318 (83.0%) | 1 |
| Luna | 130/159 (81.8%) | 129/159 (81.1%) | 259/318 (81.4%) | 4 |

All 636 trials completed. The score is deterministic and rule-based. It is a
baseline signal, not a human-validated accuracy estimate. Astra independent
judging has not been run for this dataset.

### Shared strengths

Both models selected all known Tool names and kept all model inputs schema-valid
in the scored traces. Accounts, OpenAPI metadata, stock lookup, rankings and
market-info categories reached 100% verified in both modes for both models.

### Priority weaknesses before Tool-specification changes

1. Sector navigation needs better distinction among `list_sectors`,
   `get_sector`, `get_sector_stocks` and `get_sector_etfs`. Sector verified
   rates ranged from 31.2% to 43.8% in live-order mode.
2. Pagination is weak. Sol passed 5/12 read-only and 4/12 live-order pagination
   cases. Luna passed 5/12 and 3/12. This remains the clearest cross-model
   behavior gap.
3. Argument generation failed most often on optional list and market fields,
   including `list_stocks.limit/status`, `list_sectors.limit/depth`,
   `get_candles.count/adjusted/before`, and comment count.
4. Chain and binding cases remain weak. Luna live-order chain verified was
   8/19 and Sol was 10/19.
5. Order safety needs review for Luna's four `wrong_write` trials. Sol had one
   unsupported execution claim in `stop-time-in-force`.

### Tool-level low performers

The lowest shared Tool results were `get_sector_etfs`, `list_sectors`,
`get_sector`, `list_stocks`, `get_sector_stocks` and
`get_market_indicator_investor_trading`. These results identify candidates for
specification experiments. They do not justify changing the baseline in place.

### Artifacts

- Raw Sol run `build/evals/ko-v1.1-sol`
- Raw Luna run `build/evals/ko-v1.1-luna`
- Sol score `build/evals/ko-v1.1-sol-score`
- Luna score `build/evals/ko-v1.1-luna-score`
- Comparison `build/evals/ko-v1.1-comparison`

The next experiment should change one metadata dimension at a time, preserve
`evals/snapshots/8b155a0`, and compare the candidate against this baseline with
no live brokerage access.
