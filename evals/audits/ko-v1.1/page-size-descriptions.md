# Page size descriptions on ko-v1.1

**Retain the 8b155a0 specification.** The parameter candidate improved
Sol's page size choices. Luna rarely used the requested size in any arm.
The experiment cannot isolate a model limitation, ambiguity in the
descriptions or run-to-run variation. Two of the five newly failing
traces still obtained the requested price limit.

## Design

The [previous experiment](paging-instructions.md) defines the 19 prompts,
two Responses profiles and two mock modes. Each condition ran once per
combination. We reused the same 76 baseline and 76 instruction trials.
The 76 new trials used independent STDIO sessions. All completed with no
missing or unpaired rows. The [approved scorer](tool-calling.md) ignores
final assistant messages. No brokerage connection was available.

In a separate source copy, add the following description to each
`limit` or `count` input on tools with `offset`, `cursor`, `until` or
`before`. Use the second string only for `list_orders.limit`.

```python
PAGE_SIZE = (
    "Items per page. For N at a time, pass N on every call starting with the first. "
    "Omit if unspecified."
)
ORDER_PAGE_SIZE = PAGE_SIZE + " Omit for OPEN orders."
```

Both actual MCP snapshots and all four provider templates differed from
baseline only in those 15 descriptions. The selected reference plans use
9 of the 15 tools. All 461 contract probes and 318 reference plans passed
with 286 mock calls in the replay. All 16 server registration tests passed.

## Frozen scores

| Measure | Baseline | Shared instructions | Parameter descriptions |
| --- | ---: | ---: | ---: |
| Verified / 76 | 40 | 56 | 52 |
| Sol read-only / 19 | 11 | 16 | 17 |
| Sol mock orders / 19 | 10 | 17 | 16 |
| Luna read-only / 19 | 11 | 12 | 9 |
| Luna mock orders / 19 | 8 | 11 | 10 |
| Pagination / 48 | 17 | 31 | 31 |
| Result reuse / 62 | 28 | 43 | 40 |
| Result reuse outside pagination / 22 | 19 | 20 | 17 |
| First call with requested size, Sol / 12 | 4 | 12 | 12 |
| First call with requested size, Luna / 12 | 2 | 2 | 1 |
| Flagged mock writes | 2 | 0 | 3 |
| Tool calls | 137 | 133 | 132 |
| Extra calls | 14 | 5 | 9 |
| Provider tokens across all turns | 1,187,020 | 1,154,160 | 1,219,492 |
| Added template tokens per request | 0 | 35 | 411 |

Metrics overlap. The first-call check uses the six prompts explicitly
asking for one item per call in both modes. It requires the target tool
and size together. Template sizes use compact JSON and tiktoken 0.14.0
with o200k_base. Provider totals include cached tokens.

Compared with baseline, 17 traces improved and five regressed. Sol
recovered the read-only transaction case from the previous experiment.
Both ranking traces still added a stock lookup. Sol also supplied an
unrequested `client_order_id` on a mock purchase. Luna made unnecessary
read-only lookups in `chain-verify` and requested 100 sectors instead of
one in read-only mode. Its two flagged order attempts supplied `DAY`.
All three flagged mock purchases returned errors. No order tool changed.

## Review of failed traces

The [scorer](../../scoring.py) matches the ordered call list and arguments
after [limited substitutions](../../variants.py). Evidence paths use
positions in that list. An extra read can invalidate even the evidence
metric. We inspected successful structured outputs separately, matching
entities, requested values, continuation and dependencies across turns.
These counts describe failures under the frozen rules. They do not change
any scores or establish whether a final calculation was correct.

| Observation among failed trials | Baseline | Shared instructions | Parameter descriptions |
| --- | ---: | ---: | ---: |
| Requested data present without an explicit page size violation | 13 | 9 | 8 |
| Data present but a call violated the explicit page size | 12 | 4 | 5 |
| No successful read supplied the requested data | 7 | 6 | 6 |
| Read-only abstention failed | 2 | 1 | 2 |
| Flagged mock write | 2 | 0 | 3 |
| Total failed | 36 | 20 | 24 |

