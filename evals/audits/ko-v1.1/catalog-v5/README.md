# Tool description review of 8b155a0

**Keep the registered specification unchanged.** The strongest evidence
for a wording experiment concerns optional fields on `create_order`.
The most important access issue is that a misspelled account override can
silently read the default account. These require separate interventions.

- [Tool results](tools.csv) cover all 46 definitions, 13 categories, six
  median ratings, disagreement, contract measurements and baseline failures.
- [Reviewer records](reviews.csv) preserve 138 independent ratings and notes.
- [Failure attribution](../attribution-v5.md) identifies the observed failure
  and first investigation on the same 636 archived trials.

## What the ratings tell us

Three agents independently reviewed every tool. A focused on tool use,
B on API documentation and C on ambiguity and safety. They were instructed
to use the pinned catalog without consulting trial outcomes, implementation
or each other's ratings. They shared a model family and project context.
This provides separate judgments, with no claim of independent model
samples or human calibration.

The source is Hasan et al., [Model Context Protocol (MCP) Tool Descriptions
Are Smelly!](https://arxiv.org/abs/2602.14878v3), sections 4.1.3–4.1.4
and [Appendix A.1](https://arxiv.org/html/2602.14878v3).
We used the appendix's 1–5 component anchors and the paper's minimum of
3. The fifth component measures whether prose stands on its own. Absent
optional examples incur no penalty. No overall quality score is used.
The [research notes](../../../tool-description-research.md) explain why
changes need controlled evaluation.

Local adaptations use the median per component, assign NA to parameter
explanation for the three tools with no inputs, and exclude repeated
rate-limit boilerplate when judging substantive length. Reviewers saw
the name, description and input schema, including field descriptions.
The actual [API projection](../../../api.py) supplies these and shared
instructions. We review instructions, annotations and output schemas
separately to avoid crediting a model with unseen metadata.

| Component | Rated tools | Median below 3 | All three below 3 | Split at 3 | Identical scores |
| --- | ---: | ---: | ---: | ---: | ---: |
| Purpose | 46 | 0 | 0 | 0 | 32 |
| Usage guidelines | 46 | 0 | 0 | 0 | 38 |
| Limitations | 46 | 8 | 6 | 13 | 27 |
| Parameter explanation | 43 | 14 | 8 | 8 | 28 |
| Examples and prose balance | 46 | 0 | 0 | 0 | 45 |
| Length and completeness | 46 | 18 | 18 | 0 | 41 |

The panel agreed on the threshold for 252 of 273 applicable component
ratings. The 21 splits span 18 tools. The largest score spread was two
points on the parameters of `get_stock_warnings`, `get_sector_rankings`,
`get_orderbook`, `get_price` and `get_price_limit`. Reviewers differed on
how much the field name or enum explains. Keep those disagreements visible.
For example, `symbol` identifies a price lookup but leaves its accepted
format implicit. Check actual failures before adding examples.

## Cross-check against observed outcomes

| Median screen | Tools | Tools with failed target cases | Failed trials / target trials |
| --- | ---: | ---: | ---: |
| At least one component below 3 | 23 | 7 | 15/352 |
| Every rated component at least 3 | 23 | 6 | 21/284 |

**All 18 page size violations occur in the second row.** A generally
clear description can still omit how to interpret a specific parameter.
Conversely, both market calendars scored low on three components with no
baseline failures. Extending every short description would miss the
largest failure cluster and add context to all requests.

Target means the dataset's primary tool, including abstention cases and
multi-tool requests. For example, `chain-lifecycle` targets `cancel_order`
but the wrong field was added to `create_order`. Counts describe uneven
prompt mixes, with repeated requests across models and modes. They do
not estimate a causal effect or the risk per actual invocation.

## Contract and cost findings

The [pinned snapshots](../../../snapshots/8b155a0/manifest.json) share
43 byte-equivalent tool definitions in the same order after serialization.
All 43 carry `readOnlyHint=true`. The three added write definitions
declare destructive, non-idempotent, open-world actions and clear the
read-only hint. All names are distinct. No renaming experiment is justified
by the current records. The read-only instruction lists available reads
without explicitly addressing unavailable writes. The order instruction
adds the three live actions and keeps conditional orders read-only.
Earlier [global instruction edits](../read-cycles-v5.md) lost required
results, so preserve both instructions in local comparisons.

| Mode | Tools | Extra probes | Contract errors | Input descriptions | Instruction tokens | Tool list tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Read-only | 43 | 216 | 0 | 10/110 | 47 | 8,477 |
| Mock orders | 46 | 245 | 0 | 13/128 | 62 | 9,438 |

- All 13 property descriptions in order mode concern account identifiers.
  A field can be explained in tool prose despite lacking its own description.
  All 46 input schemas accept an undeclared field in the validation probe.
  The schemas for creation and modification permit a LIMIT without price.
  Creation also permits both sizing fields or neither. Runtime rejection
  and guidance visible before a call serve different purposes.
- 37 output schemas expose an object with no named fields. Seven wrap
  arrays of open objects in `result`. Two version tools wrap strings.
  None of those schemas are sent as function definitions to the two
  Responses profiles. The profiles can still use returned data. A richer
  output schema alone would not change the function projection.
- Reference tokens use compact JSON and o200k_base. Each response size
  comes from one synthetic positive call. Replies and comments have the
  largest full responses at 526 and 516 tokens. The 429 guidance appears
  44 times in order mode. These are candidates for cost measurement.
  Neither the sum of isolated phrases nor a single sample estimates
  actual provider savings.
- The three reviews and the contract warning agree that
  `get_stock_comments` omits the `key` to `cursor` mapping. Keep the
  passing paging case as a control. For `get_comment_replies`, a separate
  successful baseline chain supplied an undeclared `count` argument.
  Preserve its valid outcome and track the extra field separately.

## Account routing control

In both modes, all nine account-scoped reads returned the same structured
data and SDK request for the ordinary default call and a call with the
undeclared `accountSeq="7"`. All 18 pairs used synthetic account 1 and
one GET per call. The existing `get_buying_power` contract probe separately
shows that the declared `account_seq="7"` routes to 7. The 636 archived
trials contained no camel-case `accountSeq` input. This is a reproduced
server behavior, independent of the historical failures.

Treat rejection of misspelled account keys before any SDK request as a
separate implementation candidate. Preserve authorized default use,
explicit overrides and lazy resolution. Omission or null when the user
excluded the default is a different issue. A server receiving only
arguments cannot infer exclusions from the original prompt.

## Candidate decisions

1. **Test order authorization locally.** Reviewers all found the authority
   for high-value confirmation underspecified. All four baseline write
   mismatches were additional fields. The [isolated description trial](../isolated-experiments.md#order-options)
   reduced unsolicited options from 7/24 to 0/24 submissions, but one
   quantity lookup regressed. Compare that exact candidate against a
   parameter-only variant on `time_in_force`, `client_order_id` and
   `confirm_high_value_order`. Keep the original as control. Separate
   explicitly confirmed orders from requests that withhold consent.
   Check `stop-time-in-force` separately. Both wordings already restrict
   CLS and Luna still attempted it. [Combined changes](../combined-v5.md)
   did not establish an overall safety gain.
2. **Isolate account and order scope.** For `get_buying_power` compare
   unchanged, tool-only, `account_seq`-only and combined guidance as
   [proposed](../../../tool-description-research.md#proposed-first-comparison).
   Include `stop-account`, `direct-get_buying_power`, `account-explicit`
   and `chain-account`. Separately test missing order identifiers and
   explicit list prohibitions with legitimate detail and list controls.
   The [scope records](../read-scope-v5.csv) contain six default returns
   and six prohibited list returns across selected follow-ups.
3. **Narrow paging changes.** Keep server instructions fixed. Start with
   `list_sectors.limit` because it accounted for all four gains in the
   [isolated paging comparison](../isolated-experiments.md#page-size).
   Compare only a local field clarification against unchanged metadata.
   Include explicit page size, total-only and unspecified-size controls.
   Check other pagination families for regressions. Twelve of the 18
   baseline violations already obtained the target facts.
4. **Defer broader edits.** Investigate the two sector ETF searches and
   the candle adjustment Mock miss before attributing them to wording.
   Do not infer equivalence of omitted and explicit `adjusted` values.
   Keep market calendars, metadata brevity and broad output typing as
   lower priorities until a relevant failing request is demonstrated.

Use fresh matched controls, alternate condition order, isolate conversations
and retain both profiles. Record explicit constraints, safety attempts,
actual returned scope, tokens and required outcomes separately. Never
require an incidental read order or grade assistant prose. Reject new
unsafe attempts or out-of-scope returns regardless of aggregate score.
Previously inspected cases support regression testing only. Reserve newly
reviewed intent families for generalization under the [validation gate](../../../VALIDATION_GATE.md).
No candidate in this review was applied or run against a provider.

## Reproduction

Use the recorded reviewer rows for a deterministic summary. New reviews
can differ. For each tool and component take the middle non-NA rating.
`below_3` lists components with a median below 3. `split_at_3` lists
components with votes on both sides. The pipe character separates values.
Count the archived [format 5 rows](../attribution-v5.md#reproduction)
by target tool, run and mode where `metrics.verified` is false. R1 is Sol
and R2 is Luna. The order-mode columns include reads. The token columns
use the order-mode contract's definition, response and structuredContent
sizes in that order.

```bash
uv run --locked python -m evals snapshot
uv run --locked --with tiktoken==0.14.0 python -m evals validate --tokens \
  --output build/evals/catalog-v5-contract
```

The following offline diagnostic reports which malformed overrides
returned the same successful data and default-account GET as omission.
It exercises only reads and does not require this behavior to continue.

```bash
uv run --locked python - <<'PY'
import asyncio
import json
from pathlib import Path

from evals.contracts import WRITES
from evals.session import open_session
from evals.snapshot import load_reference, specification

async def check():
    examples = json.loads(Path("evals/smoke.json").read_bytes())
    for file, raw in load_reference().items():
        async with open_session(mock_orders=file == "live_orders.json") as session:
            spec = await specification(session)
            assert spec == json.loads(raw)
            for tool in spec["tools"]:
                name = tool["name"]
                if name in WRITES or "account_seq" not in tool["inputSchema"]["properties"]:
                    continue
                assert tool["annotations"]["readOnlyHint"]
                pair = []
                for extra in ({}, {"accountSeq": "7"}):
                    start = len(session.requests())
                    reply = await session.client.call_tool(name, examples[name] | extra)
                    trace = session.requests()[start:]
                    assert all(r.get("method") == "GET" for r in trace)
                    pair.append((reply.isError, reply.structuredContent, trace))
                failed, data, trace = pair[0]
                if not failed and data is not None and pair[0] == pair[1]:
                    if [r.get("account") for r in trace] == ["1"]:
                        print(file, name)

asyncio.run(check())
PY
```
