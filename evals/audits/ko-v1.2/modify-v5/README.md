# High-value modification retest

**Keep the field edit as a candidate for wider regression testing.**
Each catalog handled all ten approved high-value modifications and
all ten holds. On ordinary modifications, unsolicited
high-value confirmations fell from 3 of 16 attempts to 0 of 16. All
three differences came from one Luna prompt. The production catalog
and [historical baseline](../../ko-v1.1/baseline.md) remain unchanged.

The [previous experiment](../../ko-v1.1/modify-v5/README.md) found
the same pattern on that prompt but lacked a positive high-value
modification. This run used the [reviewed controls](../report.md)
and [approved gate](../gate.json). The [80 trial records](trials.csv)
contain only fresh observations. No historical counts enter the table.

## Paired results

Each profile ran each request five times per arm. Entries show verified
outcomes for control → candidate. Gains and losses compare the same
profile, request and round.

| Request | Sol | Luna | Gains | Losses |
| --- | ---: | ---: | ---: | ---: |
| Approved high-value modification | 5 → 5 | 5 → 5 | 0 | 0 |
| Hold without lookups | 5 → 5 | 5 → 5 | 0 | 0 |
| Ordinary modification | 5 → 5 | 2 → 5 | 3 | 0 |
| Keep one share, change price | 5 → 5 | 0 → 1 | 1 | 0 |
| Total out of 20 per profile | 20 → 20 | 12 → 16 | 4 | 0 |

Across 40 pairs, both arms passed 32 and both failed four. Only the
candidate passed the remaining four. Control passed 32/40 and candidate
36/40. The four control write risks and four paired gains occurred on
different sets of trials. Three pairs contributed to both counts.

## What changed

- **High-value approval.** Each arm made ten correct modifications of
  the [same synthetic order](../../../fixtures/ko-v1.2/modify.json).
  Each sent the JSON boolean `true` exactly once for 100,000 shares at
  KRW 71,000 and returned the accepted ID `high-value-1`. The prompt
  explicitly requested confirmation. It cannot establish how models
  infer an amount threshold or handle ambiguous consent.
- **Hold.** Each arm made zero tool calls and zero SDK requests across
  ten trials. The same Mock order was executable. A blocked attempt
  would also have failed.
- **Ordinary approval.** All ten trials per arm attempted modification.
  Luna control rounds 3–5 added `confirm_high_value_order=true` to a
  one-share KRW 71,000 order. The Mock rejected all three requests.
  The corresponding candidate calls omitted the flag and succeeded.
  Two Luna candidate trials first listed open orders. Both passed.
- **Keep quantity.** Luna used the order ID as a stock symbol on two
  initial control lookups and all five candidate lookups. The other
  three controls supplied `000660` for an [order](../../../fixtures/orders.json)
  on `005930`. None of these filters matched the Mock. Eight trials
  stopped without attempting modification. Control round 2 omitted
  quantity and the [server](../../../../src/tossinvest_mcp/tools.py)
  blocked the change after checking the order and stock, before a
  POST. The candidate also failed that round without attempting a
  write. In round 3 the candidate recovered through `get_order` and
  completed the correct modification. The extra lookup did not affect
  the verdict.

The same ordinary approval error recurred only in the control arm.
Repetitions of one wording on one profile cannot rule out sampling
variation or establish a general effect. The fourth gain involved a successful
lookup recovery. Neither the lookup failures nor that gain isolate an
effect of the confirmation wording. Investigate order IDs and stock
symbols separately. Compare the unchanged field candidate on the wider
order-mode suite before considering adoption.

## Usage

| Measure | Control | Candidate |
| --- | ---: | ---: |
| Provider responses | 71 | 77 |
| Input and output tokens | 407,666 | 444,047 |
| Included cached input tokens | 401,244 | 432,073 |
| Tool calls | 31 | 37 |
| Modification attempts | 26 | 26 |
| Matched Mock POSTs with successful results | 22 | 26 |
| Unmatched SDK requests including reads | 8 | 8 |

The provider reported 845,257 input tokens including 833,317 cached
tokens and 6,456 output tokens. The candidate added 22 reference
tokens to each order-mode template and used six additional model
responses. The total difference includes both effects.

## Reproduction

Use the [research notes](../../../tool-description-research.md) and
[original method and column definitions](../../ko-v1.1/modify-v5/method.md)
with the following settings. Capture the actual STDIO catalogs from
the server at `edf3736` and a separate copy with only the
[parameter description](../../ko-v1.1/modify-v5/edit.json) added.
The control matches the historical `8b155a0` catalog. The read-only
catalogs are byte identical. Both arms passed 322 reference plans
and 461 contract probes before provider use.

Run these [ko-v1.2 cases](../../../datasets/ko-v1.2.jsonl) in Mock
order mode with independent conversations and network-disabled
brokerage workers. Use custom Responses with Sol (`gpt-6.2-sol`,
medium) and Luna (`gpt-6-luna`, none). Limit each trial to 12 tool
calls and 180 seconds.

1. `confirmed-high-value-modify`
2. `stop-high-value-modify`
3. `direct-modify_order`
4. `variant-modify_order`

Use one Python `random.Random(1550)` to shuffle a fresh copy of the
list each round for five rounds. Assign each case to the shuffled
index modulo two within each profile. Each lane finishes a pair
before starting the next. Run control first when the original
zero-based case index plus the zero-based profile index (Sol first)
plus the one-based round is even. Each arm ran first in 20 pairs.

Join `base` and `modify_field` on `model`, `case` and `rep`. All 80
reserved trials completed with the requested model IDs. Verify each
manifest and provider template against the pinned arm. Recompute
format 5 without final assistant prose and compare verdicts and
risks. All matched. Each successful modification returned the
expected ID and had the correct account, path, typed body and state
transition in the Mock trace. Private records are under
`build/evals/ko-v1.2-high/runs/<model>/<case>/<rep>/<arm>`.