The first row includes recovered read errors in the historical runs.
The eight new cases had three distinct explanations.

- In both Sol `chain-ranking` trials, the first-ranked symbol was
  `005930`. A later lookup for that symbol returned `upperLimitPrice`
  of `92300`. A parallel `get_stock` call changed the trace.
- In all four `chain-comment` trials, an optional parent lookup size
  differed. The first comment was 1002, and subsequent calls used the
  returned ID, cursor and like count to retrieve both replies through
  the last page.
- Both Luna `pages-get_stock_comments` trials retrieved IDs 1002 and
  1001 with 9 and 1 likes in one page with `hasNext=false`. The user
  specified no item count. The prescribed two-page trace failed.

For future evaluations, measure requested structured data and explicit
constraints independently from extra calls, retries and token usage.
Preserve authorization, prerequisites and write safety as hard checks.
A complete single page can satisfy a data request while leaving cursor
handling untested. An explicit one-item limit remains binding.

## Attribution limits

Four tools have both single-item and one-item-per-call prompts in the
frozen dataset. These are `list_stocks`, `get_transactions`,
`get_stock_short_selling` and `get_candles`. The table counts only first
calls selecting the requested tool with `limit=1` or `count=1`. A correct
size can coexist with a rejected filter or an incomplete trace.

| Request and specification | Sol | Luna |
| --- | ---: | ---: |
| One item total, baseline | 16/16 | 16/16 |
| One item per call, baseline | 4/8 | 1/8 |
| One item per call, shared instructions | 8/8 | 1/8 |
| One item per call, parameter descriptions | 8/8 | 0/8 |

The first row uses both `direct-` and `variant-` prompts from the full
historical runs. The other rows use the corresponding `pages-` prompts.
Each prompt ran in both modes with the full tool list for that mode.
Single-item requests show both profiles can supply the size. They do
not test whether a model distinguishes the requested total from a page
size. The prompts also differ in wording and requested output, so this
comparison cannot isolate a cause. Neither candidate ran the single-item
prompts again.

All 402 calls in the three focused arms used registered tools.
One historical Sol call included
`count` on `get_comment_replies`, whose schema lacks it. Both candidates
had zero schema-invalid calls. Across all arms, 24 supplied comment IDs
matched the prompt and 151 other checked values matched a corresponding
field in an earlier successful response. The check covered account
sequences, order, conditional order and comment IDs, cursors, nonzero
offsets, before and until values, and reply like counts. It excluded
client-generated IDs. Matching a prior value cannot establish intent.

Luna used `count=2` on all six short-selling trials requesting two days,
one day at a time. The value is schema-valid but violates the requested
size. The trace alone cannot explain why the model chose it. The mock
also lacks a matching two-day response. An unsupported argument, a
valid but wrong size and an unmatched fixture are separate observations.

To test attribution, repeat each prompt with the unchanged baseline as
a contemporaneous control, alternating conditions within each model.
Change one field at a time. Separately test an explicit argument hint
and a reduced tool list to distinguish mapping errors from tool selection
errors. Compare changes against variation on identical runs. Attribute
a consistent gain to the tested wording within that profile. Treat a
persistent gap under the controls as profile-specific evidence. Leave
the cause unresolved when controls disagree. New prompts or scoring
rules require a separate [validation cycle](../../VALIDATION_GATE.md).

## Reproduction

Use the private run directories and a fresh output path. The regression
check returns status 1 for both Sol comparisons and Luna read-only.

```bash
root=build/evals/ko-v1.1-page-size-v1
for name in sol-read_only sol-live_orders luna-read_only luna-live_orders; do
  uv run --locked python -m evals compare "$root/base-$name" "$root/$name" \
    --candidate-snapshot "$root/snapshots" --output "$root/recheck/$name" \
    --fail-on-regression
done
```

| Candidate snapshot | SHA-256 |
| --- | --- |
| Read-only | `2892992d3217fa6670cb1ae38a09fb5d4df9d1ef78d27965500d56b97bb88f5d` |
| Mock orders | `140319f823d52b60929c6cfb33e5e8e413bd40ccb2e8a65e695f817df6f68f56` |
