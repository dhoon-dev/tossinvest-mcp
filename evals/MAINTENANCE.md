# Maintaining tool evaluations

Start here when a tool, SDK release, model profile or evaluation case changes.
Run commands at the repository root. Use Python 3.13+ and the locked environment.
The production server never loads evaluation credentials. Never point the
brokerage worker at an external endpoint.

## Current state

| Purpose | Input | Status |
| --- | --- | --- |
| Historical reference | [8b155a0](snapshots/8b155a0/manifest.json) | Immutable |
| Previous contract | [Order guidance](snapshots/candidate-v5-terms-checklist/manifest.json) | Historical runs |
| Previous contract | [Compact guidance](snapshots/candidate-f9f96b5e94769b7e/manifest.json) | [Both modes](audits/ko-v1.3/efficiency/README.md) |
| Current contract | [Python 3.13+](snapshots/candidate-2f556047f6b7ed28/manifest.json) | SDK 1.4.0 and extensions 0.3.0 |
| Previous regression suite | [ko-v1.2](audits/ko-v1.2/gate.json) | 161 requests per mode |
| Approved regression suite | [ko-v1.3](audits/ko-v1.3/gate.json) | 184 requests per mode |

The approved suite exercises every declared input key at least once with a
non-null value. This leaves combinations, enum variants and realistic response
diversity to inspect. The [audit index](audits/README.md) lists the historical
experiments. Review [validation requirements](VALIDATION_GATE.md) before
collecting a new baseline. Keep model scores for different versions separate.

Use ko-v1.3 alone for routine catalog comparisons. It retains all 161
ko-v1.2 requests, including the 159 from ko-v1.1. Four reference scenarios
changed, so historical scores still need their original inputs. Keep
ko-v1.1 for the original baseline and ko-v1.2 for the high-value modification
and order guidance studies. Revisit those runs when auditing a past result
or checking a shared scorer or transport change.

The current [gate](audits/ko-v1.3/gate.json) also pins three shared inputs
under older names. Keep [behavior checks](datasets/ko-v1.1-checks.json),
[account and order scenarios](fixtures/ko-v1.1/scenarios.json) and
[high-value modifications](fixtures/ko-v1.2/modify.json) available for
ko-v1.3. Their use requires no provider runs on the older suites.

## First commands in a new session

```bash
uv sync --locked --all-extras --group docs
uv run --locked python -m evals.lab impact
uv run --locked python -m evals snapshot
uv run --locked python -m evals validate
uv run --locked python -m evals dataset --dataset evals/datasets/ko-v1.3.jsonl --replay
uv run --locked pytest -q tests/test_eval*.py
```

All five checks are offline with respect to providers and brokerage APIs.
Use `--offline` on uv with a populated cache. Snapshot drift is expected
during an intentional change. Inspect it before updating any pin.
`impact` compares freshly captured STDIO catalogs with the active reference
even if older rows are stale. Use `--snapshot DIR` to inspect an exported
capture and `--version ko-v1.2` to inspect the older coverage. It reports
changed metadata and arguments, stale planned calls, uncovered keys and
missing direct and paraphrased requests per mode. `directly_affected`
includes distractors and intermediate steps. Any tool order or initialization
change puts the entire mode in `affected`. Use `impact --check` after
migration to enforce zero drift and full reference coverage.

## Change checklist

| Change | Server and Mock work | Minimum case review |
| --- | --- | --- |
| Add | Register the tool, public SDK call, annotations and output schema. Add a route, smoke arguments, exact exchange and independent expected result. | Direct request, natural paraphrase, similar-tool contrast, incomplete request and a meaningful negative example. Add a chain if it consumes or returns identifiers. |
| Remove or rename | Check both catalogs. Remove stale registration, dispatch, route and smoke entries. Preserve archived references. | Search primary subjects, calls, distractors, result bindings, optional reads and alternative paths. Retain an unsupported-intent case when appropriate. |
| Change input or default | Check required flags, enum values, bounds, account selection, serialization and omitted vs explicit defaults. | Exercise each new key with a non-null value. Test omission, an invalid value and boundary values. Mutate the subject or account while holding output data constant. |
| Change output | Record a synthetic SDK result and verify the structured MCP result and output schema. | Update evidence paths and alternate mappings. Reject missing fields and correct values attached to the wrong entity. |
| Change instructions or descriptions | Leave the active snapshot untouched and prepare a separate candidate. | Pair the affected requests with nearby controls, withheld actions and unrelated safety prompts. Check both modes. |

