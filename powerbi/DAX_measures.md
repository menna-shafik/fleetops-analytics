# DAX measures

Paste these into Power BI Desktop (**Home → New measure**, one at a time) after
loading the model as described in `BUILD_GUIDE.md`. Measures are grouped by the
question they answer; each one is self-contained, so you can add only the groups
you need.

Two conventions run through all of them:

- **`DIVIDE`, never `/`.** Division by zero is a real case here — a tractor that
  joined the fleet mid-month has no miles yet — and `DIVIDE` returns blank
  instead of an error.
- **Rates come from `ref_assumption`, never from a literal.** That table is
  deliberately *not* related to anything, so a page filter cannot change an
  assumption underneath a calculation. Change a rate there and every derived
  measure moves with it.

---

## 1. Spend

```dax
Total Spend = SUM ( fact_invoice[total_amount] )
```

```dax
Invoices = COUNTROWS ( fact_invoice )
```

```dax
Avg Invoice = DIVIDE ( [Total Spend], [Invoices] )
```

```dax
Planned Spend =
CALCULATE (
    [Total Spend],
    fact_invoice[category] IN { "PM check", "Inspection" }
)
```

```dax
Unplanned Spend = [Total Spend] - [Planned Spend]
```

```dax
Unplanned % = DIVIDE ( [Unplanned Spend], [Total Spend] )
```

```dax
Roadside Spend =
CALCULATE ( [Total Spend], dim_shop[shop_kind] = "roadside" )
```

## 2. Vendor concentration

`REMOVEFILTERS ( dim_shop )` is what makes the share read correctly inside a
visual that is already sliced by shop: without it the denominator would be the
selected shop's own spend and every share would be 100%.

```dax
Spend All Vendors = CALCULATE ( [Total Spend], REMOVEFILTERS ( dim_shop ) )
```

```dax
Vendor Share % = DIVIDE ( [Total Spend], [Spend All Vendors] )
```

```dax
Top Vendor Share % =
MAXX (
    VALUES ( dim_shop[shop_name] ),
    DIVIDE (
        CALCULATE ( [Total Spend] ),
        CALCULATE ( [Total Spend], REMOVEFILTERS ( dim_shop ) )
    )
)
```

## 3. Assumptions

`ref_assumption` is a disconnected table, so these pull a single stated value
regardless of what else is filtered on the page.

```dax
Contribution per Mile =
CALCULATE (
    MAX ( ref_assumption[value] ),
    REMOVEFILTERS (),
    ref_assumption[key] = "contribution_per_mile"
)
```

```dax
Trailer Holding Cost per Day =
CALCULATE (
    MAX ( ref_assumption[value] ),
    REMOVEFILTERS (),
    ref_assumption[key] = "trailer_daily_holding_cost"
)
```

```dax
Warranty Recovery Rate =
CALCULATE (
    MAX ( ref_assumption[value] ),
    REMOVEFILTERS (),
    ref_assumption[key] = "warranty_recovery_rate"
)
```

## 4. Fleet utilisation

```dax
Tractor Days = COUNTROWS ( fact_truck_day )
```

```dax
OTR Days = CALCULATE ( [Tractor Days], fact_truck_day[status] = "OTR" )
```

```dax
Shop Days = CALCULATE ( [Tractor Days], fact_truck_day[status] = "Maintenance" )
```

```dax
Utilisation % = DIVIDE ( [OTR Days], [Tractor Days] )
```

```dax
Downtime % = DIVIDE ( [Shop Days], [Tractor Days] )
```

```dax
Miles = SUM ( fact_truck_day[miles] )
```

```dax
Miles per OTR Day = DIVIDE ( [Miles], [OTR Days] )
```

The fleet-wide version is the one to use inside money calculations: a single
month's own miles-per-day would make the same downtime look more or less costly
depending on the month, which is not what is being measured.

```dax
Fleet Miles per OTR Day =
CALCULATE ( DIVIDE ( [Miles], [OTR Days] ), REMOVEFILTERS () )
```

## 5. Cost per mile

Two denominators, both correct, measuring different things — keep the names
apart on the report page or the two will be read as the same number.

`fact_invoice[unit_no]` is deliberately unrelated to `dim_truck` (§2 of the
build guide explains why), so a plain `asset_type = "truck"` filter is blind to
a tractor slicer: every row of a per-tractor visual would receive the whole
fleet's spend, divided by that one tractor's miles. On the shortest-serving
tractor that reads as $8.50 a mile instead of $0.10, and nothing on screen says
it is wrong.

