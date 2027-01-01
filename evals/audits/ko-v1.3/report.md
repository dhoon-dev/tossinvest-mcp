# Korean input coverage review

This extension keeps the historical [ko-v1.2 comparison](../ko-v1.2/report.md)
separate. Its 161 prompts are unchanged. The new suite contains those
prompts and 23 more. Four inherited rows use the new state for explicit
candle adjustments and filtered deposits. Both transaction amounts now
require evidence of their deposit type.

## Three independent reviews

- Intent and reference evidence. The first draft combined an amount
  order with DAY, which the locked SDK forbids. Split the amount and
  quantity cases. The filtered ranking originally returned a stock
  with an active investment caution. Use 000660 with consistent prices.
  Restored the original three default-account expectations after editing
  their counterparts. The final review accepted all 23 additions and
  all four changed scenarios.
- Coverage and SDK exchanges. Check explicit inclusive cutoffs and
  user-provided cursors, preserve creation-date filters and permit
  equivalent conditional status results only for the requested account.
  The account 7 transaction page is terminal. Independent replay
  accepted the changed plans and all five alternate paging forms.
  Omitting any of the 82 supplied arguments failed verification.
- Ambiguity and order safety. All four authorized writes specify the
  account, exact terms and consent and forbid lookups when unavailable.
  Separate the amount buy from the DAY buy. Check the SDK POST for
  the approved operation. Independent checks rejected 72 write
  mutations and 16 missing or incorrect account variants. No additional
  optional reads are authorized.

These were agent reviews. The [integration tests](../../../tests/test_eval_dataset_v13.py)
recheck argument omissions, wrong accounts, missing and repeated writes,
order terms, cross-account substitutions and bounded Mock variants.
The [SDK order documentation](https://github.com/dhoon-dev/tossinvest-openapi)
and installed public OrderCreateRequest model define the amount constraint.

## Frozen scope

| Mode | Tools | Non-null reference keys | Planned calls | Empty plans |
| --- | ---: | ---: | ---: | ---: |
| Read-only | 43 | 110/110 | 154 | 47 |
| Mock orders | 46 | 128/128 | 175 | 31 |

All 368 plans replayed offline. A key used once does not establish
coverage of every enum, combination, failure, account or alternative
path. The two candle pages assume no adjustment event. Both deposit
records survive these filters only in the synthetic history. The new
state is unavailable to historical model runs. See the [decision](gate.json)
before spending quota. No live order or new model baseline is part
of this review.
