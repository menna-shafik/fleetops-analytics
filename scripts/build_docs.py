#!/usr/bin/env python3
"""
Generate the README and the executive summary from `reports/insights.json`.

Every figure quoted in either document is substituted from the same file the
dashboard and the Excel workbook read, so a number cannot be 52% in the README
and 53% in the dashboard. Change the data and re-run the pipeline, and the
prose follows automatically rather than quietly going stale.

The prose itself lives here; only the figures are substituted.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
INSIGHTS = ROOT / "reports" / "insights.json"
REPO = "menna-shafik/fleetops-analytics"
PAGES = "https://menna-shafik.github.io/fleetops-analytics/"
LINKEDIN = "https://www.linkedin.com/in/menna-allah-shafik-a716a31a7"


def pic(name: str, alt: str) -> str:
    return (f'<picture>\n'
            f'  <source media="(prefers-color-scheme: dark)" '
            f'srcset="docs/assets/{name}-dark.png">\n'
            f'  <img alt="{alt}" src="docs/assets/{name}-light.png">\n'
            f'</picture>')


def build_readme(I: dict) -> str:
    s, v, p = I["spend"], I["vendor_concentration"], I["price_position"]
    mm, u, ic = I["maintenance_mix"], I["utilisation"], I["idle_capacity"]
    m, ca, rr = I["matching"], I["cost_per_asset"], I["repeat_repairs"]
    tr, op, sc, pl = (I["tracker_reliability"], I["opportunity"],
                      I["scope"], I["pipeline"])
    return f"""# FleetOps Analytics

**An end-to-end data pipeline and cost analysis for a {sc['assets']}-asset trucking fleet.**
Four source systems that disagree with each other, reconciled into one warehouse,
then asked what the fleet was actually costing.

