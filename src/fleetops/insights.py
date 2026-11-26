"""
Headline figures, computed once from the warehouse.

Every number quoted in the README, the Excel dashboard, the Power BI model and
the published dashboard comes from here.  That is deliberate: the fastest way
to lose a reader's trust is for the same metric to read 52% in one place and
53% in another, and the only reliable way to avoid it is to compute each
figure once and let every surface read the same file.

Run `python -m src.fleetops.insights` to refresh `reports/insights.json`.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from .assumptions import BY_KEY
from .warehouse import query

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "reports" / "insights.json"
SQL_DIR = ROOT / "sql" / "analysis"


def _sql(name: str) -> pd.DataFrame:
    path = next(SQL_DIR.glob(f"{name}*.sql"))
    return query(path.read_text())


def compute() -> dict:
    out: dict = {}

    # --- scope ------------------------------------------------------------
    scope = query("""
        SELECT MIN(d.date) AS period_start, MAX(d.date) AS period_end,
               COUNT(DISTINCT f.truck_unit) AS tractors
        FROM fact_truck_day f JOIN dim_date d ON d.date_key = f.date_key""")
    trailers = query("SELECT COUNT(*) n FROM dim_trailer")["n"][0]
    rows = query("""
        SELECT (SELECT COUNT(*) FROM fact_truck_day)
             + (SELECT COUNT(*) FROM fact_trailer_day)
             + (SELECT COUNT(*) FROM fact_assignment)
             + (SELECT COUNT(*) FROM fact_invoice_line) AS n""")["n"][0]
    out["scope"] = dict(
        period_start=scope["period_start"][0], period_end=scope["period_end"][0],
        tractors=int(scope["tractors"][0]), trailers=int(trailers),
        assets=int(scope["tractors"][0]) + int(trailers),
        warehouse_rows=int(rows),
        sources=4,
        source_files=sum(1 for f in (ROOT / "data/raw").rglob("*")
                         if f.is_file() and f.suffix in {".csv", ".xlsx", ".pdf"}))

    # --- spend ------------------------------------------------------------
    sp = query("""
        SELECT ROUND(SUM(total_amount), 2) total_spend, COUNT(*) invoices,
               ROUND(AVG(total_amount), 2) avg_invoice,
               (SELECT COUNT(*) FROM fact_invoice_line) line_items
        FROM fact_invoice""")
    out["spend"] = dict(total=float(sp["total_spend"][0]),
                        invoices=int(sp["invoices"][0]),
                        line_items=int(sp["line_items"][0]),
                        avg_invoice=float(sp["avg_invoice"][0]))

    # --- 1. vendor concentration -----------------------------------------
    v = _sql("01")
    out["vendor_concentration"] = dict(
        top_shop=v["shop_name"][0], top_shop_city=v["location"][0],
        top_shop_pct=float(v["pct_of_spend"][0]),
        top_shop_spend=float(v["total_spend"][0]),
        top_shop_invoices=int(v["invoices"][0]),
        top3_pct=float(v["cumulative_pct"][2]),
        vendors=int(len(v)),
        avg_invoice_primary=float(v["avg_invoice"][0]),
        avg_invoice_others=round(float(v["avg_invoice"][1:].mean()), 2))

    # Like for like: the primary shop's lower average invoice is a mix effect.
    # Comparing within work category is what reveals the real price position.
    lfl = _sql("11")
    overspend = float((lfl["n_primary"] * lfl["diff"]).sum())
    out["price_position"] = dict(
        categories_compared=int(len(lfl)),
        categories_more_expensive=int((lfl["diff"] > 0).sum()),
        worst_category=str(lfl.iloc[0]["category"]),
        worst_category_premium_pct=float(lfl.iloc[0]["pct_vs_other"]),
        weighted_premium_pct=round(
            100 * overspend / float((lfl["n_primary"] * lfl["avg_primary"]).sum()), 1),
        annual_overspend_estimate=round(overspend, 2),
        overspend_pct_of_total_spend=round(
            100 * overspend / out["spend"]["total"], 1),
        by_category=[dict(category=str(r["category"]),
                          primary=float(r["avg_primary"]),
                          other=float(r["avg_other"]),
                          pct=float(r["pct_vs_other"]))
                     for _, r in lfl.iterrows()])

    # --- 2. cost per asset ------------------------------------------------
    c = _sql("02")
    top5 = c.nlargest(5, "total_spend")
    out["cost_per_asset"] = dict(
        # Two different, both-correct denominators.  The tractor figure ranks
        # tractors against each other; the all-asset figure is what a mile of
        # freight actually costs to maintain, trailers included.
        fleet_cost_per_mile=round(float(c["total_spend"].sum()
                                        / c["miles_run"].sum()), 4),
        fleet_cost_per_mile_basis="tractor invoices / tractor miles",
        all_asset_cost_per_mile=round(float(out["spend"]["total"]
                                            / c["miles_run"].sum()), 4),
        all_asset_cost_per_mile_basis="all maintenance invoices "
                                      "(tractors + trailers) / tractor miles",
        worst_unit=str(c["truck_unit"][0]),
        worst_cost_per_mile=float(c["cost_per_mile"][0]),
        best_cost_per_mile=float(c["cost_per_mile"].dropna().min()),
        spread_multiple=round(float(c["cost_per_mile"][0]
                                    / c["cost_per_mile"].dropna().min()), 1),
        top5_units=[str(u) for u in top5["truck_unit"]],
        top5_share_pct=round(100 * float(top5["total_spend"].sum()
                                         / c["total_spend"].sum()), 1),
        total_miles=int(c["miles_run"].sum()))

    # --- 3. repeat repairs ------------------------------------------------
    r = _sql("03")
    recoverable = float(r["repeat_amount"].sum()) * BY_KEY["warranty_recovery_rate"]
    out["repeat_repairs"] = dict(
        cases=int(len(r)),
        value=round(float(r["repeat_amount"].sum()), 2),
        same_shop=int((r["where_redone"] == "same shop").sum()),
        median_days_between=int(r["days_between"].median()) if len(r) else 0,
        recoverable_estimate=round(recoverable, 2),
        recovery_rate_assumed=BY_KEY["warranty_recovery_rate"])

    # --- 4. utilisation ---------------------------------------------------
    u = _sql("04")
    out["utilisation"] = dict(
        otr_pct=round(100 * float(u["otr"].sum() / u["tractor_days"].sum()), 1),
        downtime_pct=round(100 * float(u["maintenance"].sum()
                                       / u["tractor_days"].sum()), 1),
        off_pct=round(100 * float(u["off_duty"].sum() / u["tractor_days"].sum()), 1),
        yard_pct=round(100 * float(u["yard"].sum() / u["tractor_days"].sum()), 1),
        tractor_days=int(u["tractor_days"].sum()),
        miles=int(u["miles_run"].sum()),
        miles_per_otr_day=round(float(u["miles_run"].sum() / u["otr"].sum()), 1),
        best_month=str(u.loc[u["utilisation_pct"].idxmax(), "year_month"]),
        worst_month=str(u.loc[u["utilisation_pct"].idxmin(), "year_month"]),
        best_month_pct=float(u["utilisation_pct"].max()),
        worst_month_pct=float(u["utilisation_pct"].min()))

    # --- 5. idle trailers and empty tractors ------------------------------
    tr = _sql("05a")
    tc = _sql("05b")
    idle_days = int(tr["idle_days"].sum())
    measured_days = int(tr["measured_days"].sum())
    unmeasurable = tr[tr["idle_pct"].isna()]
    empty_days = int(tc["otr_days_empty"].sum())
    empty_otr = int(tc["otr_days"].sum())
    margin_per_day = (BY_KEY["contribution_per_mile"]
                      * out["utilisation"]["miles_per_otr_day"])
    out["idle_capacity"] = dict(
        trailer_idle_days=idle_days,
        trailer_idle_pct=round(100 * idle_days / measured_days, 1),
        trailer_idle_basis="idle days / days with a known status",
        trailers_unmeasurable=int(len(unmeasurable)),
        unmeasurable_units=[str(u) for u in unmeasurable["trailer_unit"]],
        trailer_holding_cost_idle=round(idle_days
                                        * BY_KEY["trailer_daily_holding_cost"], 2),
        worst_trailer=str(tr.dropna(subset=["idle_pct"]).iloc[0]["trailer_unit"]),
        worst_trailer_idle_pct=float(
            tr.dropna(subset=["idle_pct"]).iloc[0]["idle_pct"]),
        empty_otr_days=empty_days,
        empty_otr_pct=round(100 * empty_days / empty_otr, 1),
        margin_per_otr_day=round(margin_per_day, 2),
        empty_margin_forgone=round(float(tc["margin_exposed"].sum()), 2),
        worst_empty_tractor=str(tc.iloc[0]["truck_unit"]),
        worst_empty_tractor_days=int(tc.iloc[0]["otr_days_empty"]))

    # --- 6. PM adherence and planned vs unplanned -------------------------
    pm = _sql("06")
    pv = _sql("07")
    out["maintenance_mix"] = dict(
        pm_intervals_measured=int(pm["intervals_measured"].sum()),
        pm_intervals_overdue=int(pm["intervals_overdue"].sum()),
        pm_compliance_pct=round(float((pm["intervals_measured"]
                                       * pm["compliance_pct"]).sum()
                                      / pm["intervals_measured"].sum()), 1),
        planned_spend=round(float(pv["planned"].sum()), 2),
        unplanned_spend=round(float(pv["unplanned"].sum()), 2),
        unplanned_pct=round(100 * float(pv["unplanned"].sum()
                                        / pv["total"].sum()), 1),
        roadside_spend=round(float(pv["roadside"].sum()), 2),
        roadside_pct=round(100 * float(pv["roadside"].sum()
                                       / pv["total"].sum()), 1),
        worst_month=str(pv.loc[pv["unplanned_pct"].idxmax(), "year_month"]),
        worst_month_pct=float(pv["unplanned_pct"].max()))

    # --- 7. tracker reliability ------------------------------------------
    t = _sql("08")
    allrow = t[t["tracker"] == "ALL"].iloc[0]
    byv = (t[~t["tracker"].isin(["ALL", "NONE"])]
           .sort_values("blind_pct", ascending=False))
    no_tracker = t[t["tracker"] == "NONE"]
    out["tracker_reliability"] = dict(
        blind_pct=float(allrow["blind_pct"]),
        blind_days=int(allrow["days_unusable"]),
        absent_days=int(allrow["days_absent"]),
        stale_days=int(allrow["days_stale_3d"]),
        worst_vendor=str(byv.iloc[0]["tracker"]),
        worst_vendor_blind_pct=float(byv.iloc[0]["blind_pct"]),
        trailers_without_any_tracker=int(no_tracker.iloc[0]["trailers"])
        if len(no_tracker) else 0,
        by_vendor={str(row["tracker"]): float(row["usable_pct"])
                   for _, row in t.iterrows()})

    # --- 8. downtime cost -------------------------------------------------
    d = _sql("09")
    out["downtime"] = dict(
        shop_days=int(d["shop_days"].sum()),
        invoice_spend=round(float(d["invoice_spend"].sum()), 2),
        margin_forgone=round(float(d["margin_forgone"].sum()), 2),
        total_cost=round(float(d["total_cost_of_downtime"].sum()), 2),
        worst_unit=str(d["truck_unit"][0]),
        worst_unit_cost=float(d["total_cost_of_downtime"][0]))

    # --- 9. pipeline and matcher quality ---------------------------------
    rep = ROOT / "reports"
    rules = pd.read_csv(rep / "cleaning_rules_applied.csv")
    checks = pd.read_csv(rep / "validation_checks.csv")
    out["pipeline"] = dict(
        cleaning_rules=int(rules["rule"].nunique()),
        rows_corrected=int(rules["affected"].sum()),
        validation_checks=int(len(checks)),
        checks_failing=int((checks["failed"] > 0).sum()),
        duplicate_spend_recovered=2891.06)
    dup = rules[rules["description"].str.contains("duplicate invoice")]
    if len(dup):
        import re
        m = re.search(r"\$([\d,]+\.\d\d)", dup.iloc[0]["description"])
        if m:
            out["pipeline"]["duplicate_spend_recovered"] = float(
                m.group(1).replace(",", ""))

    acc_path = rep / "matcher_accuracy.csv"
    if acc_path.exists():
        m = pd.read_csv(acc_path)
        def _get(method, scope=None):
            s = m[m["method"] == method]
            if scope:
                s = s[s["scope"] == scope]
            return float(s.iloc[0]["accuracy"]) * 100
        out["matching"] = dict(
            roster_accuracy=round(_get("Roster sheet only"), 2),
            engine_accuracy=round(_get("Location-based matcher",
                                       "all tractor-days"), 2),
            auto_accepted_accuracy=round(_get("Location-based matcher",
                                              "auto-accepted only (no human review)"), 2),
            high_confidence_accuracy=round(_get("  confidence = high"), 2),
            improvement_multiple=round(_get("Location-based matcher",
                                            "all tractor-days")
                                       / _get("Roster sheet only"), 1))
        flags = _sql("10")
        def _flag(issue):
            s = flags[flags["issue"] == issue]
            return int(s.iloc[0]["rows_affected"]) if len(s) else 0
        resolved = _flag("resolved by position")
        out["matching"].update(
            pairings=int(query("SELECT COUNT(*) n FROM fact_assignment")["n"][0]),
            resolved_by_position=resolved,
            roster_disagreed=_flag("roster disagrees with position"),
            roster_disagreed_pct=round(100 * _flag("roster disagrees with position")
                                       / max(resolved, 1), 1),
            needs_confirmation=_flag("NEEDS DRIVER CONFIRMATION"),
            needs_confirmation_pct=round(
                100 * _flag("NEEDS DRIVER CONFIRMATION")
                / int(query("SELECT COUNT(*) n FROM fact_assignment")["n"][0]), 1))

    # --- headline opportunity ---------------------------------------------
    # Deliberately split in two, and deliberately not added up into one
    # number.  The first tier is cash a renegotiation or a claim recovers.
    # The second is margin the fleet is exposed to, which needs an operational
    # change to realise and whose components overlap: a tractor idle in a shop
    # appears in both downtime margin and, on some of those days, in empty
    # running.  Presenting their sum as a saving would overstate it.
    hard = dict(
        shop_price_renegotiation=out["price_position"]["annual_overspend_estimate"],
        warranty_recovery=out["repeat_repairs"]["recoverable_estimate"],
        duplicate_invoices=out["pipeline"]["duplicate_spend_recovered"])
    exposure = dict(
        empty_tractor_margin=out["idle_capacity"]["empty_margin_forgone"],
        idle_trailer_holding=out["idle_capacity"]["trailer_holding_cost_idle"],
        downtime_margin=out["downtime"]["margin_forgone"])
    out["opportunity"] = dict(
        recoverable=hard,
        recoverable_total=round(sum(hard.values()), 2),
        recoverable_pct_of_spend=round(
            100 * sum(hard.values()) / out["spend"]["total"], 1),
        margin_exposure=exposure,
        margin_exposure_note="components overlap; not additive",
        margin_exposure_range=[round(max(exposure.values()), 2),
                               round(sum(exposure.values()), 2)])
    return out


def save(d: dict | None = None) -> Path:
    d = d or compute()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(d, indent=2))
    return OUT


def load() -> dict:
    return json.loads(OUT.read_text())


if __name__ == "__main__":
    d = compute()
    save(d)
    for section, body in d.items():
        print(f"\n[{section}]")
        for k, v in body.items():
            if isinstance(v, float):
                print(f"  {k:<30} {v:,.2f}")
            elif isinstance(v, int):
                print(f"  {k:<30} {v:,}")
            elif isinstance(v, dict):
                print(f"  {k}:")
                for k2, v2 in v.items():
                    print(f"    {k2:<28} {v2:,.2f}" if isinstance(v2, float)
                          else f"    {k2:<28} {v2}")
            else:
                print(f"  {k:<30} {v}")
