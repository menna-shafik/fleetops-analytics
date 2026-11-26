# Fleet maintenance and utilisation — executive summary

**Period** 2025-12-01 to 2026-11-30 · **Fleet** 27 tractors,
24 trailers · **Spend reviewed** $197,210 across 451 invoices
and 2,154 line items

> Cost figures are shop maintenance and repair invoices only. Fuel, tolls, driver
> pay, insurance, tractor lease and warranty-covered work are not part of this
> workflow and are not included.

---

## Recommendation

Three findings are worth **$18,387** —
9.3% of maintenance spend — and need a conversation
rather than a project.

| | Action | Value |
|---|---|---:|
| 1 | **Benchmark the primary shop's pricing.** It holds 53% of spend and is dearer than the alternatives in every work category measured. | $10,141/yr |
| 2 | **Claim the comeback repairs.** 18 repairs recurred on the same unit and component within 30 days; 9 went back to the shop that did the original work. | $5,356 |
| 3 | **Fix invoice intake.** Duplicate entries overstated spend; unit numbers are missing on some invoices and payers are recorded against the wrong authority on others. | $2,891 found |

A further **$54,126–$124,396**
of margin is exposed through downtime, empty running and idle trailers. These
overlap and are not additive; realising any of it requires an operational change,
not a renegotiation.

---

## 1. Spend is concentrated with one vendor, at a premium

Ridgeline Truck & Trailer Service holds **52.8%** of maintenance spend
($104,151 over 259 invoices). The top three
vendors hold 70%.

Its headline average invoice is the lowest of any vendor, which is misleading: it
does the small routine work while other shops get the breakdowns. Within the same
category it is the dearest option every time — brakes +22%,
tyres +21%, general repair +8%,
PM +7%.

**At parity pricing, the difference is ≈$10,141 a year.**

Beyond price, the concentration itself is a risk: no second source is qualified
for most of this work, and 53% of the maintenance programme sits on one
shop's capacity.

## 2. Four fifths of the budget is reactive

Planned work — PM and inspections — is **$38,250**.
Unplanned work is **$158,960**, or 81% of spend,
including **$17,530** bought at roadside rates.

PM discipline is not the cause: 96.9% of measured intervals hit the
25,000-mile target, with 2 overruns in 64 intervals.

## 3. Utilisation is steady; downtime is concentrated in a few units

The fleet ran **81.5%** of available tractor-days over 2,241,656 miles.
Shop time was 2.9% of days — 276 tractor-days, around
$54,126 of margin at the fleet's own contribution per mile.

Maintenance cost per mile varies **5.2×** across the tractors
(fleet average $0.072). Five units carry
31% of tractor maintenance spend: 4001, 4019, 1141, 3068, 3028.
These are the replacement candidates.

## 4. Idle capacity

Trailers were idle **29%** of the days on which their status was
known — 2,427 trailer-days, ≈$27,910 of
holding cost on capacity that earned nothing. Unit 533448 was stationary
64% of its days and is the first candidate to redeploy or sell.

**216 running tractor-days** had no company trailer attached
(3.3% of running days, ≈$42,360 of margin
exposed). Power-only tractors are excluded from that count.

## 5. The tracking data needs escalating with the vendor

**6.7%** of trailer-days had no usable position:
496 absent from both tracker feeds and 112 stale by more than
three days, including two trackers that froze mid-year and kept reporting the
same position for weeks. 1 trailer has no working tracker at
all — its idle share is not low, it is unknown, and it cannot be managed until
the hardware is replaced.

---

## How the numbers were produced

Four source systems were reconciled into a single warehouse:
45 source files, 29,706 fact and dimension rows,
7 cleaning rules correcting 4,907 rows, and
16 validation checks — five of which fail on the raw feeds and none
after cleaning.

Tractor-to-trailer pairings are not recorded in any system. They were inferred
from position and scored against held-back ground truth: **94.7%** correct
against **28.5%** for the roster sheet the office currently relies on.
2.0% of pairings are flagged for driver confirmation rather than
asserted.

Margin figures rest on stated assumptions — contribution per mile, trailer
holding cost, warranty recovery rate — and are an order of magnitude, not a
measured loss. Invoice spend is measured.