`TREATAS` pushes the current tractor selection onto `fact_invoice[unit_no]`
without a physical relationship, which keeps the invoice table free of the
ambiguity the missing relationship was avoiding:

```dax
Tractor Spend =
CALCULATE (
    [Total Spend],
    TREATAS ( VALUES ( dim_truck[truck_unit] ), fact_invoice[unit_no] )
)
```

With no tractor selected this resolves to every invoice whose unit number is a
tractor — $161,901 — so `Cost per Mile (tractor)` reads **$0.072** at the fleet
level and per-tractor values land between $0.02 and $0.13.

```dax
Cost per Mile (tractor) = DIVIDE ( [Tractor Spend], [Miles] )
```

```dax
Cost per Mile (all assets) = DIVIDE ( [Total Spend], [Miles] )
```

## 6. Downtime and idle capacity

```dax
Margin Forgone in Shop =
[Shop Days] * [Fleet Miles per OTR Day] * [Contribution per Mile]
```

```dax
Trailer Days = COUNTROWS ( fact_trailer_day )
```

```dax
Trailer Idle Days =
CALCULATE (
    [Trailer Days],
    fact_trailer_day[status] IN { "Yard", "Parked", "Stationary" }
)
```

```dax
Trailer Idle % = DIVIDE ( [Trailer Idle Days], [Trailer Days] )
```

```dax
Idle Trailer Holding Cost = [Trailer Idle Days] * [Trailer Holding Cost per Day]
```

Power-only tractors are excluded below: they are *supposed* to run without a
company trailer, and counting them would overstate empty running by a third.

```dax
Empty OTR Days =
CALCULATE (
    COUNTROWS ( fact_assignment ),
    FILTER (
        fact_assignment,
        fact_assignment[truck_status] = "OTR"
            && ISBLANK ( fact_assignment[trailer_unit] )
    ),
    dim_truck[is_power_only] = 0
)
```

```dax
Margin Exposed (empty running) =
[Empty OTR Days] * [Fleet Miles per OTR Day] * [Contribution per Mile]
```

## 7. Matching quality

```dax
Pairings = COUNTROWS ( fact_assignment )
```

```dax
Resolved by Position =
CALCULATE ( [Pairings], fact_assignment[match_source] = "location" )
```

```dax
High Confidence % =
DIVIDE (
    CALCULATE ( [Pairings], fact_assignment[confidence] = "high" ),
    [Pairings]
)
```

```dax
Needs Confirmation =
CALCULATE ( [Pairings], fact_assignment[needs_confirmation] = 1 )
```

```dax
Needs Confirmation % = DIVIDE ( [Needs Confirmation], [Pairings] )
```

```dax
Roster Disagreed % =
DIVIDE (
    CALCULATE ( [Pairings], fact_assignment[roster_agrees] = 0,
                fact_assignment[match_source] = "location" ),
    [Resolved by Position]
)
```

## 8. Repeat repairs

Detection is a self-join on unit + component, which belongs at the source: it is
computed by `sql/analysis/03_repeat_repairs.sql` and imported as
`fact_repeat_repair`. These measures read that table.

```dax
Repeat Repairs = COUNTROWS ( fact_repeat_repair )
```

```dax
Repeat Repair Value = SUM ( fact_repeat_repair[repeat_amount] )
```

```dax
Warranty Recoverable = [Repeat Repair Value] * [Warranty Recovery Rate]
```

## 9. Time intelligence

These need `dim_date` marked as the model's date table (see the build guide) —
without that, `DATEADD` and `TOTALYTD` silently return blank.

```dax
Spend YTD = TOTALYTD ( [Total Spend], dim_date[date] )
```

```dax
Spend Prior Month =
CALCULATE ( [Total Spend], DATEADD ( dim_date[date], -1, MONTH ) )
```

```dax
Spend MoM % =
DIVIDE ( [Total Spend] - [Spend Prior Month], [Spend Prior Month] )
```

```dax
Spend Rolling 3M =
CALCULATE (
    [Total Spend],
    DATESINPERIOD ( dim_date[date], MAX ( dim_date[date] ), -3, MONTH )
)
```

---

## Formatting

Set these once per measure (**Measure tools → Format**), or the report will show
`0.528121` where it should show `52.8%`:

| Measures | Format |
|---|---|
| Total Spend, Planned/Unplanned Spend, Avg Invoice, Margin *, Holding Cost, Warranty Recoverable | Currency, 0 decimals |
| Cost per Mile (both) | Currency, 3 decimals |
| every `%` measure | Percentage, 1 decimal |
| Days, Miles, counts | Whole number, thousands separator |
