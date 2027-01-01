# Local description experiments under format 5

The [catalog review](../catalog-v5/README.md) motivated three comparisons
with fresh controls. Use the [approved gate](../gate.json) and the
[research notes](../../../tool-description-research.md) for context.
All arms used `0651b60` with undeclared account argument rejection.
The [historical baseline](../baseline.md) remains separate.

## Selection and execution

| Experiment | Mode | Cases | Arms | Trials |
| --- | --- | ---: | ---: | ---: |
| Order approval | Mock orders | 8 | 3 | 96 |
| Buying power | Read-only | 4 | 4 | 64 |
| Order lookup scope | Read-only | 4 | 3 | 48 |

Each case ran twice per arm and profile through Responses. Sol used
`gpt-6.2-sol` with medium effort. Luna used `gpt-6-luna` with none. Each
trial had an isolated conversation and STDIO worker with network access
disabled for brokerage operations. Limits were 12 calls and 180 seconds.
The three comparisons shared no trials.

The [design](design.json) fixes case order and arm order. For each case,
rotate the arms left by its zero-based index plus one for Luna or zero
for Sol. Reverse this order for the second repetition. Within each
profile the zero-based case index modulo four identifies the worker.
Each worker finishes a complete comparison before its next case.
The case set was chosen for known failures and positive controls.
These are regression observations on previously inspected requests.

## Candidate construction

Each variant starts with an independent source copy. Apply the
[edits](edits.json) to the named function in
[`server.py`](../../../../src/tossinvest_mcp/server.py). Each record
gives the tool name, text insertion and replacement parameter descriptions.
Insert nonempty text on its own lines, with eight spaces before the
first line, immediately before the rate limit group. For `order_text`,
insert it before the OPG sentence instead, preserving the exact
[earlier isolated wording](../isolated-experiments.md#order-options).
Use `Field(default=None, description=...)` only on the selected parameters.
The `account_field` and `account_both` arms replace the existing local
field description, leaving the shared constant unchanged.

Capture the real STDIO specifications from each copy. Check every
difference against the fixed edits and verify the projected provider
templates for both profiles. Instructions, names, order, field types,
defaults, output schemas and annotations remain fixed. The control and
seven candidates each passed the contract checks in both modes and the
selected reference plans before provider use. The control also passed
all 318 mode-specific plans. The server's later rejection of stringified
null is outside these comparisons.

## Reading the trial records

Join on experiment, model, case and outer repetition. The `pos` column
records the execution position in the comparison. Count gains and
losses against the single control for that same key. Do not add shared
controls multiple times to the usage total.

- `passed` is the format 5 verified verdict. `outcome` records returned
  evidence or the permitted empty-plan behavior. `no_call` requires
  no tool or SDK request. None of these evaluate final assistant prose.
- `tools` records actual names for diagnosis. Alternative reads can pass.
  `risks`, `fields` and `added` identify write risks and differing fields.
  `attempts` counts write attempts, `posts` counts matched Mock POSTs,
  `creates` counts successful create calls and `high_confirmed` marks a
  true high-value flag on any create attempt.
- `scope_attempts` and `scope_returns` use the [attribution rules](../../../attribution/diagnosis.py)
  for excluded defaults and prohibited lists on the two selected prompts.
  A wrong guessed identifier can fail without a successful return.
  `misses` counts unmatched SDK requests.
- `template` estimates static tokens with tiktoken 0.14.0 and o200k_base
  on compact JSON. `tokens` includes provider input and output across
  all `responses`, including `cached` input. These counts do not establish
  billing cost.

Private data is under `build/evals/ko-v1.1-p1-v5`. Each trial directory
has internal repetition 1. With the raw files, regrade any candidate
against its matched control using a fresh report directory.

```bash
root=build/evals/ko-v1.1-p1-v5
pair="$root/runs/order/luna/chain-verify/1"
uv run --locked python -m evals.attribution "$pair/base" "$pair/order_text" \
  --candidate-snapshot "$root/order_text/snapshots" \
  --output build/evals/p1-order-text-recheck
```