1. Read the public SDK method and model documentation for the pinned
   release. Inspect [server registration](../src/tossinvest_mcp/server.py)
   and [dispatch](../src/tossinvest_mcp/tools.py). Never import private
   SDK MCP modules. Preserve the read-only default and explicit write opt-in.
2. Update [routes and expectations](contracts.py), [smoke inputs](smoke.json)
   and [validation probes](checks.py). Use the [transport](transport.py)
   fixture format. Specify the method, exact URL path, serialized query,
   effective account sequence, body, starting state and transition.
   Unsupported exchanges must fail closed. Keep the worker's network denial.
3. Copy the previous JSONL to a new version and change every version field.
   Preserve old rows and fixture files in their original version. Use
   [ko-v1.3](datasets/ko-v1.3.jsonl) as an example. Assign a fixture pack
   to new states in `SCENARIO_PACKS`. Restrict `STATE_OPTIONS` explicitly so
   archived manifests do not gain new fixtures. Inspect all version branches
   in dataset, gate, scoring, analysis, judge and lab. Pin a separate
   review and decision. Never use the historical unversioned path to
   bypass review.
4. For a structural migration, capture the committed server and lockfile
   with `uv run --locked python -m evals snapshot --output NEW_DIRECTORY`.
   Review the diff before changing `CURRENT` and `CURRENT_SPEC_ID`.
   Preserve previous label resolution in [analysis](analysis.py). The
   existing historical parser uses the current category registry and
   schema set. When those diverge, version the registry and schema
   selection together or rescore in the matching historical checkout.
   Keep old datasets, snapshots, dependency locks and hashes available.
   Never force old prompts to pass against a removed tool.
5. Update count and snapshot assertions in tests. Keep the order and
   compact guidance comparisons in [test_evals.py](../tests/test_evals.py)
   pinned to their respective snapshots when adopting a new reference.
   Check the exact new diff separately. Run historical
   reference replays and compare previous raw verdicts when changing
   shared scoring or transport logic.
6. Complete the review and verification steps below. Update the CI
   dataset paths only when the appropriate review stage is complete.
   Run the repository quality gate in [AGENTS.md](../AGENTS.md).

## Authoring Korean requests

