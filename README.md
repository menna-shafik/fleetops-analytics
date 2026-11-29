# FleetOps Analytics

**An end-to-end data pipeline and cost analysis for a 51-asset trucking fleet.**
Four source systems that disagree with each other, reconciled into one warehouse,
then asked what the fleet was actually costing.

[![pipeline](https://github.com/menna-shafik/fleetops-analytics/actions/workflows/ci.yml/badge.svg)](https://github.com/menna-shafik/fleetops-analytics/actions/workflows/ci.yml)
&nbsp;[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

<a href="https://menna-shafik.github.io/fleetops-analytics/"><b>→ Live dashboard</b></a>
&nbsp;·&nbsp; [Findings](#what-came-out-of-it) &nbsp;·&nbsp; [How it works](#how-it-works)
&nbsp;·&nbsp; [The hard part](#the-hard-part-nothing-says-which-trailer-a-tractor-is-pulling)
&nbsp;·&nbsp; [Run it](#running-it)

`Python` · `SQL` · `Excel` · `Power BI` · `pandas` · `SciPy` · `openpyxl` · `matplotlib`

---

## The problem

A mixed-authority dry-van fleet — 27 tractors and 24 trailers —
runs on four systems that were never designed to talk to each other:

| Source | What it knows | What is wrong with it |
|---|---|---|
| **ELD / GPS feed** | where each tractor is, its duty status, its odometer | its own status vocabulary; drivers' names spelled several ways; "At Yard" reported from 600 miles away; tractors that left the company still reporting |
| **ORB tracker** (15 trailers) | trailer position, as free text | no coordinates anywhere — just `"34mi SW of Toledo, OH"`; motion state instead of operating status; one trailer listed twice daily; another missing at random |
| **iLoca tracker** (8 trailers) | trailer position, with coordinates | a completely different schema and vocabulary; `TRL-` prefixes on unit numbers; two trackers whose readings froze mid-year and kept reporting the same stale position for weeks |
| **Roster sheet** (Google Sheets) | which trailer belongs to which tractor | hand-maintained, weeks out of date, and wrong about **74%** of pairings |
| **Invoice register** | 451 maintenance invoices, 2,154 line items | unit numbers missing on some entries, the same invoice keyed twice, payers recorded against the wrong operating authority |

And one question none of them can answer on its own: **which trailer is each
tractor actually pulling today?**

---

## What came out of it

### Maintenance spend is concentrated — and the concentration is costing money

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/01-vendor-concentration-dark.png">
  <img alt="Spend by vendor: one shop takes 53% of maintenance spend" src="docs/assets/01-vendor-concentration-light.png">
</picture>

One shop takes **52.8%** of 197,210 dollars of maintenance spend;
the top three take **70%**. That is a single point of failure and
no price benchmark.

The interesting part is what a naive comparison hides. The primary shop's
*average invoice* is the **lowest** of any vendor — because it does most of the
small routine work while strangers get the breakdowns. Compare within the same
work category and it is the dearest option every time:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/02-price-premium-dark.png">
  <img alt="Like-for-like average invoice: the primary shop is 7-22% dearer in every category" src="docs/assets/02-price-premium-light.png">
</picture>

> **≈ $10,141 a year** (5.1% of total spend)
> at parity pricing — a renegotiation, not a reorganisation.

### Four fifths of the maintenance budget is reactive

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/03-planned-vs-unplanned-dark.png">
  <img alt="Monthly spend split between planned and unplanned work" src="docs/assets/03-planned-vs-unplanned-light.png">
</picture>

**81%** of spend is unplanned, of which
$17,530 (8.9%) was bought at roadside rates.
PM adherence itself is sound — **96.9%** of measured intervals
hit the 25,000-mile target, with only 2 overruns in
64 intervals — so this is a mix problem, not a discipline problem.

### Capacity that earned nothing

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/07-trailer-idle-dark.png">
  <img alt="Share of days each trailer spent parked, in a yard, or stationary" src="docs/assets/07-trailer-idle-light.png">
</picture>

Trailers sat idle **29%** of the days on which their status
was actually known (2,427 trailer-days,
≈$27,910 of holding cost). The denominator matters:
1 trailer has no working tracker, and measuring it against
calendar days would have ranked a unit nobody can see as the hardest-working in
the fleet.

Separately, **216 running tractor-days** had no company trailer
attached — power-only tractors excluded, since they are meant to run that way.

### A handful of tractors carry the cost

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/05-cost-per-mile-dark.png">
  <img alt="Maintenance cost per mile by tractor, five units highlighted" src="docs/assets/05-cost-per-mile-light.png">
</picture>

Maintenance cost per mile varies **5.2×** across the tractor
fleet, against an average of $0.072 per tractor-mile. Five
units — 4001, 4019, 1141, 3068, 3028 — carry 31% of tractor
maintenance spend between them, and age alone does not explain it: the oldest
tractors are not the dearest ones. Those five are where a replacement
conversation starts.

### Where the findings land

| Directly recoverable | |
|---|---:|
| Like-for-like shop pricing | $10,141 |
| Comeback repairs inside warranty — 18 cases, 9 at the shop that did the original work | $5,356 |
| Duplicate invoices removed by the pipeline | $2,891 |
| **Total** | **$18,387** (9.3% of spend) |

Separately, **$54,126–$124,396**
of margin is exposed through shop downtime, empty running and idle trailers.
Those three overlap — a tractor idle in a shop appears in two of them — so they
are quoted as a range and deliberately **not** added into one number.

---

## The hard part: nothing says which trailer a tractor is pulling

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/04-matcher-accuracy-dark.png">
  <img alt="Matching accuracy: roster sheet 28.5% versus position-based matcher 94.7%" src="docs/assets/04-matcher-accuracy-light.png">
</picture>

The roster sheet claims to know, and is right **28.5%** of the time.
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
| Roster sheet alone | 28.5% |
| **Position-based matcher** | **94.7%** |
| Auto-accepted, no human review | 95.5% |
| Pairings it calls high confidence | 99.2% |
| Flagged for driver confirmation | 2.0% |

Scored against **held-back ground truth** that the pipeline never reads — the
one non-circular accuracy figure in the project. The confidence grades are
calibrated: high-confidence pairings really are right 99.2% of the time,
and the engine escalates the rest rather than guessing.

---

## Could the data be trusted?

Seven cleaning rules, each recording what it changed **on the row it changed**,
so any figure traces back to the rule that touched it.

| | Raw feeds | After cleaning |
|---|---:|---:|
| Checks failing | 5 of 16 | **0** |
| Records failing a check | 658 | **0** |
| Rows corrected | — | 4,907 |

The validation suite is 16 statements that can fail — completeness against the
roster, one row per asset-day, status vocabulary, coordinates inside the
continental US, monotonic odometers, invoice totals matching their line items,
referential integrity of every pairing — run against the cleaned data, not
against the generator.

Removing duplicate invoice entries alone recovered **$2,891.06**
of overstated spend.

**6.7%** of trailer-days had no usable position:
496 absent from both tracker feeds, 112 stale by more than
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
     + 5 sample PDFs           ↓           correction flagged    │    (star schema, 29,706 rows)
                             match.py      geographic entity     ├─ excel/  live-formula dashboard
                               ↓           resolution            ├─ powerbi/ star-schema model + DAX
                             validate.py   16 checks that       ├─ docs/   published dashboard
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
| **[Live dashboard](https://menna-shafik.github.io/fleetops-analytics/)** | Self-contained page, no external requests. Hand-built SVG charts with hover detail, a table view behind every chart, light and dark themes. |
| **[`excel/FleetOps_Dashboard.xlsx`](excel/FleetOps_Dashboard.xlsx)** | 367 live formulas — SUMIFS/COUNTIFS over the data sheets, never pasted values. Edit an assumption and every figure recalculates. Verified with zero formula errors. |
| **[`powerbi/`](powerbi/)** | The report itself (`FleetOps_Report.pbix`), the star-schema model as CSVs, every DAX measure with the reasoning behind it, a build guide, and a matching theme. |
| **[`notebooks/`](notebooks/01_exploratory_analysis.ipynb)** | The exploratory pass the queries and charts came out of — [runnable in Colab](https://colab.research.google.com/github/menna-shafik/fleetops-analytics/blob/main/notebooks/01_exploratory_analysis.ipynb) with no local setup, since the warehouse is committed. |
| **[`tests/`](tests/)** | 24 tests on the places that fail *silently*: unit-number coercion, the distance maths, the yard rule, and the matcher's behaviour in an ambiguous cluster. |
| **[`reports/`](reports/)** | `insights.json` — every headline figure, computed once. The README, the Excel workbook and the dashboard all read from it, so no metric reads 52% in one place and 53% in another. |

---

## Running it

```bash
git clone https://github.com/menna-shafik/fleetops-analytics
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
$197,210 across 51 assets is lower than a full
cost-of-operation figure would be.

Margin figures rest on stated assumptions in
[`src/fleetops/assumptions.py`](src/fleetops/assumptions.py) — contribution per
mile, trailer holding cost, warranty recovery rate — and should be read as an
order of magnitude, not a measured loss. Invoice spend itself is measured.

---

*Built by [Menna Shafik](https://www.linkedin.com/in/menna-allah-shafik-a716a31a7) — data analyst, fleet operations.*
