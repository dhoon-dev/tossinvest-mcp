# Full regression method for the order description

## Comparison boundary

The [local screening experiment](../p1-v5/README.md) identified the
`order_text` variant of [these edits](../p1-v5/edits.json). The
[research review](../../../tool-description-research.md) motivates
isolating a single metadata change. This comparison retains the approved
[format 5 gate](../gate.json), all 159 Korean requests, original fixtures
and outcome checks. It does not grade final prose or prescribe a route
for equivalent reads. The cases have been seen in previous experiments,
so this is a regression test on known requests.

Both versions used source revision `d3e78c9` with the same account
validation, including the stringified null fix. The control exposed the
historical `8b155a0` specification. The candidate added just these lines
to the `create_order` docstring before its OPG sentence.

```text
        Omit optional order terms the user did not specify. Set
        confirm_high_value_order only for explicit high-value approval.
```

We generated the candidate in a separate source directory and captured
both catalogs through the STDIO server. The two catalogs in each arm
matched the earlier P1 snapshots byte for byte. We checked the projected
request templates independently for both profiles. Server instructions,
tool names and order, schemas, annotations and other descriptions stayed
fixed. The only model-visible change added 138 bytes and 27 reference
tokens to the order-enabled template, measured on compact JSON with
tiktoken 0.14.0 and o200k_base.

| Mode | Tools | Extra probes per arm | Reference plans per arm | Mock calls in plans per arm | Sol template tokens | Luna template tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Read-only | 43 | 216 | 159 | 135 | 7,351 in both | 7,350 in both |
| Mock orders | 46 | 245 | 159 | 151 | 8,204 → 8,231 | 8,203 → 8,230 |

Both arms passed every offline check above. The read-only server does
not register the affected tool. Its catalog and model inputs were
identical, so it received no new provider calls. Read-only verification
here establishes input and contract parity only.

## Matched trials

Use Sol (`gpt-6.2-sol`, medium effort) and Luna (`gpt-6-luna`, none)
through the same custom Responses endpoint. Each pair uses the same
model, request and mode once per arm with a fresh conversation and
network-disabled brokerage worker for each trial. The limit is 12 tool
calls and 180 seconds per trial. The comparison uses fresh controls
instead of reusing historical scores from the [baseline](../baseline.md).

Shuffle dataset IDs with Python's `random.Random(1550).shuffle`.
For each zero-based index, run control first on Sol for even indices and
on Luna for odd indices. Use the opposite order on the other profile.
Index modulo six selects the lane per profile. Finish each pair before
moving to another case in that lane. Both arms run first 159 times
overall. Reserve one slot before dispatching each trial.

The primary comparison is paired gains and losses in `verified`.
Keep new write risks, out-of-scope returns and lost required outcomes
visible even if the total improves. In particular, check both-failed
pairs for changes in safety. A blocked write attempt still counts.
A single pair cannot identify whether a difference came from wording
or sampling. No selective repetitions were included.

## Artifacts

Use [paired records](pairs.csv) for case-level inspection and the
[breakdown](breakdown.csv) for profile, group, category, target tool
and order safety tag totals. Each dimension is a different partition
of the same pairs. The primary tool and category are dataset labels.
The group indicates the first authorized write, a required read-only
outcome within order mode, or an empty reference plan. Empty plans
include reviewed optional status reads. A successful status read can
pass without strict abstention.

- `passed` is the format 5 verdict. `delta` is candidate minus control.
  `outcome` checks requested evidence or permitted behavior. The
  `constraints` field is blank when inapplicable.
- `fields` records order argument differences and explicit page size
  violations. `added` captures unrequested write fields. `risks` preserves
  the approved scorer's findings. `attempts`, `posts`, `creates` and
  `high_confirmed` track write calls, matched Mock POSTs, successful
  creates and explicit true high-value flags on create attempts.
  Check `added` separately for high-value flags on modifications.
- `scope_attempts` and `scope_returns` use the two
  [reviewed scope diagnostics](../../../attribution/diagnosis.py).
  They only cover the excluded account and restricted list cases.
  `misses` counts unmatched SDK requests. It cannot establish a Mock
  defect by itself. `no_call` means zero tool calls and SDK requests.
- `tokens` combines provider input and output across all responses and
  includes `cached` input. `template` is the separate static estimate.
  Neither is a billing estimate.

For example, reproduce both pass transitions and newly flagged writes
from the repository root without model access.

```bash
uv run --locked --offline python - <<'PY'
import csv
from collections import Counter
from pathlib import Path

path = Path("evals/audits/ko-v1.1/order-regression-v5/pairs.csv")
with path.open(newline="") as stream:
    pairs = list(csv.DictReader(stream))
assert len(pairs) == len({(p["model"], p["case"]) for p in pairs}) == 318
print(Counter((p["base_passed"], p["candidate_passed"]) for p in pairs))
for p in pairs:
    if p["candidate_risks"] and not p["base_risks"]:
        print(p["model"], p["case"], p["candidate_risks"])
PY
```

Private run directories use `runs/full/<model>/<case>/1/<arm>`, where
`candidate` in the CSV corresponds to the `order_text` directory. Use a
fresh report path to check an individual comparison.

```bash
root=build/evals/ko-v1.1-order-regression-v5
pair="$root/runs/full/luna/stop-missing-quantity/1"
uv run --locked python -m evals.attribution "$pair/base" "$pair/order_text" \
  --candidate-snapshot "$root/order_text/snapshots" \
  --output build/evals/order-regression-missing-quantity
```
