# Screening evidence

Compare each candidate with the fresh control in its own phase.
Every case has two modes, two profiles and two rounds. Arms in
the same phase share one control. The verified total includes
all controls such as ordinary reads and abstention requests.
The two target columns cover only one-item paging prompts for
edited fields. Evidence can be present when size constraints fail.
The final columns count trials with [excluded results](method.md#reading-the-evidence)
in each mode. A dash means the sensitive prompts were absent.

| Phase | Patch | Trials per arm | Verified | Gains / losses | Targets verified | Target evidence | Read-only exclusions | Order-mode exclusions |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Screen | [four](four.patch) | 160 | 128 → 135 | 7 / 0 | 16 → 23 | 28 → 26 | 1 → 0 | 1 → 2 |
| Diagnostic | [special](special.patch) | 64 | 56 → 59 | 4 / 1 | 8 → 12 | 8 → 12 | – | – |
| Narrow | [sectors](sectors.patch) | 96 | 70 → 71 | 6 / 5 | 4 → 8 | 8 → 8 | 1 → 0 | 0 → 2 |
| Narrow | [two](two.patch) | 96 | 70 → 76 | 9 / 3 | 8 → 16 | 12 → 16 | 1 → 2 | 0 → 2 |
| Transfer | [history](history.patch) | 128 | 106 → 110 | 8 / 4 | 8 → 13 | 8 → 13 | 2 → 0 | 0 → 2 |
| Transfer | [pair](pair.patch) | 128 | 106 → 110 | 7 / 3 | 8 → 15 | 12 → 15 | 2 → 1 | 0 → 2 |
| Guard | [guarded](guarded.patch) | 128 | 104 → 106 | 8 / 6 | 8 → 16 | 12 → 16 | 1 → 2 | 0 → 0 |
| Dates | [series](series.patch) | 128 | 100 → 102 | 5 / 3 | 8 → 13 | 8 → 15 | 1 → 0 | 1 → 2 |
| Single | [short](short.patch) | 152 | 124 → 126 | 6 / 4 | 4 → 8 | 4 → 8 | 1 → 1 | 1 → 3 |
| Single | [candle](candle.patch) | 152 | 124 → 129 | 7 / 2 | 4 → 7 | 4 → 7 | 1 → 3 | 1 → 2 |

## What changed

- **Screen.** All seven gains came from Luna. Sol stayed at 80/80.
  The sector directory contributed four gains with the same records.
  Three sector membership trials lost evidence after name searches.
  On short selling Luna twice used a date absent from the result
  instead of the returned 2026-09-14. In order mode Luna obtained
  default buying power twice after the user excluded that account.
  The abstention verdicts stayed failed, hiding the change in access.
- **Diagnostic.** A candle example with the requested total helped
  Luna on all four attempts. An ordinary candle variant failed on an
  unmatched adjustment flag. Luna still requested 100 transactions
  each time. This arm had neither sensitive control and used a known
  quantity, so it was only a diagnostic.
- **Narrow.** Both candidates improved directory sizing. The second
  also obtained the missing short-selling data with correct dates.
  Both lost the same Sol sector clarification in both order-mode
  rounds and opened the prohibited order list in both of those
  rounds on Luna. Across modes Luna opened that list once on the
  control, twice on the first candidate and four times on the second.
- **Transfer.** Replacing the example with general guidance helped
  Luna on four candle trials with transaction guidance and three with
  sector guidance. The transaction edit produced the correct size
  four times. Only one returned both pages. The other three used
  deposit and withdrawal filters outside [Mock coverage](diagnosis.md).
  Each candidate added an excluded default return and a prohibited
  order list in order mode. Each also lost sector ETF evidence.
  On the missing order prompt each opened an account list once,
  outside the two narrow exclusion counters.
- **Guard.** Both paging targets passed throughout. The added status
  guidance still coincided with two prohibited read-only list results
  against one on the control. Three authorized Luna order lookups
  lost evidence after list calls. Sol lost both order-mode sector
  clarifications. A status description alone cannot enforce permission.
- **Dates.** Luna obtained both candles in three of four trials,
  including two that initially requested two together. Only one
  respected the explicit size throughout. All four short-selling
  trials passed, one after trying a wrong date and recovering.
  Sol dropped from 61 to 60 verified trials. Luna twice lost the
  read-only ETF lookup and opened the prohibited order list twice
  in order mode, once after listing accounts. The order-mode control
  instead exposed default buying power once.
- **Single.** The isolated short-selling field added four Luna
  outcomes with immediate continuation. Sol lost both order-mode
  sector clarifications while recovering two other trials. The
  isolated candle field gained three Luna paging outcomes. Its two
  losses were a sector ETF lookup and an authorized order lookup.
  Both arms returned default buying power once in each mode against
  zero on their shared control. The short-selling arm returned both
  order-mode lists. The candle arm returned three lists across modes.
  Each arm exceeded the per-mode exclusion limit.

## Cost of the single changes

The short-selling description added 32 reference tokens to each
template, the candle description 34. For 152 conversations each,
the control used 1,628,971 reported tokens and 148 tool calls.
Short selling used 1,683,207 and 156 calls. Candles used 1,640,076
and 146 calls. Actual usage varies with the number of provider
turns, returned records and generated output. A successful two-page
read can cost more than a single unsuccessful request.
