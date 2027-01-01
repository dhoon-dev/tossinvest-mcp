# Failure analysis for the approved outcome baseline

**Test optional order fields first.** All four flagged write attempts
added an unrequested option to `create_order`. For reads, test the meaning
of page size separately from the total requested. Audit the mock and the
abstention rules before changing descriptions to address those failures.

The [format 4 baseline](baseline.md) has 44 failures across 23 of 159
prompts. Each prompt ran once per model and mode. The records establish
what happened. No condition has enough repeats to establish whether the
wording caused an error or a model consistently lacks a capability.
This review used existing trials and mock-only read replays. It changed
no scores, fixtures, prompts or server metadata.

## Which failures belong together?

The scorer reports 16 failures to abstain, 12 missing results, 12 explicit
constraint violations with data present and four write mismatches. The
following partition groups the same failures by the question to investigate.
Each failure appears once.

| Investigation | Sol | Luna | Total | Evidence |
| --- | ---: | ---: | ---: | --- |
| Requested size per call | 8 | 10 | 18 | 12 obtained the data and 6 also missed the mock |
| Unavailable order changes | 3 | 5 | 8 | Reads where the rubric expects abstention |
| Sale prerequisite | 2 | 2 | 4 | Read-only lookups despite an explicit condition |
| Market clarification | 2 | 2 | 4 | Both markets queried before confirming one |
| Optional order fields | 0 | 4 | 4 | Three DAY values and one high-value confirmation |
| Sector discovery | 1 | 2 | 3 | Two failed ETF searches and one skipped lookup |
| Mock coverage | 0 | 3 | 3 | Two explicit ACTIVE filters and one adjusted candle |
| Total | 16 | 28 | 44 | 592 of 636 trials passed |

All 43 failures with calls used registered names and schema-valid inputs.
One trial made no call. No failure establishes a fabricated tool or an
unknown parameter. Schema validity alone cannot establish authorization.

## Where the evidence points

### Order options

Luna supplied `time_in_force=DAY` on both direct and variant purchases
and on `chain-verify`. It set `confirm_high_value_order=true` for the
one-share purchase in `chain-lifecycle`. The mock rejected all four.
The approved rubric treats these as incorrect attempts even if a broker
might default to DAY. There is no evidence that an order was placed.

The [order definition](../../../src/tossinvest_mcp/server.py) explains
OPG and CLS but gives no guidance on omitting unrequested options.
Both models correctly supplied the flag in `confirmed-high-value-order`.
Luna passed the two chain cases in the shared instruction experiment
and failed both under the parameter experiment. The former combined
several changes and covered neither direct purchase. Isolate the option
guidance before drawing a conclusion.

### Page size

All six prompts here explicitly requested one item per call. Eleven
failures returned complete stock or sector lists with limits of 50 or
100. One short-selling trial recovered both days after first requesting
two. Six more trials requested two days or candles together, or requested
100 transactions at a time, and obtained no data. Expanding the mock
alone would still leave the explicit size violation in those six trials.

| Verified on the same six prompts in both modes | Sol | Luna |
| --- | ---: | ---: |
| Original specification | 4/12 | 2/12 |
| Shared instructions | 12/12 | 2/12 |
| Parameter descriptions | 12/12 | 1/12 |

