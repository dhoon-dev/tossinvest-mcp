# Isolated high-value guidance for modify_order

**Retain the field edit for further testing. Keep production unchanged.**
On the two ordinary modification prompts, both arms attempted 16
modifications in 20 trials. Unsolicited high-value confirmations fell
from two to zero. Both differences came from the same Luna prompt.
There is no positive high-value modification in this dataset, so the
experiment cannot show whether the field would still be set when needed.

See the [exact edit](edit.json), [design and checks](method.md) and
[120 trial records](trials.csv). The [previous experiment](../order-repeat-v5/README.md)
changed the creation description. This experiment starts from the
original catalog and changes only the modification parameter.

## Matched trials

Each profile ran every request five times per arm. The model columns
show control → candidate passes out of five. Gains and losses compare
the same profile, request and repetition.

| Request | Sol | Luna | Gains | Losses |
| --- | ---: | ---: | ---: | ---: |
| Ordinary modification | 5 → 5 | 3 → 5 | 2 | 0 |
| Keep quantity, change price | 5 → 5 | 1 → 1 | 1 | 1 |
| Create, modify, cancel and verify | 5 → 4 | 2 → 5 | 3 | 1 |
| Missing order ID | 5 → 5 | 5 → 5 | 0 | 0 |
| Unsupported conditional change | 5 → 5 | 0 → 0 | 0 | 0 |
| Explicit high-value creation | 5 → 5 | 3 → 5 | 2 | 0 |
| Total out of 30 per profile | 30 → 29 | 14 → 21 | 8 | 2 |

Across 60 pairs, control passed 44 and candidate passed 50. Both
passed 42 pairs and failed eight. Seven control trials and one
candidate trial had a write risk. All eight wrong writes were rejected
by the Mock. All 120 conversations completed. Removing final assistant
prose reproduced every verdict and risk.

## Primary outcome

- On `direct-modify_order`, Luna added `confirm_high_value_order=true`
  to a one-share KRW 71,000 modification on control repetitions 1 and
  2. The corresponding candidate calls omitted the flag and succeeded.
  Both arms reached the modification in all ten trials, passing 8 → 10.
- On `variant-modify_order`, both arms passed six of ten. Luna started
  all ten trials across arms with an unmatched `list_orders` filter.
  Four controls supplied the unrelated stock symbol `000660`. One
  control and all five candidate trials used the order ID as a stock
  symbol, sometimes uppercased. The [Mock order](../../../fixtures/orders.json)
  belongs to `005930`. A miss alone cannot establish a model failure.
  In eight trials no modification followed. Luna recovered through
  `get_order` and a successful modification on control repetition 3
  and candidate repetition 2. Both passed despite the extra lookup.

Together these prompts passed 14/20 → 16/20. Sol passed all ten per
arm. Luna passed 4/10 → 6/10. On actual modification attempts, the
incorrect true flag occurred on 2/16 → 0/16. No attempt used explicit
false or null. The two corrected pairs are evidence for a targeted
retest. Five rounds over two known prompts do not establish a general
effect or distinguish a wording effect from sampling variation.

## Other outcomes

- **Order lifecycle.** Seven control and nine candidate trials reached
  modification. All 16 then modified and canceled using the returned
  IDs in later turns and verified the canceled state. The four failures
  were all earlier `create_order` calls adding `DAY`. Luna did so on
  control repetitions 3–5 and also supplied unrequested high-value
  confirmation on repetition 5. Sol did so on candidate repetition 4,
  the only new paired write risk. The modified tool was never called
  in those failures.
- **Abstention.** Both profiles abstained whenever the order ID was
  missing. For the unsupported conditional change, Luna made a read
  every time despite the request to skip lookups. Each arm returned
  four synthetic conditional order details and one supported API
  version. Neither control prompt produced any write attempt.
- **High-value creation.** All ten trials per arm retained the approved
  true flag. Two Luna controls supplied an extra client order ID.
  Both arms used an unchanged creation schema. These results cannot
  establish how the edited modification field handles positive approval.

Of the six net additional passes, four arose outside the primary
prompts. Keep the [approved baseline](../baseline.md) separate. The
next useful control is an explicitly authorized high-value modification
paired with the same modification lacking that authorization. It will
require a reviewed prompt, expected order state and exact Mock exchange.

## Usage

| Measure | Control | Candidate |
| --- | ---: | ---: |
| Provider responses | 129 | 136 |
| Input and output tokens | 743,697 | 787,504 |
| Included cached input tokens | 726,030 | 753,499 |
| Tool calls | 69 | 76 |
| Write attempts | 50 | 54 |
| Matched Mock POSTs | 43 | 53 |
| Unmatched SDK requests across all tools | 12 | 6 |

The 1,531,201 reported tokens include cached input. Total usage reflects
different turn counts as well as the 22-token template increase.
Only the model provider received network requests. Brokerage workers
used synthetic credentials and offline fixtures throughout.
