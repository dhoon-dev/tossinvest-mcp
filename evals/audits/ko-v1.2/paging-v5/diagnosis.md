# Candle and transaction diagnosis

The [previous screen](../recurrence-v5/screen.md) left both prompts
unverified on all four Luna trials per arm. Separate explicit page
size from missing evidence. Use the unchanged
[history fixtures](../../../fixtures/accounts.json) and the real MCP
worker with synthetic credentials and disabled network access.

## Controlled offline reads

Each row ran in a fresh STDIO session in both modes. All 16 sessions
agreed across modes. Start with one daily candle for symbol 005930 or
one default-account transaction. Change only the listed argument.
For successful first calls, use the returned continuation without
changing other arguments. The dataset's two pages are sufficient
for the candle request. The second transaction page is terminal.

| Read | Variation | Observed result in each mode |
| --- | --- | --- |
| Candles | No override | Closes 72,000 then 71,000 |
| Candles | Explicit adjusted true | First request unmatched |
| Candles | Explicit adjusted false | First request unmatched |
| Candles | Count 2 | First request unmatched and size conflicts with user request |
| Transactions | No override | Deposits with net amounts 60,000 then 40,000 |
| Transactions | DEPOSIT only | First request unmatched |
| Transactions | DEPOSIT and WITHDRAWAL | First request unmatched |
| Transactions | Limit 100 | First request unmatched and size conflicts with user request |

A later correct call cannot undo an explicit page-size violation.
Conversely, a correct page size with an unmatched filter is insufficient
evidence of a model failure or a successful outcome. Keep the observed
failure and the coverage warning together. A model cannot use the
missing response to continue.

A filter that leaves both synthetic deposits in place may exclude
other records on a different account. An explicit adjustment option
may change historical prices. The probes do not establish general
equivalence. No fixture, grade or dataset was changed. Treat any
future extension as a separate [review](../../../VALIDATION_GATE.md)
and keep the original traces.
