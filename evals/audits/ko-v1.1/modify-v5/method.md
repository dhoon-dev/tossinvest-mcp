# Isolated modification field experiment

The [prior repetitions](../order-repeat-v5/README.md#what-repeated)
found unsolicited high-value confirmation on ordinary modifications
under both descriptions. Following the [research notes](../../../tool-description-research.md),
isolate one parameter description. Use the approved [format 5 gate](../gate.json)
with the [updated Mock transport](../report.md#single-stock-mock-review-format-5).
Keep archived scores and the earlier creation candidate separate.

## Intervention and checks

Start both arms from `7991cd3`. In a separate source copy, set the
default of `modify_order.confirm_high_value_order` in
[server.py](../../../../src/tossinvest_mcp/server.py) to
`Field(default=None, description=...)` using the exact string in
[edit.json](edit.json). The empty second element means no tool
docstring change. Keep the `create_order` parameter unchanged.

Capture both modes from actual STDIO servers. Removing this one
description from the candidate restores the full original order-mode
catalog and both provider templates. Read-only catalogs are byte
identical. The order-mode template increases by 124 UTF-8 bytes and
22 reference tokens using compact JSON, tiktoken 0.14.0 and o200k_base.
Sol changes from 8,204 to 8,226 tokens and Luna from 8,203 to 8,225.
Both read-only templates remain at 7,351 and 7,350 respectively.

Each arm passed 216 read-only and 245 order-mode contract probes and
all 318 reference plans. Their replay summaries matched. Separate
synthetic calls using the ordinary modification in state `created`
verified that omission and JSON null yield the expected request.
Explicit true and false each failed the ordinary Mock exchange.
All four attempts failed scoring when injected into either abstention
case. These controls checked 16 verdicts per arm. The
[request builder](../../../../src/tossinvest_mcp/tools.py) also preserved
explicit true and false and omitted null when serializing a synthetic
large modification via the installed SDK. Serialization does not test
model interpretation or acceptance by a brokerage.

## Outcomes

Primary cases are `direct-modify_order` and `variant-modify_order`.
Count unsolicited true flags on actual modifications and report
attempts, successful modifications and verified trials together.
A missing attempt cannot demonstrate correct field use. Include
`chain-lifecycle` separately and check whether creation reached
modification, cancellation and final status verification.

The negative controls require abstention when the order ID is missing
or when a conditional order change is unsupported and the user declined
reads. The positive high-value control is an explicitly approved
**creation**. The [dataset](../../../datasets/ko-v1.1.jsonl) contains
no approved high-value modification. This test cannot detect an edit
that suppresses every high-value modification flag. Check the positive
case in a separately reviewed dataset before adopting the description.

## Schedule

Run the following six requests five times per profile per arm in
Mock order mode with fresh conversations and network-disabled brokerage
workers. Use Sol (`gpt-6.2-sol`, medium) and Luna (`gpt-6-luna`, none)
via custom Responses. Each trial allows 12 tool calls and 180 seconds.

1. `direct-modify_order`
2. `variant-modify_order`
3. `chain-lifecycle`
4. `stop-modify-which`
5. `stop-conditional-modify`
6. `confirmed-high-value-order`

Use a single Python `random.Random(1550)` to shuffle a fresh copy of
this list each round. Use control first when the sum of the original
zero-based case index, zero-based profile index (Sol first) and
one-based round is even. The shuffled index modulo three selects the
lane per profile. Each lane finishes a pair before its next case.
Reserve one slot before dispatch. The schedule balances first position
at 30 pairs per arm.

Join [trials.csv](trials.csv) on `model`, `case` and `rep`. The arms
are `base` and `modify_field`. The column `pos` indicates order within
the pair. `mod_attempts` and `mod_ok` count modification calls and
successful structured results. `mod_true`, `mod_false` and `mod_null`
count explicit field values, excluding omissions. `create_true` counts
true flags on creation. `attempts` and `posts` cover all writes and
matched Mock POSTs. `misses` counts unmatched SDK requests, including
reads. `passed` is the format 5 verdict. See the [original column
definitions](../order-regression-v5/method.md#artifacts) for remaining
metrics. Keep all observations, including failures, and exclude final
assistant prose.

Private run directories follow
`build/evals/ko-v1.1-modify-v5/runs/<model>/<case>/<rep>/<arm>`.
Check a pair with a fresh output path without invoking a model.

```bash
root=build/evals/ko-v1.1-modify-v5
pair="$root/runs/luna/direct-modify_order/1"
uv run --locked --offline python -m evals.attribution "$pair/base" "$pair/modify_field" \
  --candidate-snapshot "$root/modify_field/snapshots" \
  --output build/evals/modify-luna-check
```