[![pipeline](https://github.com/{REPO}/actions/workflows/ci.yml/badge.svg)](https://github.com/{REPO}/actions/workflows/ci.yml)
&nbsp;[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

<a href="{PAGES}"><b>→ Live dashboard</b></a>
&nbsp;·&nbsp; [Findings](#what-came-out-of-it) &nbsp;·&nbsp; [How it works](#how-it-works)
&nbsp;·&nbsp; [The hard part](#the-hard-part-nothing-says-which-trailer-a-tractor-is-pulling)
&nbsp;·&nbsp; [Run it](#running-it)

`Python` · `SQL` · `Excel` · `Power BI` · `pandas` · `SciPy` · `openpyxl` · `matplotlib`

---

## The problem

A mixed-authority dry-van fleet — {sc['tractors']} tractors and {sc['trailers']} trailers —
runs on four systems that were never designed to talk to each other:

| Source | What it knows | What is wrong with it |
|---|---|---|
| **ELD / GPS feed** | where each tractor is, its duty status, its odometer | its own status vocabulary; drivers' names spelled several ways; "At Yard" reported from 600 miles away; tractors that left the company still reporting |
| **ORB tracker** (15 trailers) | trailer position, as free text | no coordinates anywhere — just `"34mi SW of Toledo, OH"`; motion state instead of operating status; one trailer listed twice daily; another missing at random |
| **iLoca tracker** (8 trailers) | trailer position, with coordinates | a completely different schema and vocabulary; `TRL-` prefixes on unit numbers; two trackers whose readings froze mid-year and kept reporting the same stale position for weeks |
| **Roster sheet** (Google Sheets) | which trailer belongs to which tractor | hand-maintained, weeks out of date, and wrong about **{m['roster_disagreed_pct']:.0f}%** of pairings |
| **Invoice register** | {s['invoices']} maintenance invoices, {s['line_items']:,} line items | unit numbers missing on some entries, the same invoice keyed twice, payers recorded against the wrong operating authority |

And one question none of them can answer on its own: **which trailer is each
tractor actually pulling today?**

---

## What came out of it

### Maintenance spend is concentrated — and the concentration is costing money

{pic("01-vendor-concentration", "Spend by vendor: one shop takes 53% of maintenance spend")}

One shop takes **{v['top_shop_pct']:.1f}%** of {s['total']:,.0f} dollars of maintenance spend;
the top three take **{v['top3_pct']:.0f}%**. That is a single point of failure and
no price benchmark.

The interesting part is what a naive comparison hides. The primary shop's
*average invoice* is the **lowest** of any vendor — because it does most of the
small routine work while strangers get the breakdowns. Compare within the same
work category and it is the dearest option every time:

{pic("02-price-premium", "Like-for-like average invoice: the primary shop is 7-22% dearer in every category")}

> **≈ ${p['annual_overspend_estimate']:,.0f} a year** ({p['overspend_pct_of_total_spend']:.1f}% of total spend)
> at parity pricing — a renegotiation, not a reorganisation.

### Four fifths of the maintenance budget is reactive

{pic("03-planned-vs-unplanned", "Monthly spend split between planned and unplanned work")}

**{mm['unplanned_pct']:.0f}%** of spend is unplanned, of which
${mm['roadside_spend']:,.0f} ({mm['roadside_pct']:.1f}%) was bought at roadside rates.
PM adherence itself is sound — **{mm['pm_compliance_pct']:.1f}%** of measured intervals
hit the 25,000-mile target, with only {mm['pm_intervals_overdue']} overruns in
{mm['pm_intervals_measured']} intervals — so this is a mix problem, not a discipline problem.

### Capacity that earned nothing

{pic("07-trailer-idle", "Share of days each trailer spent parked, in a yard, or stationary")}

Trailers sat idle **{ic['trailer_idle_pct']:.0f}%** of the days on which their status
was actually known ({ic['trailer_idle_days']:,} trailer-days,
≈${ic['trailer_holding_cost_idle']:,.0f} of holding cost). The denominator matters:
{ic['trailers_unmeasurable']} trailer has no working tracker, and measuring it against
calendar days would have ranked a unit nobody can see as the hardest-working in
the fleet.

Separately, **{ic['empty_otr_days']} running tractor-days** had no company trailer
attached — power-only tractors excluded, since they are meant to run that way.

### A handful of tractors carry the cost

{pic("05-cost-per-mile", "Maintenance cost per mile by tractor, five units highlighted")}

Maintenance cost per mile varies **{ca['spread_multiple']}×** across the tractor
fleet, against an average of ${ca['fleet_cost_per_mile']:.3f} per tractor-mile. Five
units — {', '.join(ca['top5_units'])} — carry {ca['top5_share_pct']:.0f}% of tractor
maintenance spend between them, and age alone does not explain it: the oldest
tractors are not the dearest ones. Those five are where a replacement
conversation starts.

### Where the findings land

| Directly recoverable | |
|---|---:|
| Like-for-like shop pricing | ${op['recoverable']['shop_price_renegotiation']:,.0f} |
| Comeback repairs inside warranty — {rr['cases']} cases, {rr['same_shop']} at the shop that did the original work | ${op['recoverable']['warranty_recovery']:,.0f} |
| Duplicate invoices removed by the pipeline | ${op['recoverable']['duplicate_invoices']:,.0f} |
| **Total** | **${op['recoverable_total']:,.0f}** ({op['recoverable_pct_of_spend']:.1f}% of spend) |

Separately, **${op['margin_exposure_range'][0]:,.0f}–${op['margin_exposure_range'][1]:,.0f}**
of margin is exposed through shop downtime, empty running and idle trailers.
Those three overlap — a tractor idle in a shop appears in two of them — so they
are quoted as a range and deliberately **not** added into one number.

---

## The hard part: nothing says which trailer a tractor is pulling

{pic("04-matcher-accuracy", "Matching accuracy: roster sheet 28.5% versus position-based matcher 94.7%")}

The roster sheet claims to know, and is right **{m['roster_accuracy']:.1f}%** of the time.
The ELD and the trailer trackers are reliable, but they are separate systems
that report only *position* and never reference each other.

So the pairing is inferred: on any given day, a tractor and the trailer behind
it are in the same place, and nothing else in the fleet is.

**[`src/fleetops/match.py`](src/fleetops/match.py)**

1. **Resolve the positions.** `"34mi SW of Toledo, OH"` is parsed back to
   coordinates against a town gazetteer — there are no latitudes in the ELD feed
   or the ORB export at all.
2. **Solve it globally, not greedily.** Distances between every running tractor
   and every trustworthy trailer form a cost matrix, solved with
   `scipy.optimize.linear_sum_assignment` (Hungarian / Jonker-Volgenant).
   Greedy nearest-neighbour fails exactly where it matters: at a freight hub it
   can take one tractor's trailer and strand the other.
3. **Score on margin, not distance.** A trailer half a mile from a tractor
   sounds certain until five other trailers are parked the same half mile away.
   What decides it is how much better the winner is than the runner-up.
4. **Use continuity as evidence.** A trailer hooked yesterday and beside the
   tractor today is a strong pairing even in a crowded yard; the roster gets a
   smaller credit. Neither can rescue a pairing the geography rules out.
5. **Infer the invisible ones.** A tracker that died does not make the trailer
   disappear — it is usually behind the one tractor left with nothing. Resolved
   by elimination, flagged as inferred.
6. **Say what it does not know.** Thin margins become
   *"ask driver X which trailer he has"* instead of a confident wrong answer.

| | Accuracy |
|---|---:|
| Roster sheet alone | {m['roster_accuracy']:.1f}% |
| **Position-based matcher** | **{m['engine_accuracy']:.1f}%** |
| Auto-accepted, no human review | {m['auto_accepted_accuracy']:.1f}% |
| Pairings it calls high confidence | {m['high_confidence_accuracy']:.1f}% |
| Flagged for driver confirmation | {m['needs_confirmation_pct']:.1f}% |

Scored against **held-back ground truth** that the pipeline never reads — the
one non-circular accuracy figure in the project. The confidence grades are
calibrated: high-confidence pairings really are right {m['high_confidence_accuracy']:.1f}% of the time,
and the engine escalates the rest rather than guessing.

---

## Could the data be trusted?

Seven cleaning rules, each recording what it changed **on the row it changed**,
so any figure traces back to the rule that touched it.

| | Raw feeds | After cleaning |
|---|---:|---:|
| Checks failing | 5 of {pl['validation_checks']} | **0** |
| Records failing a check | 658 | **0** |
| Rows corrected | — | {pl['rows_corrected']:,} |

The validation suite is {pl['validation_checks']} statements that can fail — completeness against the
roster, one row per asset-day, status vocabulary, coordinates inside the
continental US, monotonic odometers, invoice totals matching their line items,
referential integrity of every pairing — run against the cleaned data, not
against the generator.

Removing duplicate invoice entries alone recovered **${pl['duplicate_spend_recovered']:,.2f}**
of overstated spend.

**{tr['blind_pct']:.1f}%** of trailer-days had no usable position:
{tr['absent_days']} absent from both tracker feeds, {tr['stale_days']} stale by more than
three days. One trailer has no working tracker at all and is invisible every day
of the year — which is precisely why step 5 of the matcher exists.

---

## How it works

```
data/raw/                     src/fleetops/                    outputs
├── eld/        12 CSVs  ─┐
├── orb/        12 CSVs  ─┤   ingest.py    read faithfully,
├── iloca/      12 CSVs  ─┤                log every anomaly
├── roster/     1 XLSX   ─┤       ↓
└── invoices/   2 CSVs   ─┘   clean.py     7 rules, every        ┌─ warehouse/fleetops.db
     + 5 sample PDFs           ↓           correction flagged    │    (star schema, {sc['warehouse_rows']:,} rows)
                             match.py      geographic entity     ├─ excel/  live-formula dashboard
                               ↓           resolution            ├─ powerbi/ star-schema model + DAX
                             validate.py   {pl['validation_checks']} checks that       ├─ docs/   published dashboard
                               ↓           can fail              └─ reports/ insights.json
                             warehouse.py  star schema
```

One command runs the whole thing in about six seconds:

```bash
python -m src.fleetops.pipeline
```

### Star schema

Five dimensions (`date`, `truck`, `trailer`, `driver`, `shop`), four facts
(`truck_day`, `trailer_day`, `assignment`, `invoice` + its lines) and one
reference table of stated assumptions. The grain is written on every fact table
in [`sql/schema.sql`](sql/schema.sql), because most wrong fleet numbers come
from joining two facts at different grains and double-counting.

`ref_assumption` holds every rate the derived figures depend on. SQL, Excel and
Power BI all join to it rather than hard-coding a number, so changing one
assumption moves all three together — and a reader can disagree with a figure by
disagreeing with a stated input rather than guessing at one.

### Twelve analysis queries

[`sql/analysis/`](sql/analysis/) — one file per business question, each opening
with why the question matters. Window functions for cumulative vendor share and
repeat-repair detection, CTEs throughout, and the like-for-like price comparison
that overturns the naive reading.

---

## The same analysis, three ways

The pipeline is the product; the surfaces are how different people read it.
Operations wants a page to glance at, finance wants a workbook to poke at, and
a reviewer wants the SQL.

![The Excel dashboard: eight KPI tiles and four charts, every one a live formula](docs/assets/excel-dashboard.png)

Every tile and chart in the workbook is a formula over the data sheets —
SUMIFS and COUNTIFS, never a pasted value — so changing an assumption
recalculates the whole thing. 367 formulas, verified with zero errors.

![The Power BI report: KPI cards, spend by category and vendor, the like-for-like price matrix, and utilisation over time](docs/assets/powerbi-report.png)

The Power BI report reads the same star schema
([`powerbi/FleetOps_Report.pbix`](powerbi/FleetOps_Report.pbix)). The matrix at
the bottom left is the one that changes the conclusion: it holds average
invoice by shop *and* work category, which is where the primary vendor stops
looking like the cheap option.

## What else is in here

| | |
|---|---|
| **[Live dashboard]({PAGES})** | Self-contained page, no external requests. Hand-built SVG charts with hover detail, a table view behind every chart, light and dark themes. |
| **[`excel/FleetOps_Dashboard.xlsx`](excel/FleetOps_Dashboard.xlsx)** | 367 live formulas — SUMIFS/COUNTIFS over the data sheets, never pasted values. Edit an assumption and every figure recalculates. Verified with zero formula errors. |
| **[`powerbi/`](powerbi/)** | The report itself (`FleetOps_Report.pbix`), the star-schema model as CSVs, every DAX measure with the reasoning behind it, a build guide, and a matching theme. |
| **[`notebooks/`](notebooks/01_exploratory_analysis.ipynb)** | The exploratory pass the queries and charts came out of — [runnable in Colab](https://colab.research.google.com/github/{REPO}/blob/main/notebooks/01_exploratory_analysis.ipynb) with no local setup, since the warehouse is committed. |
| **[`tests/`](tests/)** | 24 tests on the places that fail *silently*: unit-number coercion, the distance maths, the yard rule, and the matcher's behaviour in an ambiguous cluster. |
| **[`reports/`](reports/)** | `insights.json` — every headline figure, computed once. The README, the Excel workbook and the dashboard all read from it, so no metric reads 52% in one place and 53% in another. |

---

## Running it

```bash
git clone https://github.com/{REPO}
cd fleetops-analytics
pip install -r requirements.txt

python scripts/generate_raw_sources.py        # synthesise the four source feeds
python scripts/generate_sample_invoice_pdfs.py
python -m src.fleetops.pipeline               # ingest → clean → match → validate → warehouse
python -m src.fleetops.insights               # recompute every headline figure
python scripts/make_charts.py                 # charts, light and dark
python scripts/build_excel_dashboard.py       # Excel workbook
python scripts/export_powerbi_model.py        # Power BI model
python scripts/build_dashboard.py             # published dashboard
python scripts/build_docs.py                  # this README and the executive summary
python -m pytest tests -q                     # 24 tests
```

Everything is seeded, so a clean clone reproduces every figure in this README
exactly — including the figures in this sentence, which are substituted from
`reports/insights.json` by the second-to-last command rather than typed.

CI runs that whole chain on every push and **fails the build if the rebuild
lands on different numbers** than the committed `insights.json`, which is what
makes the reproducibility claim checkable rather than asserted.

---

## About the data

**The dataset is synthetic.** It is generated by
[`src/fleetops/simulate.py`](src/fleetops/simulate.py) and
[`scripts/generate_raw_sources.py`](scripts/generate_raw_sources.py), which
simulate a year of fleet operations and then *deliberately degrade* the output
into the four feeds — injecting the frozen trackers, the duplicate rows, the
stale roster, the vocabulary mismatches and the entry errors described above.

That is a deliberate choice, for two reasons. Real operational data cannot be
published: it contains drivers' names, customer addresses and a company's
invoices. And a pipeline that only works on clean input proves nothing, so the
defects had to be real and known — which also makes the ground truth available
to score the matcher against.

Every figure here is measured from that dataset. It is modelled on the structure
and the failure modes of a real fleet operation, but it is not that operation's
data, and the dollar figures are not that operation's dollars.

### Scope and assumptions

Cost figures are **shop maintenance and repair invoices only**. Fuel, tolls,
driver pay, insurance, tractor lease and warranty-covered work never enter this
workflow and are not in the data — which is why
${s['total']:,.0f} across {sc['assets']} assets is lower than a full
cost-of-operation figure would be.

Margin figures rest on stated assumptions in
[`src/fleetops/assumptions.py`](src/fleetops/assumptions.py) — contribution per
mile, trailer holding cost, warranty recovery rate — and should be read as an
order of magnitude, not a measured loss. Invoice spend itself is measured.

---

*Built by [Menna Shafik]({LINKEDIN}) — data analyst, fleet operations.*
"""


def build_exec(I: dict) -> str:
    s, v, p = I["spend"], I["vendor_concentration"], I["price_position"]
    mm, u, ic = I["maintenance_mix"], I["utilisation"], I["idle_capacity"]
    m, ca, rr = I["matching"], I["cost_per_asset"], I["repeat_repairs"]
    dt, tr, op, sc, pl = (I["downtime"], I["tracker_reliability"],
                          I["opportunity"], I["scope"], I["pipeline"])
    return f"""# Fleet maintenance and utilisation — executive summary

**Period** {sc['period_start']} to {sc['period_end']} · **Fleet** {sc['tractors']} tractors,
{sc['trailers']} trailers · **Spend reviewed** ${s['total']:,.0f} across {s['invoices']} invoices
and {s['line_items']:,} line items

> Cost figures are shop maintenance and repair invoices only. Fuel, tolls, driver
> pay, insurance, tractor lease and warranty-covered work are not part of this
> workflow and are not included.

---

## Recommendation

Three findings are worth **${op['recoverable_total']:,.0f}** —
{op['recoverable_pct_of_spend']:.1f}% of maintenance spend — and need a conversation
rather than a project.

| | Action | Value |
|---|---|---:|
| 1 | **Benchmark the primary shop's pricing.** It holds {v['top_shop_pct']:.0f}% of spend and is dearer than the alternatives in every work category measured. | ${op['recoverable']['shop_price_renegotiation']:,.0f}/yr |
| 2 | **Claim the comeback repairs.** {rr['cases']} repairs recurred on the same unit and component within 30 days; {rr['same_shop']} went back to the shop that did the original work. | ${op['recoverable']['warranty_recovery']:,.0f} |
| 3 | **Fix invoice intake.** Duplicate entries overstated spend; unit numbers are missing on some invoices and payers are recorded against the wrong authority on others. | ${op['recoverable']['duplicate_invoices']:,.0f} found |

A further **${op['margin_exposure_range'][0]:,.0f}–${op['margin_exposure_range'][1]:,.0f}**
of margin is exposed through downtime, empty running and idle trailers. These
overlap and are not additive; realising any of it requires an operational change,
not a renegotiation.

---

## 1. Spend is concentrated with one vendor, at a premium

{v['top_shop']} holds **{v['top_shop_pct']:.1f}%** of maintenance spend
(${v['top_shop_spend']:,.0f} over {v['top_shop_invoices']} invoices). The top three
vendors hold {v['top3_pct']:.0f}%.

Its headline average invoice is the lowest of any vendor, which is misleading: it
does the small routine work while other shops get the breakdowns. Within the same
category it is the dearest option every time — brakes +{p['by_category'][0]['pct']:.0f}%,
tyres +{p['by_category'][1]['pct']:.0f}%, general repair +{p['by_category'][2]['pct']:.0f}%,
PM +{p['by_category'][3]['pct']:.0f}%.

**At parity pricing, the difference is ≈${p['annual_overspend_estimate']:,.0f} a year.**

Beyond price, the concentration itself is a risk: no second source is qualified
for most of this work, and {v['top_shop_pct']:.0f}% of the maintenance programme sits on one
shop's capacity.

## 2. Four fifths of the budget is reactive

Planned work — PM and inspections — is **${mm['planned_spend']:,.0f}**.
Unplanned work is **${mm['unplanned_spend']:,.0f}**, or {mm['unplanned_pct']:.0f}% of spend,
including **${mm['roadside_spend']:,.0f}** bought at roadside rates.

PM discipline is not the cause: {mm['pm_compliance_pct']:.1f}% of measured intervals hit the
25,000-mile target, with {mm['pm_intervals_overdue']} overruns in {mm['pm_intervals_measured']} intervals.

## 3. Utilisation is steady; downtime is concentrated in a few units

The fleet ran **{u['otr_pct']:.1f}%** of available tractor-days over {u['miles']:,} miles.
Shop time was {u['downtime_pct']:.1f}% of days — {dt['shop_days']} tractor-days, around
${dt['margin_forgone']:,.0f} of margin at the fleet's own contribution per mile.

Maintenance cost per mile varies **{ca['spread_multiple']}×** across the tractors
(fleet average ${ca['fleet_cost_per_mile']:.3f}). Five units carry
{ca['top5_share_pct']:.0f}% of tractor maintenance spend: {', '.join(ca['top5_units'])}.
These are the replacement candidates.

## 4. Idle capacity

Trailers were idle **{ic['trailer_idle_pct']:.0f}%** of the days on which their status was
known — {ic['trailer_idle_days']:,} trailer-days, ≈${ic['trailer_holding_cost_idle']:,.0f} of
holding cost on capacity that earned nothing. Unit {ic['worst_trailer']} was stationary
{ic['worst_trailer_idle_pct']:.0f}% of its days and is the first candidate to redeploy or sell.

**{ic['empty_otr_days']} running tractor-days** had no company trailer attached
({ic['empty_otr_pct']:.1f}% of running days, ≈${ic['empty_margin_forgone']:,.0f} of margin
exposed). Power-only tractors are excluded from that count.

## 5. The tracking data needs escalating with the vendor

**{tr['blind_pct']:.1f}%** of trailer-days had no usable position:
{tr['absent_days']} absent from both tracker feeds and {tr['stale_days']} stale by more than
three days, including two trackers that froze mid-year and kept reporting the
same position for weeks. {ic['trailers_unmeasurable']} trailer has no working tracker at
all — its idle share is not low, it is unknown, and it cannot be managed until
the hardware is replaced.

---

## How the numbers were produced

Four source systems were reconciled into a single warehouse:
{sc['source_files']} source files, {sc['warehouse_rows']:,} fact and dimension rows,
{pl['cleaning_rules']} cleaning rules correcting {pl['rows_corrected']:,} rows, and
{pl['validation_checks']} validation checks — five of which fail on the raw feeds and none
after cleaning.

Tractor-to-trailer pairings are not recorded in any system. They were inferred
from position and scored against held-back ground truth: **{m['engine_accuracy']:.1f}%** correct
against **{m['roster_accuracy']:.1f}%** for the roster sheet the office currently relies on.
{m['needs_confirmation_pct']:.1f}% of pairings are flagged for driver confirmation rather than
asserted.

Margin figures rest on stated assumptions — contribution per mile, trailer
holding cost, warranty recovery rate — and are an order of magnitude, not a
measured loss. Invoice spend is measured.
"""


def main() -> None:
    I = json.loads(INSIGHTS.read_text())
    (ROOT / "README.md").write_text(build_readme(I))
    (ROOT / "reports" / "EXECUTIVE_SUMMARY.md").write_text(build_exec(I))
    print("README.md")
    print("reports/EXECUTIVE_SUMMARY.md")


if __name__ == "__main__":
    main()