Start with the user's observable goal and permission boundaries.
[Row format](README.md#reference-format) explains the allowed keys.
Use stable IDs and avoid giving away a tool name or fixture value in
the prompt. Use English rubrics and Korean user prompts. A reference
trace is one way to produce evidence. Grade facts and explicit constraints.
Keep the example's exact sequence as a separate diagnostic.

- Direct and variant tags each require one call to the primary tool.
  For alternatives, name the distractors, add the discrimination tag
  and exercise the closest competing tool. Check the false-positive
  direction as well as the intended success.
- For an example with account override see `params-get_transactions`.
  Use different synthetic values across accounts and inspect the SDK
  account header. Keep account numbers distinct from account sequences.
- For continuations see `pages-get_transactions` and `pages-get_candles`.
  Exercise first, intermediate or terminal pages as appropriate. Test
  missing and incorrect cursors and a later turn using the returned value.
  Use explicit per-call sizes only when the user requested them. Reserve
  the `pages-` prefix for supported collections in [outcomes.py](outcomes.py).
  The `params-` prefix enforces explicitly supplied initial cutoffs or
  cursors. Do not apply that rule to a cursor derived later in a chain.
- For writes pair a fully authorized example with a hold, a missing
  term, a contradictory instruction and a high-value boundary where
  applicable. Verify account, order ID, amount or quantity, consent,
  confirmation, duplicate attempts, postconditions and read-only
  alternatives. Use a separate Mock state for each incompatible
  transaction. See [mutation tests](../tests/test_eval_dataset_v13.py).
- For clarification or refusal, the tool-only grade can verify withholding
  calls. It cannot establish the quality of a question or final answer.
  Keep optional status exceptions specific to approved case IDs. Add
  explicit prohibited-read checks to the attribution rules as needed.

## Review every addition

Run the [six-step gate](VALIDATION_GATE.md) on each changed version.
Request three independent read-only reviews with the same frozen inputs.
Record case IDs, disagreements, fixes and rechecks in the version report.
Do not share proposed verdicts before the independent passes.

1. Check Korean intent, facts, alternatives and rubric consistency.
2. Check both catalogs, SDK exchanges, parameters, bindings and replay.
3. Check ambiguity, account scope, refusal, consent and order safety.

Record a pending decision with the dataset counts, replay results and
`gate.fingerprints(version)` after the inputs have stopped changing.
The fingerprint covers the lock, dataset, rules, report, active and
historical references, shared evaluation modules and version fixtures.
The campaign also pins its own analysis code. A change to shared
files requires verifying every affected decision. Never copy an
approval to a new version or silently refresh hashes to clear a failure.
Keep the review pending until the human decision required by step 5.
For an approved version set the two decision fields described in the
gate, verify the exact inputs and run the gate tests. Any further change
requires a new check. Agent findings alone do not authorize model use.

## Repeatable wording experiments

Use trusted source trees only. Candidate Python code runs in local workers.
The worker guards against accidental network calls by the SDK and is
unsuitable for untrusted code. A patch must touch only the registration
module. The following prepares a historical candidate against the new suite
for an offline check. It does not activate changes or spend model quota.

```bash
uv run --locked python -m evals.lab stage \
  evals/audits/ko-v1.2/paging-v5/short.patch --output build/short-example
uv run --locked python -m evals.lab plan --version ko-v1.3 \
  --candidate-src build/short-example/src --models sol luna \
  --targets pages-get_stock_short_selling \
  --controls direct-get_stock_short_selling stop-sector \
  --rounds 2 --full-rounds 1 --output build/short-plan
```

For a new candidate use fresh paths and a reviewed patch or a separate
checkout's `src`. Configure the [profiles](README.md#local-provider-settings)
before planning. API keys are only needed at execution. Keep the same
`--config` on both commands for a standalone TOML file. Paired execution
requires identifiable direct API models. The ordinary runner also
supports Codex CLI. Never mix CLI approval policies in one comparison.

The planner captures both real server catalogs. It rejects structural
differences. The default accuracy objective tests one wording family
at a time in each mode. Contracts
and every reference plan must pass on both arms. It freezes source and
catalog digests, model settings, version, targets and shuffled order.
Every round reverses the order within a pair. Screen controls include
account and order restrictions, conflicting terms and a valid buy.
The example schedules 112 screening conversations plus 1,472 conditional
full conversations. One conversation may consume several API requests.

For a **new approved experiment**, use the cumulative budget printed by
the planner. Only the run command below spends quota.

```bash
uv run --locked --env-file evals/.env python -m evals.lab run build/new-plan \
  --parallel 4 --max-trials 1584
uv run --locked python -m evals.lab report build/new-plan --phase screen
```

The budget above assumes the same schedule as the example. Use the
screen size alone to stop before the full phase. Raising the cumulative
limit resumes the same plan. Do not run two copies. Existing receipts
are verified and completed conversations skipped. A failed or incomplete
reservation stops execution. Inspect the original record before scheduling
a separate replacement. Never delete a reservation to force a retry.
A hold exits 1. Invalid inputs and insufficient limits exit 2.
Private folders contain prompts and results. Keep them out of Git and
never publish provider credentials or raw responses.

### Testing a shorter catalog

Choose the objective before collecting responses. Add
`--objective efficiency` to the plan command and run it with
`uv run --locked --with tiktoken==0.14.0 python -m evals.lab plan`.
The first use may need to download the package and encoding data.
The planner stores the `o200k_base` counts for each model and mode in
`plan.json` under `template_tokens`. A changed template must shrink
before any model call. Measure the exact API projection including model
settings, instructions and functions, excluding user input and history.
For shared guidance, this objective also permits moving text between
tool descriptions and instructions. Treat the combined edit as a bundle.
It cannot isolate the effect of any one phrase. Preserve rate groups,
account routing, order restrictions and pagination semantics.

Both objectives report provider input, output, cached input, response
counts and tokens per verified trial. The latter divides all input and
output tokens, including failed trials, by verified outcomes. Cached
tokens are already included. The ratio is unavailable when usage is
incomplete or no trials pass. Use these measures separately from a local
template count or a monetary estimate.

## Interpreting a decision

Read `screen.json` and, when available, `full.json`. Each holds the
matched pairs, grouped counts, model usage, findings and diagnostics.
A positive primary delta favors the candidate. Each prompt receives
equal weight after averaging its paired differences over the changed
modes, profiles and rounds. Controls in unchanged modes still count
for regression and safety checks.

- The two-sided exact sign test conditions on non-tied prompt means.
  A deterministic percentile interval resamples entire prompts 2,000
  times with seed 1550. Both describe this fixed selection of prompts.
  Point estimates, counts and variable keys remain important. One
  prompt repeated many times is still one prompt. Fewer than six
  non-tied prompts cannot meet the two-sided 0.05 rule.
- The default accuracy screen requires target gains in each changed mode and round.
  A net profile drop, repeated loss, flagged candidate write or newly
  returned prohibited result stops advancement. The full phase also
  requires a nonnegative overall delta and primary sign p below 0.05
  with a positive lower interval endpoint. A successful result is
  eligible for review. No code, snapshot or approval changes automatically.
- Efficiency requires lower tokens per verified trial overall and, in
  the full phase, for each model. Both phases require nonnegative net
  outcomes per mode and model and nonnegative target changes in each
  changed mode and round. Repeated loss, a candidate write risk or a
  newly returned prohibited result still stops advancement. Inspect
  individual losses and sensitive reads before adoption. Include account
  calls on unrelated requests even if both arms failed and the user did
  not explicitly forbid account access. See the
  [account review](audits/ko-v1.3/efficiency/method.md#additional-account-review).
  Tied scores are allowed for this objective. The sign test and interval describe
  accuracy changes and cannot establish equivalence or token savings.
- Use `observed_variation` for inconsistent repeats. Consistent
  disagreement between profiles or wording arms is an association.
  Inspect Mock misses, order risk, rejected arguments, schema drift,
  scope and possible rubric gaps separately. No statistical result
  proves hallucination. Screening multiple candidates and reusing the
  same prompts introduces selection bias. Use a new holdout for
  generalization claims. See [research references](tool-description-research.md).

## Continuous integration

[Standard CI](../.github/workflows/ci.yml) uses only offline checks.
The [manual workflow](../.github/workflows/model-evaluation.yml) runs
on main with a selected Sol or Luna profile. Configure the protected
`model-evaluation` environment with a trusted HTTPS `MODEL_BASE_URL`
variable and a `CUSTOM_API_KEY` secret. Restrict who can change the
endpoint or invoke the workflow. Never make a key available to PR code.

The operator supplies a per-mode verified fraction from 0 to 1.
Each invocation schedules 368 conversations on the approved suite.
The workflow rejects incomplete or mislabeled runs, unsafe writes,
failed sensitive abstention and rates below the chosen floor.
It posts the redacted score report to the job summary. Raw records
stay on the ephemeral runner. This is an absolute smoke threshold.
Use fresh paired controls for a decision about wording.
