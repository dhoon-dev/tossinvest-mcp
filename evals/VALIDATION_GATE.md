# Evaluation dataset validation gate

Every new or modified evaluation dataset version must pass this gate before a
model baseline, regression run or Tool specification change is accepted.

An unchanged dataset may be reused only after its recorded SHA-256 digest and
snapshot commit still match. Adding or changing a prompt, expected plan, rubric,
fixture or scorer starts a new validation cycle.

## Required checks

### 1. Static validation

Run the schema, duplicate, category, tool coverage and reference-plan checks.

```bash
uv run --locked python -m evals dataset --dataset evals/datasets/ko-v1.jsonl
```

This is a hard gate. Invalid schemas, duplicate prompts, missing tools, invalid
bindings or read-only write plans fail the version.

### 2. Mock replay

Replay every reference plan in both modes in fresh Mock sessions.

```bash
uv run --locked python -m evals dataset \
  --dataset evals/datasets/ko-v1.jsonl \
  --replay --output build/evals/<version>/replay
```

Every planned call, binding, evidence value, terminal error and pagination path
must pass. A replay failure is a hard gate.

### 3. Coverage audit

Record tool, category, tag and input-parameter coverage against the previous
version. Direct and variant coverage does not prove optional-parameter coverage.
Missing coverage is a warning for an existing baseline and a release blocker
when the report claims complete parameter coverage.

### 4. Independent semantic audits

Use separate agents for semantic intent/reference plans, trace and parameter
coverage, and Korean ambiguity/order safety. Agents must not edit the dataset.
Record their case-level findings and keep the dataset frozen during the audit.

Agent agreement is calibration evidence. It is not ground truth. Any disagreement
or safety finding requires adjudication.

### 5. Human adjudication

Review only the flagged cases and safety edge cases. The primary artifact is the
tool trace and structured result. Exclude final assistant messages from tool
evaluation. Keep strict abstention as a diagnostic on every empty plan.
Allow optional reads only after reviewing the exact case, mode, subject,
account, returned status and SDK evidence. Require observable turn order
to credit result reuse and verify dependent writes. An equivalent read path
can satisfy the requested outcome independently of the reuse diagnostic.
Retain blocked or erroneous write attempts as findings.

### 6. Freeze and baseline

Freeze the dataset digest, scorer version, snapshot commit, dependency lock hash,
agent reports and adjudication result in a versioned directory. Only a green gate
may start a new model baseline. Never mix scores from different dataset versions.

## Current `ko-v1` status

- Static validation passed for 154 cases, 46 tools and 13 categories.
- Mock replay passed for 134 read-only and 146 live-order reference calls.
- Three independent audits found no high-severity semantic contradiction.
- Parameter coverage is 80 of 128 input keys. This is a documented limitation.
- Scorer edge cases and safety branches remain review items before claiming full
  semantic validity.


## Versioned ko-v1.1 review

See the [approved baseline](audits/ko-v1.1/baseline.md),
[independent review](audits/ko-v1.1/report.md#outcome-review-format-5) and
[decision record](audits/ko-v1.1/gate.json). The decision applies to the
listed input hashes. Record human approval only after reviewing the flagged
cases. The approved record must have `status` set to `pass` and
`human_adjudication` set to `approved`. Changes to the frozen inputs require
a new validation cycle. Offline replay, scoring and synthetic transport
tests remain available while review is pending.

## Versioned ko-v1.2 review

The [high-value modification review](audits/ko-v1.2/report.md)
covers 161 requests and the shared changes to Mock and write checks.
The [decision](audits/ko-v1.2/gate.json) is independent of the
ko-v1.1 decision. Freeze each dataset with its own fixture dependencies,
report and source hashes. Verify both versions when shared checks change.
Preserve the ko-v1.1 baseline and compare only runs from the same version.

## Versioned ko-v1.3 review

The [extension review](audits/ko-v1.3/report.md) records 23 new
requests, four changed scenarios, 368 replayed plans and complete
non-null reference key coverage in both modes. Its separate
[decision](audits/ko-v1.3/gate.json) records human approval for four
Mock order cases, eight account reads, eleven market reads and four
extended Mock scenarios. Use ko-v1.3 for new campaigns and manual model
CI. Compare only matching versions. Approval does not establish a model
baseline or change the active MCP catalog.

Shared implementation changes were checked against the decisions at
`401edc6` (recorded as `96ea043`). Both older replay reports matched exactly.
Regrading the 636 historical ko-v1.1 trials and 644 active ko-v1.2
control trials preserved each verified verdict and write finding.
The older decisions keep their prior scope. They confer no approval
on new requests. See [the maintenance workflow](MAINTENANCE.md).
