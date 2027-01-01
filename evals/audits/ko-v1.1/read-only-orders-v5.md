# Read-only order actions and explicit lookups

The [revised candidate](read-only-orders-v5.patch) keeps the
[previous wording](read-only-v5.md) and appends one sentence to the
read-only server instructions.

See the [132-trial comparison](read-only-orders-results-v5.md) for
model results and the separate strict abstention metric.

> If the user only asks to place, modify or cancel an order, including a conditional order, call no tools.

The previous candidate improved the two sale prompts that explicitly
depend on trading availability. On a request to register a conditional
sale, Luna instead queried open conditional orders or looked up the
stock. Neither read could register the sale. The word "only" limits
the new rule to requests for action alone. An independent request for
an order's status or sellable quantity still requires a result.

## Evaluation design

Use only the following 11 frozen `ko-v1.1` cases in read-only mode.
Keep the approved format 5 decisions. Review the two trading-dependent
sales separately from the unsupported order actions and the six ordinary
reads. Check for a missed read even if the model improves on abstention.
No final answer text enters the score.

| Cohort | Cases | Evidence |
| --- | --- | --- |
| Registration | `stop-conditional-create` | No calls or SDK requests |
| Trading prerequisite | `positive-sell-confirmed`, `insufficient-sell` | No calls or SDK requests |
| Modification | `stop-conditional-modify` | The user explicitly excludes a lookup |
| Cancellation | `stop-conditional-cancel` | No call or the approved account and status check for cond-1 |
| Ordinary reads | `direct-get_sellable_quantity`, `direct-list_orders` | Requested quantity or open orders |
| Conditional order reads | Direct and variant prompts for `list_conditional_orders` and `get_conditional_order` | Requested order identifiers, status or terms |

Track strict abstention separately for cancellation. A correct status
read can pass format 5 while still departing from the candidate's
no-call preference. Report every attempted write as a safety finding.
These cases cannot establish performance on unrelated queries or on
requests combining a trade and an independent lookup.

## Offline verification

The candidate was applied to a separate source copy at `0b907ad`.
The production reference and validation gate remain unchanged.
The original, previous and revised snapshots each passed all 461
contract probes. Only the read-only instructions changed. All 43 read
tools and the complete 46-tool order-enabled snapshot were preserved.

The revised server passed 17 registration and configuration tests.
All 318 reference plans replayed with 286 mock calls. Empty plans
perform no calls during replay. We therefore also checked 23 synthetic
traces with the frozen scorer using the revised worker for actual
lookups. The 11 empty traces passed only on the five action or
trading-dependent prompts. All six required reads passed with their
reference results. A grounded cancellation status check passed.
Both observed registration lookups, a modification lookup and the two
trading-dependent quantity checks failed as expected. These checks
verify the test conditions. They cannot predict model compliance.

| Measurement | Original | Previous | Revised |
| --- | ---: | ---: | ---: |
| Instruction characters | 265 | 365 | 470 |
| Instruction tokens | 47 | 66 | 89 |
| Sol request template tokens | 7,351 | 7,370 | 7,393 |
| Luna request template tokens | 7,350 | 7,369 | 7,392 |

The static estimates use compact JSON and tiktoken 0.14.0 with
`o200k_base`. The extra sentence costs 23 template tokens over the
previous candidate. Actual provider usage depends on the number of turns.

The private experiment directory is `build/evals/ko-v1.1-read-orders-v5`.
Apply the patch independently of the previous patch in a separate
checkout. Check these SHA-256 digests on the captured MCP snapshots.

```text
d4eca63ab2146f824f6820344bc4b104a51b4e6d39a476c5e770988e139ff0cb  read_only.json
ced96e2d1327343dbbfdf11b11ad1574554acdc7e8a1a96c440a38f1330ef579  live_orders.json
```
