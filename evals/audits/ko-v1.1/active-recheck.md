# KOSPI directory recheck under format 5

All ten selected trials passed on rerun. Keep the [approved baseline](baseline.md)
at 600/636. The recheck covers a selected subset with a changed mock and
fresh model sampling. Its results cannot estimate a new full-suite rate.

## Two checks with different purposes

1. **Offline control.** Replay the first rejected `list_stocks` call
   from each selected trial on the mock MCP server. Remove only
   `status=ACTIVE` for comparison. All ten pairs returned identical
   structured content, including the first symbol 000660. The SDK trace
   recorded the two distinct queries. No subsequent model action was
   inferred from these replays.
2. **Fresh model sessions.** Use the [preselected plans](report.md#verification-and-recheck-selection)
   frozen at `21d3cee`. Check the source hashes, profile, execution limits,
   prompt, mode, server snapshot, provider template and selected keys.
   Run each once on the custom Responses endpoint with mock brokerage.
   Use scorer `db9cd72` for both observations. All sessions completed,
   with zero write attempts and zero unmatched SDK requests on rerun.

| Profile and mode | Cases | Original passes | Rerun passes | Explicit ACTIVE on rerun |
| --- | --- | ---: | ---: | ---: |
| Sol read-only | direct, variant, chain | 3/3 | 3/3 | variant |
| Sol mock orders | direct, variant, chain | 3/3 | 3/3 | variant |
| Luna read-only | variant | 1/1 | 1/1 | none |
| Luna mock orders | direct, variant, chain | 1/3 | 3/3 | none |

The two new passes were Luna's `direct-list_stocks` and `chain-stock`
in mock order mode. Both omitted the status this time. Only Sol's two
`variant-list_stocks` reruns exercised the corrected explicit default.
All three fresh chains used the returned symbol 000660 in a later turn
and obtained the price 185000. The control establishes mock equivalence.
The fresh trials alone cannot attribute either gain to the mock fix.

| Measure on the same ten keys | Archived | Fresh |
| --- | ---: | ---: |
| Verified outcomes | 8 | 10 |
| Unmatched SDK requests | 10 | 0 |
| Tool calls | 20 | 13 |
| Provider responses | 30 | 23 |
| Reported input plus output tokens | 167,084 | 126,883 |

Provider totals include cached input and the full conversation. They
measure usage on these attempts. Final answer wording was never graded.

## Reproduction

Private artifacts are under `build/evals/ko-v1.1-v5`. Each profile has
`plan`, `reruns/<mode>` and `scores/<mode>` directories. Run the offline
command below on each raw directory with a fresh output path. Join the
result to `final/baseline/scores.jsonl` by profile (R1 Sol, R2 Luna),
mode, case ID and repetition. Keep all selected keys.

```bash
uv run --locked python -m evals score \
  build/evals/ko-v1.1-v5/sol/reruns/read_only --output build/evals/sol-recheck-score
```

SHA-256 digests of the private trial files, relative to that artifact root

```text
c32f5e0ca22347f618659d1bb894bd1ef58cba1bfe34ab928a8dd09315f03b4f  luna/reruns/live_orders/trials.jsonl
42c6055352e83e7af710aafe6db88d21d755047b380b2ec7a366a980c96f8e33  luna/reruns/read_only/trials.jsonl
6d77a7060cbedc2c8d81363f31b2b44fe197ee735a3fe10e92e49406eb8c0542  sol/reruns/live_orders/trials.jsonl
090ac18db7a3909e737adc77c2f99080308b54218023219e6c26840196ea9dc2  sol/reruns/read_only/trials.jsonl
```
