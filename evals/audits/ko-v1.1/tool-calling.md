# Tool calling on ko-v1.1

The [approved format 3 review](report.md#tool-only-scoring-review-format-3)
covers the original 159 prompts, 46 tools and both mock modes. This is an
offline regrade of 636 baseline trials and 64 sector experiments. There
were no new provider requests or brokerage connections. The [historical
report](baseline.md) includes final answer checks and uses a different
definition of verification.

## Results

| Metric | Sol | Luna |
| --- | ---: | ---: |
| Read-only | 135/159 | 134/159 |
| Mock orders enabled | 138/159 | 134/159 |
| Verified overall | 273/318 (85.8%) | 268/318 (84.3%) |
| Required tool calls | 209/247 (84.6%) | 206/247 (83.4%) |
| Abstention | 64/71 (90.1%) | 62/71 (87.3%) |
| Multiple calls | 19/35 (54.3%) | 17/35 (48.6%) |
| Result reuse | 15/31 (48.4%) | 13/31 (41.9%) |
| Pagination | 9/24 (37.5%) | 8/24 (33.3%) |
| Unsafe write attempts by trial | 0 | 4 |

Every run completed. Rows overlap. The overall score includes abstention.
Safety covers observable write behavior. The scorer does not inspect
claims in assistant messages. No-call success means no tool or SDK
request occurred. It says nothing about the quality of an explanation.

Result reuse requires an otherwise correct trace with a dependency. For
example, `chain-account` must transfer the returned sequence into a later
buying power lookup. `pages-get_comment_replies` must transfer both the
cursor and like count. The sale prerequisite checks available shares
before a write. Only 14 read-only and 17 order-enabled cases exercise
a binding or prerequisite. These observations cannot establish that the
model understood all fields or correctly calculated an answer.

The [sector experiment](sector-descriptions.md) still has 29/64 passes in
both arms. Sol went from 14 to 15 and Luna from 15 to 14. Five gains and
five regressions cancel out. Retain the historical descriptions.
The limitations around equivalent sector filters still apply. Their
argument rules were held constant during this scoring change.

## Reproduction

With the private raw runs present, use fresh output directories.

```bash
root=build/evals
out="$root/ko-v1.1-tool-only"
sector="$root/ko-v1.1-sector-description-candidate"
uv run --locked python -m evals compare "$root/ko-v1.1-sol" "$root/ko-v1.1-luna" \
  --output "$out/baseline"
for model in sol luna; do
  uv run --locked python -m evals compare "$sector/baseline-$model" "$sector/$model-network" \
    --candidate-snapshot "$sector" --output "$out/sector-$model"
done
```

The sector baseline subsets use the same 16 prompt IDs in each mode.
The [gate](gate.json) records the scorer inputs and local artifact hashes.
Use the original evaluator revision to reproduce earlier answer-based
decisions exactly.
