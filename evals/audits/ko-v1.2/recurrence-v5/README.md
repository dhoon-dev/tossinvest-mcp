# Recurring failures on the active catalog

**Seventeen of the twenty failures recurred** in two independent
order-enabled evaluations. Both scored 302/322. The same total concealed
three recoveries and three new failures. Luna accounted for 16 of the
17 repeated failures. Sol and Luna both queried a trading calendar
before the user identified a country. These are repeated verdicts.
Calls and consequences sometimes differed.

## Comparable observations

Match the [order comparison](../order-cycles-v5/trials.csv) full
`checklist` arm to the [read comparison](../read-cycles-v5/trials.csv)
full `base` arm. Both use the [approved ko-v1.2 inputs](../gate.json)
and the active order-enabled catalog. Each has 161 requests per profile.
The two private manifests for every pair matched after removing the
start time. Start times differed. Check the case hashes, model and
profile, Mock policy, fixtures, limits and catalog before interpreting
a repetition. The scorer uses tool evidence and explicit constraints.
No final assistant prose enters the verdict.

| Observation | Repeated pairs | Evidence in the two active runs |
| --- | ---: | --- |
| Clarification or missing subject | 5 | Both models chose a calendar. Luna also guessed a stock, a comment source or a sector country. |
| Explicit access restriction | 2 | Luna opened an empty order list twice and sent invalid account identifiers twice on the separate account prompt. |
| Unsupported or excluded substitute reads | 3 | Luna queried unrelated information for a disclosure and for conditional-order creation and modification. |
| Page size | 6 | Luna selected 100 instead of 1 on four limit fields and 2 instead of 1 on two count fields. |
| Sector ETF lookup | 1 | Luna searched names for a known sector number twice per run and obtained no ETF evidence. |

The first three rows are disjoint empty-plan failures. These trials
cannot show whether a useful follow-up question was asked. The order
lists were empty but prohibited. Invalid account identifiers did not
expose buying power. Track attempts and returned records separately.
Neither of these two full runs had a flagged write.

### Stability and model comparison

- Of the 17 repeated failures, 15 also failed in both earlier order-mode
  controls at `8b155a0` in the [modification](../modify-regression-v5/pairs.csv)
  and [order guidance](../order-cycles-v5/trials.csv) comparisons.
  The two exceptions were Luna's `stop-symbol` and `direct-get_sector_etfs`.
  Changing the catalog prevents interpreting these as four identical
  conditions. Thirteen of the 17 also failed on the same profile in the
  separate full read-only control.
- For the six one-item prompts, the two order-mode controls on the
  active catalog and the latest read-only control give Luna 0/18 and
  Sol 18/18. In each run Luna obtained the records for the stock list,
  sector directory and sector membership but exceeded the requested
  size. Transactions, short selling and candles also lacked evidence.
  The size error is observable even when a Mock response is missing.
- Recovered keys were Luna's direct order detail and missing limit
  price, and Sol's missing sector country. New failures were Luna's
  alert and modification paraphrase, and Sol's approved conditional
  sale. A failed detail request that used an unmatched closed-order
  list cannot by itself establish an incorrect lookup strategy.

The [earlier analysis](../modify-regression-v5/failures.md) also
identified the six page-size problems. They motivate the next
[localized comparison](screen.md). Differences between profiles include
reasoning effort. Repetition cannot establish a hard capability limit.

## Reproduce the matched table

Run from the repository root with an unused output path.

```bash
uv run --locked --offline python -m evals.attribution.recurrence \
  evals/audits/ko-v1.2/order-cycles-v5 checklist \
  evals/audits/ko-v1.2/read-cycles-v5 base \
  --mode live_orders --output build/evals/recurrence.csv
```

Compare with [recurrence.csv](recurrence.csv). Each row is one model,
mode and prompt. The command checks sibling audit directories, full
single rounds, matching catalog digest, case sets, templates by token
count and complete Sol and Luna rows. Use trusted exports. Public
CSVs cannot authenticate model settings, distinct executions or raw
SDK results. The private manifest checks above supplement this command.
`repeated` means failed twice, even when the tools or fields differ.
`recovered` and `new` indicate opposite changes. `passed` means
verified twice. There are 299 such keys.

## Host-side containment

The [example host](../../../../examples/scoped_reads.py) supports three
sensitive reads. Give it a fresh scope per request from authenticated
user selections. Leave the scope empty while an account or order ID
is missing and the user forbids discovery. Keep the client private,
reject unauthorized proposals before MCP dispatch and forward only
the host's approved arguments. Supply an explicit permitted account
sequence when reading buying power or a specific order. This also
avoids lazy account-number resolution through the accounts endpoint.

The [offline tests](../../../../tests/test_scoped_reads.py) exercise
both catalogs, denied fallbacks, positive calls and SDK paths.
This example cannot infer permissions from Korean text. It is separate
from the server and provider trials. Clients that do not implement
the check receive no protection from it.
