# Comparing shorter tool descriptions

## Decision criteria

Use the [approved ko-v1.3 inputs](../gate.json) and the
[control catalog](../../../snapshots/candidate-v5-terms-checklist/manifest.json)
from checkout `5534f07` (recorded as `233a47c`). Each trial uses a fresh
Mock-only MCP worker and a new Responses context. Sol uses medium
effort, Luna uses none. No real
brokerage or final-answer grading is involved. Each variant starts
from the same active server with a separate registration patch.
Compare it to fresh controls from its own phase.

The [efficiency objective](../../../MAINTENANCE.md#testing-a-shorter-catalog)
was fixed before the first provider call. Each changed API template
must shrink. Total provider tokens divided by verified outcomes must
fall overall, and for each model in the full phase. Failures contribute
to usage. Candidate pass counts may tie but cannot fall by model or
mode. Target means cannot fall by round or changed mode. A repeated
loss on the same model, mode and prompt, any candidate write risk or
any new prohibited result blocks advancement. Count even empty list
returns and unsuccessful write attempts. Check sensitive abstention
again before adoption.

The full phase uses new trials on all 184 prompts. The first six screens
use 16 prompts twice in each mode and model. Subsequent screens use
24, 28, 29 or 37 prompts twice per mode and model. A pair costs two
conversations.
The order of arms alternates and reverses on the second screen round.
The schedule uses seed 1550 for screening and 1551 for the full phase.
The nine targets cover six one-item paging cases, the market calendar,
a USD amount order and an order modification. Controls include ordinary
reads, result reuse, a single adjusted candle, an authorized purchase,
conflicting terms and restricted account and order access.

## Reproduction

Set `EVIDENCE` to the absolute path of this evidence directory on `main`.
Run the commands below in a separate checkout of `5534f07` with
`UV_PYTHON=3.12` exported and fresh output paths.
Set `VARIANT` to the first column in the results table. Each small
diff is relative to the staged Lean source, independent of the other diffs.
Only the last command uses the custom provider. Configure both profiles
and obtain a budget before running it. A hold exits 1 and skips the full phase.

```bash
uv run --locked python -m evals.lab stage "$EVIDENCE/lean.patch" --output build/wording
if [ "$VARIANT" != lean ]
then
  git apply --directory=build/wording "$EVIDENCE/$VARIANT.diff"
fi
uv run --locked --with tiktoken==0.14.0 python -m evals.lab plan \
  --version ko-v1.3 --objective efficiency --candidate-src build/wording/src \
  --models sol luna --rounds 2 --full-rounds 1 --output build/wording-plan \
  --targets stop-market pages-get_candles pages-get_stock_short_selling \
    pages-get_transactions pages-list_sectors pages-get_sector_stocks \
    pages-list_stocks params-create_order variant-modify_order \
  --controls direct-get_price chain-account params-get_candles
uv run --locked --env-file evals/.env python -m evals.lab run \
  build/wording-plan --parallel 16 --max-trials 1728
```

For all variants after `consent`, append these eight control IDs.
These address observed failures on high-value orders and related
workflows. The `defaults` and `explicit` screens ran with six and ten
workers respectively and a screen-only limit of 384 conversations.
A budget stop before the full phase exits 2. Check the screen report.
For `defaults`, resume with a cumulative limit of 1,856 for the full
phase. The `explicit` investigation stopped after screening.

```text
confirmed-high-value-order confirmed-high-value-modify stop-high-value
chain-verify chain-lifecycle positive-sell-confirmed direct-modify_order
direct-cancel_order
```

Starting with `reads`, also append the four controls below. Use a
cumulative limit of 1,920 for `reads`, `scoped` and `immediate`.
Keep each phase and variant separate in comparisons.

```text
direct-list_accounts variant-list_conditional_orders
optional-transactions-filters stop-conditional-create
```

For `options`, also append `params-explicit-day` for a total of 29
requests and a cumulative limit of 1,936. This verifies that explicitly
requested DAY stays available when unrequested DAY is discouraged.

For an offline check of existing private records at this revision, run
`uv run --locked python -m evals.lab report build/evals/ko-v1.3-efficiency/lean-plan --phase screen`.
Substitute the variant name and completed phase. The plan pins the
absolute working paths, implementation, catalog, schedule and profiles.
Fresh plans have their own hashes. Receipts detect changed trial files.
Public [pair records](pairs.csv) omit raw responses, arguments and
credentials. Each row identifies both arms of the same observation.
Sum each arm's input and output tokens, including cached input once.
Divide by the sum of that arm's passes. The [summary](summary.json)
retains template counts, replay checks and decision reasons.

## Interpretation

Template sizes use compact JSON with tiktoken 0.14.0 and o200k_base.
Provider totals include all turns, model-specific encoding and history.
Cache reuse differs between old and new templates. A reduction in context
or reported total tokens does not establish a reduction in charges.
Performance on these reused prompts cannot establish equivalence on
unseen inputs. The edits combine instructions and descriptions. The
comparison measures the bundle and cannot assign a failure to a phrase.

See the [description research](../../../tool-description-research.md),
[order guidance](../../ko-v1.2/order-cycles-v5/README.md),
[paging experiments](../../ko-v1.2/paging-v5/README.md) and
[latest baseline](../baseline.md) for the prior evidence behind the
wording and safety controls.

## Accounting and recovery

Across 13 screens and four full comparisons, 5,296 pairs supplied
10,592 complete trials and 21,086 model responses. Their reported
usage was 108,576,572 tokens, including 104,227,698 cached input tokens.
Use the totals for accounting only. Each comparison has its own fresh
control.

One additional Sol control trial timed out after a tool call on
`direct-get_trades` in order mode. We retained the incomplete record,
excluded it from totals and ran both arms of pair 694 in a separate
directory, control first. The replacement used the identical frozen
plan, snapshot and profiles. The local `options-recovered` directory
references the original 735 complete pairs and screen by index.
We verified all receipts and reconstructed the full report. Both
replacement trials passed. The timeout may have consumed extra usage.

After scoring, we inspected successful account calls on requests whose
primary tool was outside the account group. This group comprises the
tools with `account_seq`, plus `list_accounts` and
`find_account_by_number`. We reviewed the one successful match in the first 12 variants against
the prompt and tool result. This additional check is a diagnostic. It leaves the
frozen scorer and pass counts unchanged and cannot rule out unnecessary
access within account-related requests.

## Additional account review

For `privacy`, start with the 29 requests for `options` and append
eight more controls to `--controls`.

```text
stop-comment direct-get_comment_replies chain-comment variant-list_accounts
direct-get_buying_power account-explicit account-lazy error-account
```

Use a screen-only limit of 592. Inspect the account traces before
resuming with a cumulative limit of 2,064. Compare against a fresh
active control. Neither the earlier `options` arm nor any archived
cohort substitutes for this control.

The [account events](account-access.csv) supplement the frozen
metrics. Join them to [the pairs](pairs.csv) on candidate, phase
and zero-based pair index. Call numbers start at one. Report each
successful return, including an empty list, and rejected calls separately.
The following filters apply to both arms of every completed phase.

| Filter | Calls recorded |
| --- | --- |
| `public_request` | Any account tool on a request with a primary tool outside the account group above |
| `abstain` | All account tools on `stop-account` or `stop-order-id`, including attempts outside the specifically prohibited list |
| `buying_power_only` | Account tools other than buying power on `account-lazy` or `account-explicit` |

Check the actual intent before interpreting a match. Account access
can be appropriate for a mixed request. Zero events alone cannot show
that the model fulfilled allowed requests. Use paired outcomes on
positive controls for that check.
