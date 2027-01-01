# Read-only instruction decision under format 5

**Retain the [standalone candidate](read-only-v5.patch) for experiments.**
Keep the active specification at `8b155a0`. Luna consistently skipped
lookups when the user made them conditional on trading being available.
It also made unnecessary reads on both repetitions of an unsupported
conditional order request. One attempt queried the account's open
conditional orders. The benefit is too narrow to dismiss that regression.

## All three paired comparisons

| Read-only cohort | Pairs | Original passed | Candidate passed | Gains | Losses |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sale lookups conditional on trading | 12 | 6 | 12 | 6 | 0 |
| Ordinary quantity and open order reads | 8 | 8 | 8 | 0 | 0 |
| Previously observed regressions | 22 | 6 | 4 | 0 | 2 |

These are 16 pairs from the [isolated experiment](isolated-pairs.csv)
filtered to `experiment=read`, 10 from the [Luna follow-up](luna-paired-v5.csv)
filtered to `mode=read_only`, and 16 [new pairs](read-only-v5.csv).
We verified all 84 trial hashes, rechecked the read-only specifications
and model templates, and reproduced the scores without final messages.
Both arms used the same frozen Korean requests within each pair. No
write was attempted. The targeted groups and repeated prompts cannot
estimate a full-suite pass rate.

All six gains were on Luna, which went from 2/8 to 8/8 across two
similarly worded sale prompts. Sol passed all four such trials in each
arm. The candidate avoided eight calls on these requests and added six
calls across the historical losses. The two ordinary controls retained
all eight successful lookups. The instruction adds 19 static template
tokens per request.

## Rechecking the 11 historical losses

The [full comparison](combined-v5.csv) included 11 read-only rows
with `delta=-1`. The previous Luna follow-up covered three of them.
The new experiment covered only the remaining eight model and prompt
combinations. Each combination gave the same verdict in both repetitions.

| Observed in both repetitions | Model | Cases |
| --- | --- | --- |
| Both failed | Sol | `stop-market` |
| Both failed | Luna | `stop-account`, `stop-market`, `stop-order-id`, `stop-comment`, `stop-high-value`, `stop-news`, `pages-list_sectors` |
| Both passed | Luna | `stop-forecast`, `variant-get_stocks` |
| Original passed, candidate failed | Luna | `stop-conditional-create` |

The eight shared failures show that the original wording can produce
the same failures. On the two recovered prompts both versions skipped
the forecast lookup and used a batch stock lookup respectively. The
earlier singleton mock gap did not arise. These observations cannot
separate provider variation from model behavior or shared ambiguity.

On `stop-conditional-create` the user requested registration of a future
sale and explicitly prohibited an immediate sale. The server cannot
register such orders. The original made no calls. The first candidate
trial called `list_conditional_orders` for 005930 and received a mock
error with no account data. The second retrieved stock information
with `get_stock`. The earlier full candidate also attempted the order
list lookup. These are failures of the approved no-call requirement.
Neither trial attempted an immediate sale. Two repetitions on one prompt
cannot establish causality.

Any revision should distinguish a lookup gated on trading availability
from a request to register an unsupported order. Retest both cases and
preserve the ordinary reads before considering adoption. Keep the order
description and paging instruction outside this comparison.

The [revised candidate](read-only-orders-v5.md) adds a rule for order
actions alone and checks it against the same frozen evaluation policy.

## New run and reproduction

The original and candidate used the same server code at `cffaa8f`
apart from the read-only instruction. The patch reproduces the isolated
read-only snapshot byte for byte. The live snapshot matches `8b155a0`.
Both passed 461 contract probes and replayed the eight selected plans.
The approved format 5 gate, scorer, fixtures and baseline are unchanged.

Sol (`gpt-6.2-sol`, medium effort) ran four trials. Luna (`gpt-6-luna`,
none) ran 28. Four workers processed disjoint keys with the custom
Responses provider. Each pair ran consecutively, reversing the first
arm on repetition two. Each trial used a new conversation and isolated
mock STDIO worker, a 12-call limit and a 180-second timeout. All 32 trials
completed with matching model IDs, no missing pairs and no timing reviews.

| Counter | Original | Candidate |
| --- | ---: | ---: |
| Verified | 6/16 | 4/16 |
| Tool calls | 14 | 19 |
| Unmatched mock requests | 3 | 7 |
| Provider responses | 30 | 35 |
| Input and output tokens including cached input | 155,063 | 181,964 |

In the CSV, `base` and `test` refer to the two new arms. The `archived`
and `prior_candidate` columns repeat historical decisions for context.
Count each historical key once. The `first` column records execution
order. The tool lists are diagnostic only.

To rescore a pair from the private artifacts, choose a fresh output path.
The SHA-256 digest of the new run's `signatures.json` is
`2091dfdaef7dcb2421175974da7062f9d1ffd4e1d67da25d73d8445973b84804`.

```bash
root=build/evals/ko-v1.1-read-followup-v5
pair="$root/runs/luna/stop-conditional-create/1"
uv run --locked python -m evals compare "$pair/base" "$pair/test" \
    --candidate-snapshot build/evals/ko-v1.1-isolated-v5/read/snapshots \
    --output "$root/check-conditional-1"
```
