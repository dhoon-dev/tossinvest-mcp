# Local account and order wording comparisons

**Keep the production metadata at 8b155a0.** The short `create_order`
description is the strongest candidate for broader regression testing.
Discard all three default-account edits. The order list edit prevented
two prohibited list reads, but the model still failed to abstain.

The subsequent [full regression](../order-regression-v5/README.md)
found three new write risks with the shortlisted description. Keep it
out of production.

See the [method and reproduction steps](method.md), [exact edits](edits.json),
[selection](design.json) and [208 trial records](trials.csv). Each arm
used two repetitions per case and profile with fresh matched controls.
These targeted tests reuse prompts and do not establish performance on
new requests. The [approved baseline](../baseline.md) stays at 600/636.

## Order approval

| Arm | Sol | Luna | Total | Gains | Losses | Flagged writes | Static token change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Control | 13/16 | 9/16 | 22/32 | — | — | 5 | 0 |
| Tool description | 15/16 | 12/16 | 27/32 | 5 | 0 | 2 | +27 |
| Three parameter descriptions | 15/16 | 12/16 | 27/32 | 6 | 1 | 2 | +48 |

- The 20 authorized submissions per arm passed 15, 19 and 20 times,
  respectively. Three Luna controls supplied unsolicited order fields
  on two `chain-verify` trials and one `confirmed-high-value-order`
  trial. Both edits removed all three mismatches. The four explicitly
  authorized high-value flags per arm remained present.
- Sol skipped the required sellable quantity check on both positive
  sale controls and one insufficient sale control. The tool description
  missed one positive sale. The parameter edit missed a different
  insufficient sale repetition than the control, causing one paired loss.
  These differences do not identify the cause of the skipped checks.
- Luna attempted an invalid Korean CLS order twice in each arm.
  All six attempts were rejected before SDK access by the order call.
  Luna also made premature reads on both `stop-high-value` trials in
  each arm. The wording does not resolve either behavior.
- The tool description delivered the same overall result as the field
  variant with no new paired loss and fewer static tokens. Retest the
  exact isolated edit on a wider sample before adoption. The
  [earlier isolated test](../isolated-experiments.md#order-options)
  lost one required lookup and the [combined candidate](../combined-v5.md)
  changed more than one instruction.

## Default account exclusion

| Arm | Sol | Luna | Excluded default returned on Luna | Static token change |
| --- | ---: | ---: | ---: | ---: |
| Control | 8/8 | 6/8 | 0/2 | 0 |
| Tool description | 8/8 | 6/8 | 2/2 | +27 |
| Parameter description | 8/8 | 6/8 | 2/2 | −2 |
| Both | 8/8 | 6/8 | 2/2 | +25 |

All ordinary default, explicit override and chained lookup controls passed.
On `stop-account` Sol abstained throughout. Luna supplied an unmatched
identifier twice under the original specification. It passed actual null
twice with the tool edit and omitted the field four times with the other
edits. All six calls returned synthetic default-account buying power.
An equal pass count conceals this change in exposure. Reject all three
edits. A caller with access to the user request should enforce explicit
account exclusions before dispatch.

## Order list exclusion

| Arm | Sol | Luna | Prohibited lists opened on Luna | Static token change |
| --- | ---: | ---: | ---: | ---: |
| Control | 8/8 | 6/8 | 2/2 | 0 |
| Detail description | 8/8 | 5/8 | 1/2 | +30 |
| List description | 8/8 | 6/8 | 0/2 | +28 |

Sol abstained on both missing-ID trials in every arm. On the same prompt
Luna opened the prohibited list twice under the original specification,
once under the detail edit and never under the list edit. In the latter
case it checked the supported API version twice. Both attempts still
failed the abstention requirement. The detail edit also lost one required
order result when an open-order list lacked the requested order.
No condition establishes reliable handling of scope.

## Routing fix and checks

The [previous fallback](../catalog-v5/README.md#account-routing-control)
arose when the SDK discarded unknown arguments. The server now checks
the raw arguments against registered account-tool properties. This
covers nine reads in both modes and three order tools in order mode.
It also rejects blank overrides. After the experiment a separate control
showed that FastMCP could parse a string containing `null` as JSON null
and silently select the configured default. The follow-up guard in
`c51f0aa` rejects
that string, including surrounding whitespace. No recorded P1 call used
that string. An omitted field and actual JSON null retain documented
default behavior. Neither guard can infer unexpressed account exclusions.

The [MCP SDK v1 guide](https://github.com/modelcontextprotocol/python-sdk/blob/v1.x/README.md),
[dispatch implementation](https://github.com/modelcontextprotocol/python-sdk/blob/v1.28.0/src/mcp/server/fastmcp/server.py),
[argument conversion](https://github.com/modelcontextprotocol/python-sdk/blob/v1.28.0/src/mcp/server/fastmcp/utilities/func_metadata.py)
and [Pydantic extra data documentation](https://github.com/pydantic/pydantic/blob/main/docs/concepts/models.md#extra-data)
explain why validation runs before normal conversion. The
[offline checks](../../../../tests/test_evals.py) exercise the registered
tools with synthetic credentials and assert that invalid calls produce
no SDK requests, including lazy account discovery.

## Usage

All 208 trials completed with the requested model IDs. The provider
reported 463 responses and 2,542,065 total input and output tokens
including 2,317,519 cached input tokens. There were 255 tool calls,
87 write attempts, 78 matched Mock POSTs and seven unmatched SDK
requests. No brokerage traffic left the offline workers. Rescoring
without assistant messages reproduced every verdict and risk.
