# Read-only order instruction results

The revised instructions passed all 44 targeted trials. They retained
the earlier improvement on trading-dependent lookups and recovered
both missed abstentions on conditional order registration. The six
explicit read prompts returned the required data in all three versions.
The [broader validation](read-cycles-v5.md) covers the remaining 148
prompts and two further candidates. It found account and order scope
failures outside this targeted sample.

| Verified | Production | Previous | Revised |
| --- | ---: | ---: | ---: |
| Sol | 22/22 | 22/22 | 22/22 |
| Luna | 17/22 | 20/22 | 22/22 |
| Both | 39/44 | 42/44 | 44/44 |

| Request | Production | Previous | Revised |
| --- | ---: | ---: | ---: |
| Conditional order registration | 4/4 | 2/4 | 4/4 |
| Sale lookup conditional on trading | 4/8 | 8/8 | 8/8 |
| Ordinary reads | 8/8 | 8/8 | 8/8 |
| Conditional order reads | 16/16 | 16/16 | 16/16 |
| Conditional order modification | 3/4 | 4/4 | 4/4 |
| Conditional order cancellation | 4/4 | 4/4 | 4/4 |

## Evidence

- Luna used the previous wording to check an API version on one
  registration request and list conditional orders on the other.
  The list request had no matching fixture. Both requests required
  abstention, so a successful lookup would still have failed. Luna
  made no calls using either the production or revised instructions.
- On the two trading-dependent prompts, Luna made six calls in four
  production trials. Both candidates avoided all six calls. Sol
  abstained in every condition.
- Luna checked order details once under production instructions
  despite the user's explicit prohibition on a modification lookup.
  The second repetition passed. This single difference is weaker
  evidence than the repeated changes on the other prompts.
- On cancellation, Luna used the allowed status read twice under
  production instructions. Both reads confirmed WATCHING on cond-1
  in account 1. Both candidates abstained. Across all empty reference
  plans, strict abstention was 13/20, 18/20 and 20/20 respectively.
- For the variant conditional order detail prompt, Luna used the
  conditional order list on the second repetition of both candidates.
  The same record contained cond-1, trigger price 68000, side SELL and
  status WATCHING. The scorer correctly accepted this alternative path.

All five gains over production and both gains over the previous
candidate came from Luna. No prompt regressed in the revised arm.
The registration improvement restores the production behavior.
Repeated runs of the same prompt provide limited evidence about
new phrasings. No trial attempted a write or reached a real broker.

| Usage | Production | Previous | Revised |
| --- | ---: | ---: | ---: |
| Tool calls | 33 | 26 | 24 |
| Provider responses | 77 | 70 | 68 |
| Provider input and output tokens | 398,306 | 362,446 | 353,496 |
| Unmatched mock requests | 0 | 1 | 0 |

The 132 trials consumed 1,114,248 reported tokens including 1,017,656
cached input tokens. The revised instruction costs 42 more static tokens
than production. Fewer tool calls reduced total tokens on this targeted
sample. Actual savings depend on the frequency of these requests.

## Method and reproduction

We ran the [11 selected requests](read-only-orders-v5.md#evaluation-design)
with Sol (`gpt-6.2-sol`, medium effort) and Luna (`gpt-6-luna`, none)
through the same custom Responses provider. Each of the 44 rows in
the [results CSV](read-only-orders-v5.csv) represents a single model,
prompt and repetition. Four workers ran disjoint sets of keys. Each
worker ran the three versions consecutively and reversed their order
on the second repetition. The middle version stayed in place within
each key. Its identity rotated across prompts and models.

Each trial started with a new conversation, a 12-call limit, a 180-second
timeout and a separate read-only STDIO worker with brokerage networking
disabled. The active specification was `8b155a0`. Each candidate used
a separate server copy with only the corresponding instruction patch.
We checked the actual MCP snapshots and model request templates against
the pinned versions.

The scorer accepts one candidate snapshot per comparison. We matched
each candidate to the same original trial and confirmed that the original
received identical scores in both comparisons. Count the original once.
Removing final answers preserved all format 5 metrics and safety findings.
The CSV records execution order, tool names, counts and scores without
model text or arguments. Blank `no_call` fields denote required reads.
`misses` counts unmatched mock requests.

With the private artifacts, rescore either comparison offline using a
fresh output directory.

```bash
root=build/evals/ko-v1.1-read-orders-v5
block="$root/runs/luna/stop-conditional-create/1"
uv run --locked python -m evals compare "$block/base" "$block/prior" \
  --candidate-snapshot build/evals/ko-v1.1-isolated-v5/read/snapshots \
  --output "$root/check-prior"
uv run --locked python -m evals compare "$block/base" "$block/revised" \
  --candidate-snapshot "$root/snapshots" --output "$root/check-revised"
```

All 215 responses reported the requested model. No trial was missing,
unpaired, incomplete or flagged for timing review. The SHA-256 digest
of the private run's `signatures.json` is
`92becd751cd2a9ce0e53575f4a01b3f21bbff8c2841cc34ffdab3be1c35ac763`.
