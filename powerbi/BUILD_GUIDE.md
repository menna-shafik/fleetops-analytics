# Building the Power BI report

Roughly 30–45 minutes end to end. The model is already shaped as a star schema,
so most of that time is laying out visuals rather than wrangling data.

A `.pbix` is a binary Power BI Desktop file and cannot be authored outside the
application, so this repository ships the model, the measures and these steps
instead. Everything below has been checked against the exported CSVs.

---

## 1. Load the model

1. Open Power BI Desktop → **Get data → Text/CSV**.
2. Load all twelve files from `powerbi/model/`.
3. For each table, open **Transform data** and check the column types Power BI
   guessed. Two to fix every time:
   - **`truck_unit`, `trailer_unit`, `unit_no` must be Text.** They look numeric
     but they are identifiers: left as whole numbers, `530084` loses its
     meaning as a key and the joins to the dimensions break.
   - **`dim_date[date]`, `fact_*[invoice_date]` must be Date**, not Text.
4. Close & Apply.

## 2. Relationships

Power BI will guess some of these; delete whatever it invented and build the
set below explicitly in **Model view**. Every one is many-to-one, single
direction, from fact to dimension.

| From (many) | To (one) |
|---|---|
| `fact_truck_day[date_key]` | `dim_date[date_key]` |
| `fact_truck_day[truck_unit]` | `dim_truck[truck_unit]` |
| `fact_truck_day[driver_key]` | `dim_driver[driver_key]` |
| `fact_trailer_day[date_key]` | `dim_date[date_key]` |
| `fact_trailer_day[trailer_unit]` | `dim_trailer[trailer_unit]` |
| `fact_assignment[date_key]` | `dim_date[date_key]` |
| `fact_assignment[truck_unit]` | `dim_truck[truck_unit]` |
| `fact_assignment[trailer_unit]` | `dim_trailer[trailer_unit]` |
| `fact_invoice[date_key]` | `dim_date[date_key]` |
| `fact_invoice[shop_key]` | `dim_shop[shop_key]` |
| `fact_invoice_line[invoice_no]` | `fact_invoice[invoice_no]` |

Two deliberate exceptions:

- **`fact_invoice[unit_no]` is left unrelated.** It holds both tractor and
  trailer numbers, and nine invoices have no unit number at all. Relating it to
  either dimension would silently drop those nine rows and misattribute the
  other asset type. Slice invoice spend by `category`, `shop` or date; use the
  `asset_type` column when you need the split.
- **`ref_assumption` is left unrelated on purpose** — see `DAX_measures.md` §3.

Finally, select `dim_date` → **Mark as date table** → `date`. Nothing in §9 of
the measures works without this.

## 3. Measures

Add the measures from `DAX_measures.md`. Put them in a dedicated table
(**Enter data** → empty table called `_Measures`) so they sort to the top of
the field list rather than hiding inside whichever fact they happen to touch.

Apply the number formats listed at the end of that file as you go — it is far
slower to go back and fix them all later.

## 4. Theme

**View → Themes → Browse for themes** → `powerbi/theme.json`.

The colour order in that file is not arbitrary: the categorical sequence is
validated for colour-vision deficiency, so series stay distinguishable for
readers with protanopia, deuteranopia and tritanopia. Keep the order as given;
reaching for a ninth colour means folding the tail into "Other" instead.

## 5. Pages

Four pages mirror the analysis in the repository README.

### Page 1 — Cost overview

| Visual | Fields |
|---|---|
| Cards (row) | `Total Spend`, `Invoices`, `Avg Invoice`, `Unplanned %` |
| Stacked column | Axis `dim_date[year_month]`, Values `Planned Spend` + `Unplanned Spend` |
| Bar | Axis `dim_shop[shop_name]`, Values `Total Spend`, sorted descending |
| Matrix | Rows `dim_shop[shop_name]`, Columns `fact_invoice[category]`, Values `Avg Invoice` |
| Slicers | `dim_date[year_month]`, `fact_invoice[category]`, `dim_shop[shop_kind]` |

The matrix is the one that earns its place: it is the like-for-like price
comparison, and it shows the primary shop is the dearest option inside each
category even though its overall average invoice is the lowest.

### Page 2 — Fleet utilisation

| Visual | Fields |
|---|---|
| Cards | `Utilisation %`, `Downtime %`, `Miles`, `Shop Days` |
| Line | Axis `dim_date[year_month]`, Values `Utilisation %` |
| Line | Axis `dim_date[year_month]`, Values `Downtime %` |
| Bar | Axis `dim_truck[truck_unit]`, Values `Cost per Mile (tractor)` |
| Slicers | `dim_truck[authority]`, `dim_truck[age_years]` |

Keep utilisation and downtime as **two separate line visuals**. Putting them on
one chart needs a second y-axis — 81% against 3% — and a dual-axis chart invents
a relationship between two scales that were never comparable.

### Page 3 — Idle capacity

| Visual | Fields |
|---|---|
| Cards | `Trailer Idle %`, `Idle Trailer Holding Cost`, `Empty OTR Days`, `Margin Exposed (empty running)` |
| Bar | Axis `dim_trailer[trailer_unit]`, Values `Trailer Idle %` |
| Bar | Axis `dim_truck[truck_unit]`, Values `Empty OTR Days` |
| Table | `dim_trailer[trailer_unit]`, `tracker`, `Trailer Idle Days`, `Idle Trailer Holding Cost` |

### Page 4 — Data quality and matching

| Visual | Fields |
|---|---|
| Cards | `Pairings`, `High Confidence %`, `Needs Confirmation %`, `Roster Disagreed %` |
| Donut or bar | `fact_assignment[match_source]` by `Pairings` |
| Bar | `fact_assignment[confidence]` by `Pairings` |
| Table | `fact_repeat_repair` — unit, component, days between, both invoices, `Warranty Recoverable` |
| Table | `fact_assignment` filtered to `needs_confirmation = 1` — the daily "ask the driver" list |

That last table is the page's point: it is the operational output, not a
statistic. It is the list of pairings the engine will not assert without a
human confirming them.

## 6. Export

**File → Export → Export to PDF** for a static copy, and screenshot each page
into `docs/assets/` so the repository README can show the report without a
reader needing Power BI installed.

---

## Checks before calling it done

- [ ] `Total Spend` on page 1 with no slicers reads **$197,210** — if it reads
      $200,101 the raw register was loaded instead of the cleaned export, and
      the duplicate invoices are still in it.
- [ ] `Utilisation %` reads **81.5%**.
- [ ] `Top Vendor Share %` reads **52.8%**.
- [ ] `Pairings` reads **9,396** — one row per tractor per day on the roster.
- [ ] `Cost per Mile (tractor)` reads **$0.072** with nothing selected, and the
      per-tractor bar chart spans roughly $0.02 to $0.13. Values in the single
      digits mean `Tractor Spend` is not responding to the tractor slicer — use
      the `TREATAS` form in `DAX_measures.md` §5, not an `asset_type` filter.
- [ ] Every `%` measure is formatted as a percentage, not a decimal.
- [ ] Slicing by month changes the cards (if not, a relationship to `dim_date`
      is missing or inactive).
