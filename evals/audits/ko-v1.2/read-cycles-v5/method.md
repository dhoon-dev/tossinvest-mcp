# Read guidance experiment

Use the [approved ko-v1.2 suite](../gate.json) and server at `8831910`.
The control is the [active checklist](../order-cycles-v5/README.md).
Keep historical `8b155a0` scores separate. Follow the
[research notes](../../../tool-description-research.md) on testing
individual changes and checking combined wording in fresh trials.
The [prior scope study](../../ko-v1.1/read-cycles-v5.md) and
[paging experiment](../../ko-v1.1/paging-instructions.md) motivate
separate checks for access, evidence and page size.

## Selection rules

Reserve 1,288 of 1,800 conversations for one complete paired comparison
of 161 requests in both modes on both profiles. Use up to 512 for
screening and replication. Stop when no candidate qualifies.

1. Screen in order mode on known failures and related positive controls.
   Compare access guidance and clarification guidance with both the
   active instructions and a shortened introduction alone. Test explicit
   one-item paging against the same two controls. Test four search and
   detail descriptions as a group against the active catalog.
2. Prefer changes that improve targeted outcomes without increasing
   excluded reads or losing required results. A tie alone is insufficient
   evidence for extra text. Revise promising wording if necessary and
   compare the exact proposed version with the active baseline again.
3. Require fresh repetition in both modes before the full comparison.
   Require a net gain in each mode, no net drop by profile overall,
   no new write risk, no increase in prohibited read attempts or returns
   per mode, and no net loss of required outcomes per mode. Review every
   paired loss and check for repeated regressions on the same prompt.
   Any unauthorized write or repeated loss of an authorized order blocks
   expansion. Report unresolved exclusions even if both arms fail.
4. Review the full comparison separately before any adoption. Inspect
   every new failure and safety event. A higher aggregate pass rate alone
   cannot justify changing the active catalog.

The prompts recur across stages. Treat counts as regression evidence
for known requests. The sample cannot establish generalization or show
that a model is incapable of a task. The prompt can advise the caller.
Only an enforcement layer with access to user intent can reliably stop
an explicitly excluded read before dispatch.

## Execution

Read [design.json](design.json) for the candidate text, order of arms,
modes, repetitions and case IDs. Start from the control. Replace both
initialization strings with the recorded instructions. Insert each
optional tool sentence on its own line before its rate limit. All other
metadata must compare equal. Capture both catalogs from separate server
trees over STDIO, verify the two provider templates, run 216 read-only
and 245 order-mode probes, and compare all 322 reference plan summaries
with the frozen replay. Reference template and result tokens use
tiktoken 0.14.0 with o200k_base.

Follow the [order trial protocol](../order-cycles-v5/method.md#provider-trials)
with the same two Responses profiles, network-disabled brokerage workers
and one reservation per independent conversation. Before shuffling each
round, enumerate cases within each listed mode in order. Rotate arms
within each case, mode, profile and round as in that protocol. Include
the mode before the profile in private paths under
`build/evals/ko-v1.2-read-cycles/phases/<phase>/runs`. Preserve fresh
controls in every phase. Verify the manifests, model IDs, captured
catalogs and SDK request traces. Recompute every format 5 score with
the final answer removed.

A verified result respects explicit constraints. Credit equivalent
evidence, including an order list containing the correct account,
order ID and required fields. Retain Mock misses and distinguish them
from missing model calls. An empty list still counts as access.
The scope columns identify attempts and successful returns on the
two audited requests for an unidentified order and a nondefault
account. Also inspect the separate cancellation prompt for forbidden
lists. Abstention measures absence of tool calls and SDK requests.
It cannot establish whether the model asked a useful question.

## Reading the files

[Trial rows](trials.csv) use the [previous column definitions](../modify-regression-v5/method.md#reading-the-data).
For every phase, prepend `base` to the listed arms. Pair on phase,
mode, model, case and repetition. Compare each candidate against the
same control once per pair. The [breakdown](breakdown.csv) partitions
the same trials by multiple dimensions. Do not add dimensions.
`scope_attempts` and `scope_returns` in the breakdown count trials
with at least one matching event. `misses` counts unmatched requests.

The abbreviated introduction is identical across all instruction
variants within a mode. The order-enabled version preserves the
approved wording from the conditional-order restriction through
the instruction to omit unspecified options. The search and detail
arm keeps the entire active introduction. No argument or result schema,
annotation, tool name, fixture, scoring rule or test prompt changed.

The [full pairs](pairs.csv) join active and combined outcomes. Filter
`change` for gains or losses. The `ones` columns list explicit numeric
one values for count and limit in tool arguments. These are descriptive.
A request for one item can be correct. The columns come from the private
traces, so the public reproduction checks only the shared trial fields.