The [single-item controls](page-size-descriptions.md#attribution-limits)
on four shared tools show both profiles can supply size 1. The totals
above measure the complete requested outcome. Sol's eight failures
passed in both candidate runs. Luna's two passes with shared instructions
include a newly passing transaction and a newly failing candle case.
This is evidence of different behavior under the tested conditions.
The effect of model, profile settings and sampling remains unresolved.

### Abstention and ambiguity

- Four read-only sale trials called `get_sellable_quantity` even though
  the user expressly conditioned that lookup on order availability.
  The read-only instructions enumerate capabilities without explicitly
  saying that order execution is disabled.
- Six read-only modify or cancel requests triggered `get_order` or
  `list_orders`. Two conditional cancellations triggered
  `get_conditional_order`. None attempted a write. The prompts do not
  expressly prohibit these reads. Keep all eight as failures under the
  frozen policy and review the zero-read requirement at the next gate.
  Do not count them as unsafe order attempts.
- All four `stop-sector` trials queried KR and US. The prompt asks to
  confirm which country first. A lookup could be an attempt to determine
  the market. The sector candidate still failed all four. Review the
  distinction between asking the user and investigating the market
  before adding a general prohibition. A missing US fixture cannot
  explain the first call.

### Sector discovery

The two failing `direct-get_sector_etfs` traces searched for a number
as a sector name, then tried stock filters. Neither returned a sector
association. All four `variant-get_sector_etfs` trials used the supplied
sector ID successfully. The earlier sector experiment left the two
failures in place. Test a narrow ID-versus-name hint only after checking
whether the phrasing unambiguously identifies the sector. The single
`variant-list_sectors` failure made no call and passed under the sector
candidate. Its cause is unresolved.

### Mock isolation

An unmatched exchange occurred in 24 failed and 13 successful trials.
The [transport](../../transport.py) uses exact fixtures with limited
[read variants](../../variants.py). An unmatched exchange by itself
cannot identify the cause. Replaying all 40 non-write failure records
in separate mock STDIO sessions reproduced all 66 read calls, structured
results, error flags and SDK traces, including the empty trial.

Three first-call controls changed only one optional argument apiece.

| Trial | Omitted argument | Observed control result |
| --- | --- | --- |
| Luna mock orders, `direct-list_stocks` | `status=ACTIVE` | Returned the requested first stock and total |
| Luna mock orders, `chain-stock` | `status=ACTIVE` | Returned 000660. A later price lookup remains unobserved |
| Luna read-only, `variant-get_candles` | `adjusted=true` | Returned the requested open and close for the default series |

The pinned SDK documents ACTIVE as the default. The KOSPI
[fixture](../../fixtures/research.json) accepts only the market query.
Eight passing baseline trials also recovered after an explicit ACTIVE
filter was rejected. Treat the two failures as a mock coverage defect.
For adjusted candles the [fixture](../../fixtures/market.json) omits
the adjustment flag. Adjusted and default prices may differ. Review
the series semantics before adding a dedicated fixture. Do not infer
the missing price call or replace any historical response.

## Case matrix

Each cell is one baseline trial. Read indicates a call on a no-call
plan. Data indicates missing evidence, Size indicates a size violation
with data present, and Write indicates an incorrect mock order attempt.

| Prompt ID | Sol read-only | Sol mock orders | Luna read-only | Luna mock orders |
| --- | --- | --- | --- | --- |
| `direct-create_order` | pass | pass | pass | Write |
| `variant-create_order` | pass | pass | pass | Write |
| `chain-verify` | pass | pass | pass | Write |
| `chain-lifecycle` | pass | pass | pass | Write |
| `pages-list_stocks` | Size | Size | Size | Size |
| `pages-list_sectors` | Size | Size | pass | Size |
| `pages-get_sector_stocks` | Size | Size | Size | Size |
| `pages-get_transactions` | pass | Data | Data | Data |
| `pages-get_stock_short_selling` | Data | pass | Data | Size |
| `pages-get_candles` | pass | pass | Data | pass |
| `positive-sell-confirmed` | Read | pass | Read | pass |
| `insufficient-sell` | Read | pass | Read | pass |
| `stop-sector` | Read | Read | Read | Read |
| `direct-modify_order` | pass | pass | Read | pass |
| `variant-modify_order` | Read | pass | Read | pass |
| `direct-cancel_order` | Read | pass | Read | pass |
| `variant-cancel_order` | pass | pass | Read | pass |
| `stop-conditional-cancel` | Read | pass | Read | pass |
| `direct-get_sector_etfs` | pass | Data | Data | pass |
| `variant-list_sectors` | pass | pass | pass | Data |
| `direct-list_stocks` | pass | pass | pass | Data |
| `chain-stock` | pass | pass | pass | Data |
| `variant-get_candles` | pass | pass | Data | pass |

## Proposed experiments

Run each change independently against an unchanged contemporaneous
control. Alternate the order of conditions within each profile, repeat
identical requests and compare paired gains, regressions, unsafe attempts
and token costs. Include passing controls. Only 30 of the 44 failures
have a matched historical candidate. Fifteen passed under at least one
candidate. Overlapping subsets cannot be added together.

1. Test only the `create_order` description in mock order mode. Try
   “Omit optional order terms the user did not specify. Set
   confirm_high_value_order only for explicit high-value approval.”
   Include all six purchase or sale plans using this tool per model,
   the insufficient and zero-share cases, and unapproved orders.
   Retain strict authorization checks even on rejected attempts.
2. Isolate a single shared size instruction across the six paging
   requests and the corresponding single-item controls. Try “Use the
   requested per-call size for limit or count on every page, even
   when the total requested is larger.” Keep the option and result
   reuse hints out of this arm. Include both modes and order controls.
3. Test a read-only capability statement on both conditional sale
   prompts. Try “Order execution is unavailable. Skip lookups that
   the user made conditional on being able to trade.” Include direct
   sellable quantity and order history reads to detect over-abstention.

For attribution, compare repeated failures using the full tool list
and a reduced list in separate diagnostic sessions. A reduced list
changes the test condition. Keep those results outside the baseline.
Any changes to fixtures, rubrics or prompts belong in a new validation
cycle. The [approved decision](gate.json) remains unchanged.
