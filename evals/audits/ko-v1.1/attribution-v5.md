# Failure attribution for the approved outcome baseline

The [baseline](baseline.md) remains **600/636**. All 36 failed trial keys
match the archived format 5 scores. Analysis used existing Sol and Luna
records with two offline read replays. No additional model sessions or
brokerage connections were needed.

## First investigation for each failure

| First check | Sol | Luna | Evidence |
| --- | ---: | ---: | --- |
| Isolate page size guidance | 8 | 10 | 12 trials obtained the data and 6 also missed the outcome |
| Review allowed reads | 4 | 4 | Four premature sector reads and four conditional sale lookups |
| Audit write authorization | 0 | 4 | Three added `time_in_force` fields and one added `confirm_high_value_order` |
| Check Mock coverage | 1 | 2 | Two sector ETF searches and one adjusted candle request |
| Review a supported read | 0 | 2 | Rejected KOSPI reads now pass the reviewed offline check |
| Inspect abstention | 0 | 1 | No call on `variant-list_sectors` |
| Total | 13 | 23 | One route per failed trial |

The 18 size violations involve `limit` on 14 trials and `count` on four.
The four write failures all involve `create_order`, including chains
whose final target was another tool. Preserve the actual call and field
alongside the dataset's target tool when grouping failures.

There were 24 trials with at least one unmatched Mock request. This
includes all four incorrect write attempts. Treating every miss as a
fixture defect would conceal authorization failures. The two reviewed
reads are `direct-list_stocks` and `chain-stock` in Luna mock order mode.
See the [ACTIVE control](active-recheck.md) for the limits of the replay.

The profiles disagreed on 14 keys. Sol alone passed 12 and Luna alone
passed two. Each key has one observation per profile. The model and
effort settings differ, so these comparisons cannot establish a model
limitation or identify ambiguous wording.

## Separate checks

- The [page size experiment](page-size-descriptions.md) provides a separate
  metadata check. Regrading its read-only subset under format 5 gave Sol
  14/19 to 19/19 and Luna 13/19 to 11/19 when parameter descriptions
  changed. Each pair has one repetition. Keep these results separate
  from the archived baseline and the original experiment's scoring version.
- Checking each of the [48 scope observations](read-scope-v5.csv) against
  the corresponding archived run reproduced all six default buying power
  returns and six order list returns. The other 36 records had neither
  return. This is a selected subset, including repeated prompts.
  See the [read-only analysis](read-cycles-v5.md) for selection and limitations.

## Reproduction

Use private raw directories and new output paths. The first command
includes the approved read checks. The second compares the same 19
requests across four runs. A mixed change in profile and metadata has
no isolated factor.

```bash
root=build/evals
uv run --locked python -m evals.attribution \
  "$root/ko-v1.1-sol" "$root/ko-v1.1-luna" --check-mock \
  --output "$root/attribution-baseline"

page="$root/ko-v1.1-page-size-v1"
uv run --locked python -m evals.attribution \
  "$page/base-sol-read_only" "$page/sol-read_only" \
  "$page/base-luna-read_only" "$page/luna-read_only" \
  --candidate-snapshot "$page/snapshots" --output "$root/attribution-page"
```

For the scope check, use each CSV row to locate the raw directory under
`ko-v1.1-read-cycles-v5/<phase>/runs/<model>/<case>/<repeat>/<arm>`.
Use the production snapshot for `base`, the `ko-v1.1-read-orders-v5/snapshots`
directory for `revised` and the phase's `snapshots` directory otherwise.
Compare the set of returned scopes per trial with the CSV's `scope_events`.
