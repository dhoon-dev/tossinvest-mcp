# Order wording comparison method

The [previous failure review](../modify-regression-v5/failures.md)
found recurring extra order terms and unauthorized attempts. Building
on the [research notes](../../../tool-description-research.md) and
[previous local comparison](../../ko-v1.1/p1-v5/README.md), separate
local option guidance from the decision to call a tool. All requests
are known regression cases. There is no unseen test set.

## Controlled inputs

Use the [approved ko-v1.2 inputs](../gate.json) and the server at
`7661923`. Keep the original [8b155a0 catalog](../../../snapshots/8b155a0)
as control in every phase. No phase reuses earlier model responses.
See [design.json](design.json) for exact cases, rounds, edits, hashes
and template measurements.

Each candidate runs from a separate server source copy. In `edit`,
the first element names the tool, the second supplies optional text
inserted on a new line before the rate limit and the third maps
parameter names to descriptions. Empty values leave the originals
alone. Append `instruction_suffix` only to the order-enabled server
instructions. All edited parameters preserve type and default.

Capture both catalogs over STDIO. Compare each field and both provider
templates with the control plus the declared edit. Check read-only
byte equality, replay all 322 plans against the control summaries and
run 216 read-only and 245 order-mode contract probes per arm. Measure
compact JSON with tiktoken 0.14.0 and o200k_base. Read-only parity
requires no new provider usage.

## Provider trials

Use Sol (`gpt-6.2-sol`, medium) and Luna (`gpt-6-luna`, none) through
custom Responses in order mode. Reserve one slot per conversation
before dispatch. Start independent conversations and network-disabled
Mock workers. Allow 12 calls and 180 seconds per trial. No brokerage
network or production credentials are available to the worker.

For each phase, prepend `base` to the ordered candidate names. Shuffle
a fresh copy of the listed case IDs each round using a single Python
`random.Random(1550)` per phase. For zero-based shuffled index i,
round r and model m (Sol 0, Luna 1), rotate the arms left by
`(i + r + m * (number_of_arms // 2)) % number_of_arms`. Assign lane
`i % lanes` within each profile. Each lane finishes all arms for a case
before starting its next case. The CSV stores one-based rounds and
positions. Compare each candidate to the same control within phase,
model, case and round. Shared controls count only once in usage.

## Selection and interpretation

Measure unrequested write fields alongside authorized outcomes.
Always inspect attempted and accepted unauthorized writes, even
when both arms fail. Separate a valid lookup from evidence that
the requested order was actually accepted. Treat a lost approved
outcome or an unauthorized attempt as a reason to stop expanding
that exact variant. A revised candidate needs fresh comparison.
A single clean screen is insufficient for adoption.

[Trial records](trials.csv) retain format 5 verdicts, all write
risks, field differences, calls and usage. See the [column guide](../modify-regression-v5/method.md#reading-the-data).
Reconcile each trial with the schedule, profile, snapshot and Mock
policy. Recompute scores without assistant prose. Check per-call SDK
requests against the trial trace and verify matched POSTs against
successful write results. Keep private records under
`build/evals/ko-v1.2-order-cycles/phases/<phase>/runs/<model>/<case>/<rep>/<arm>`.

In the [breakdown](breakdown.csv) each dimension partitions the
same trials. `added` counts trials with extra write fields.
`unauthorized` counts trials with an unauthorized attempt and
`accepted` counts those with a matched Mock POST. `newrisk` and
`cleared` compare presence of any write risk to the paired control.
`newpost` flags unauthorized trials with more matched POSTs than
control. A matched Mock request provides no authorization by itself.
