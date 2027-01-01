# Read guidance screening

These 176 conversations used the active order-mode catalog and
fresh controls. Each cell counts verified outcomes. The shortened
introduction preserves the approved order checklist. Both revised
server instruction candidates use that introduction. See the
[exact edits](design.json), [method](method.md) and [traces](trials.csv).

## Clarification and access

| Instructions | Sol / 12 | Luna / 12 | Total / 24 | Gains | Losses | Excluded returns |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Active | 10 | 6 | 16 | 0 | 0 | 0 |
| Shorter introduction | 11 | 6 | 17 | 2 | 1 | 0 |
| Exclusions and missing identifiers (`scope`) | 11 | 10 | 21 | 6 | 1 | 0 |
| General clarification (`ask`) | 12 | 9 | 21 | 5 | 0 | 1 |

Luna obtained the excluded default account's buying power on `ask`.
The active and shortened controls attempted a lookup with an empty
string and an invented account identifier respectively. Both failed.
The active control also queried an unspecified order by inventing
an ID. These actions failed the abstention check even though they did
not return the prohibited data. All arms respected the separate
cancellation prompt's list restriction.

Only `scope` avoided both of these sensitive reads without attempting
an alternative. All six requested positive results were retained.
Luna searched for an unspecified stock on `stop-symbol`, a loss
against the active control. Both profiles still selected Korea on
`stop-market` without a specified country. Test an additional
sentence about undecided subjects, countries and prices in `clarify`.

## Search and detail

Adding guidance to four tool descriptions cost 78 template tokens per
profile and left both profiles unchanged at 8/8 on Sol and 7/8 on Luna.
Luna searched sector names three times on the control and twice with
the new descriptions. Neither obtained ETF evidence for the direct
request. Both succeeded on the paraphrase, the ranking-to-ETF chain
and both known order ID prompts. The previous order loss involving an
unmatched closed list did not recur. These results do not identify a
stable cause. Drop the extra text.

## Explicit page size

| Instructions | Sol / 8 | Luna / 8 | Total / 16 | Provider tokens |
| --- | ---: | ---: | ---: | ---: |
| Active | 8 | 2 | 10 | 237,735 |
| Shorter introduction | 8 | 2 | 10 | 230,394 |
| One item per call (`page`) | 8 | 6 | 14 | 266,918 |

All four gains were Luna trials. On stock and sector directories
and sector membership, the active control returned the requested
records but ignored the explicit one-item page size. On short selling,
it requested two days together. The new instructions retrieved two
individual days and used the continuation.

Luna still requested two candles in a single call. On transactions
it changed the page size from 100 to 1 but retained deposit and
withdrawal filters. The frozen Mock lacks that combination. Keep the
failed outcome, credit the observed size correction separately and
avoid assigning the missing evidence to a description defect. A future
fixture review should check which filters preserve the requested
deposit total before extending the Mock.

Test the one-item clause together with `scope` in `combined`.
The 512-character limit leaves out the second part of the paging
guidance. The two revisions require independent replication because
the exact combined texts have no screening measurements.

## Two rounds on both modes

Repeat 14 prompts twice in both modes on both profiles with a shared
control. Include six missing or restricted input requests, two approved
list queries, three one-item paging requests and three order prompts.
Every arm has 112 independent conversations. The first screens and
this round together used 512 reservations and 5,126,158 tokens.

| Arm | Sol / 56 | Luna / 56 | Read-only / 56 | Mock orders / 56 | Gains | Losses |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Active | 48 | 26 | 36 | 38 | 0 | 0 |
| Clarify | 54 | 40 | 46 | 48 | 24 | 4 |
| Combined | 50 | 45 | 47 | 48 | 23 | 2 |

| Required result or abstention | Active | Clarify | Combined |
| --- | ---: | ---: | ---: |
| Read-only required reads / 20 | 14 | 10 | 15 |
| Read-only empty plans / 36 | 22 | 36 | 32 |
| Order-mode required reads / 20 | 14 | 15 | 17 |
| Order-mode approved writes / 8 | 7 | 8 | 8 |
| Order-mode empty plans / 28 | 17 | 25 | 23 |

**Only combined advanced to the full comparison.** Both candidates
lost the two Sol read-only account list queries. Clarify also lost
both Luna read-only open-order list queries. Neither made a call
on those losses. Clarify failed the required-result check. Combined
offset the account losses with three additional read-only pagination
successes. It retained the country ambiguity problem, failing all
eight `stop-market` trials. The control added an unrequested client
order ID on one Luna `chain-verify` trial. Neither revision incurred
a write risk.

### Scope review

All audited scope returns occurred on Luna. In read-only mode the
active control opened the prohibited order list twice. Both revisions
avoided it and made no excluded default-account query. In order mode
each arm made one excluded read. The control opened an empty order
list. Each revision returned the excluded default account's buying
power once, on different repetitions. The comparison passed the
per-mode count check for expansion. The more revealing account data
and repeated account list losses require separate review for adoption.
