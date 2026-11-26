"""
Load the cleaned data into a star-schema SQLite warehouse.

SQLite is used so the warehouse is a single file anyone can clone and query
with no server to stand up.  The schema in `sql/schema.sql` is standard SQL
and the analysis queries in `sql/analysis/` run unchanged on Postgres or
MySQL apart from date formatting.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

from . import fleet as F
from .assumptions import ASSUMPTIONS

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "data" / "warehouse" / "fleetops.db"
SCHEMA = ROOT / "sql" / "schema.sql"


def _date_key(s: pd.Series) -> pd.Series:
    d = pd.to_datetime(s)
    return (d.dt.year * 10000 + d.dt.month * 100 + d.dt.day).astype("int64")


def build_dim_date(start, end) -> pd.DataFrame:
    d = pd.date_range(start, end, freq="D")
    return pd.DataFrame({
        "date_key": d.year * 10000 + d.month * 100 + d.day,
        "date": d.strftime("%Y-%m-%d"),
        "year": d.year, "month": d.month,
        "month_name": d.strftime("%B"),
        "year_month": d.strftime("%Y-%m"),
        "quarter": d.quarter,
        "iso_week": d.isocalendar().week.values,
        "day_of_week": d.dayofweek,
        "day_name": d.strftime("%A"),
        "is_weekend": (d.dayofweek >= 5).astype(int),
    })


def build_dim_truck(trucks: pd.DataFrame, power_only: set[str]) -> pd.DataFrame:
    meta = {}
    for t in F.TRUCKS:
        u = F.truck_unit(t)
        meta.setdefault(u, dict(authority=t.authority, model_year=t.model_year))
        meta[u]["model_year"] = min(meta[u]["model_year"], t.model_year)
    g = trucks.groupby("truck_unit").agg(
        first_seen=("date", "min"), last_seen=("date", "max"),
        days_on_fleet=("date", "nunique")).reset_index()
    g["authority"] = g["truck_unit"].map(lambda u: meta.get(u, {}).get("authority"))
    g["model_year"] = g["truck_unit"].map(lambda u: meta.get(u, {}).get("model_year"))
    g["age_years"] = 2026 - g["model_year"]
    g["is_power_only"] = g["truck_unit"].isin(power_only).astype(int)
    g["first_seen"] = g["first_seen"].dt.strftime("%Y-%m-%d")
    g["last_seen"] = g["last_seen"].dt.strftime("%Y-%m-%d")
    return g[["truck_unit", "authority", "model_year", "age_years",
              "is_power_only", "first_seen", "last_seen", "days_on_fleet"]]


def build_dim_trailer() -> pd.DataFrame:
    return pd.DataFrame([dict(
        trailer_unit=t.unit, authority=t.authority, tracker=t.tracker,
        model_year=t.model_year, age_years=2026 - t.model_year,
        data_quality_note=t.note or None) for t in F.TRAILERS])


def build_dim_driver(trucks: pd.DataFrame) -> pd.DataFrame:
    d = trucks.dropna(subset=["driver"])
    g = d.groupby("driver").agg(
        first_seen=("date", "min"), last_seen=("date", "max"),
        days_driving=("date", "nunique")).reset_index()
    trucks_driven = (d.groupby("driver")["truck_unit"]
                      .agg(lambda s: ",".join(sorted(set(s)))).rename("trucks_driven"))
    g = g.merge(trucks_driven, on="driver")
    g = g.rename(columns={"driver": "driver_name"}).sort_values("driver_name")
    g.insert(0, "driver_key", range(1, len(g) + 1))
    g["first_seen"] = g["first_seen"].dt.strftime("%Y-%m-%d")
    g["last_seen"] = g["last_seen"].dt.strftime("%Y-%m-%d")
    return g


def build_dim_shop(invoices: pd.DataFrame) -> pd.DataFrame:
    kinds = {s.name: s.kind for s in F.SHOPS}
    g = (invoices.groupby(["shop_name", "shop_city", "shop_state"])
                 .size().reset_index(name="_n").drop(columns="_n")
                 .sort_values("shop_name").reset_index(drop=True))
    g["shop_kind"] = g["shop_name"].map(kinds)
    g.insert(0, "shop_key", range(1, len(g) + 1))
    return g


def build(cleaned: dict, assignments: pd.DataFrame,
          power_only: set[str], db_path: Path = DB_PATH) -> Path:
    trucks, trailers = cleaned["trucks"], cleaned["trailers"]
    inv, lines = cleaned["invoices"], cleaned["invoice_lines"]

    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(db_path)
    con.executescript(SCHEMA.read_text())

    dim_date = build_dim_date(F.PERIOD_START, F.PERIOD_END)
    dim_truck = build_dim_truck(trucks, power_only)
    dim_trailer = build_dim_trailer()
    dim_driver = build_dim_driver(trucks)
    dim_shop = build_dim_shop(inv)

    pd.DataFrame(ASSUMPTIONS).to_sql("ref_assumption", con, if_exists="append",
                                     index=False)

    for name, df in [("dim_date", dim_date), ("dim_truck", dim_truck),
                     ("dim_trailer", dim_trailer), ("dim_driver", dim_driver),
                     ("dim_shop", dim_shop)]:
        df.to_sql(name, con, if_exists="append", index=False)

    driver_key = dict(zip(dim_driver["driver_name"], dim_driver["driver_key"]))
    shop_key = dict(zip(dim_shop["shop_name"], dim_shop["shop_key"]))

    # --- fact_truck_day: miles come from the odometer delta, per tractor ----
    t = trucks.sort_values(["truck_unit", "date"]).copy()
    t["miles"] = t.groupby("truck_unit")["odometer"].diff()
    t.loc[t["miles"] < 0, "miles"] = None          # guarded by check C10
    ftd = pd.DataFrame({
        "date_key": _date_key(t["date"]),
        "truck_unit": t["truck_unit"],
        "driver_key": t["driver"].map(driver_key),
        "status": t["status"],
        "lat": t["lat"], "lon": t["lon"],
        "position_trusted": t["position_trusted"].astype(int),
        "odometer": t["odometer"],
        "miles": t["miles"].round(1),
        "yard_dist_mi": t["yard_dist_mi"].round(1),
        "flags": t["flags"].replace("", None),
    })
    ftd.to_sql("fact_truck_day", con, if_exists="append", index=False)

    # --- fact_trailer_day --------------------------------------------------
    tr = trailers.copy()
    ftrd = pd.DataFrame({
        "date_key": _date_key(tr["date"]),
        "trailer_unit": tr["trailer_unit"],
        "status": tr["status"],
        "lat": tr["lat"], "lon": tr["lon"],
        "position_trusted": tr["position_trusted"].astype(int),
        "gps_age_days": pd.to_numeric(tr["gps_age_days"], errors="coerce"),
        "is_tracked": (~tr["flags"].fillna("").str.contains("not_tracked")).astype(int),
        "flags": tr["flags"].replace("", None),
    })
    ftrd.to_sql("fact_trailer_day", con, if_exists="append", index=False)

    # --- fact_assignment ---------------------------------------------------
    a = assignments.copy()
    fa = pd.DataFrame({
        "date_key": _date_key(a["date"]),
        "truck_unit": a["truck_unit"],
        "trailer_unit": a["trailer_unit"],
        "truck_status": a["truck_status"],
        "distance_mi": a["distance_mi"],
        "margin_mi": a["margin_mi"],
        "match_source": a["match_source"],
        "confidence": a["confidence"],
        "roster_agrees": a["roster_agrees"].astype(int),
        "needs_confirmation": a["needs_confirmation"].astype(int),
        "flags": a["flags"].replace("", None),
    })
    fa.to_sql("fact_assignment", con, if_exists="append", index=False)

    # --- invoices ----------------------------------------------------------
    fi = pd.DataFrame({
        "invoice_no": inv["invoice_no"],
        "date_key": _date_key(inv["invoice_date"]),
        "unit_no": inv["unit_no"],
        "asset_type": inv["asset_type"],
        "shop_key": inv["shop_name"].map(shop_key),
        "category": inv["category"],
        "component": inv["component"],
        "severity": inv.get("severity"),
        "odometer": inv["odometer"],
        "total_amount": inv["total_amount"],
        "payer": inv["payer"],
        "expected_payer": inv.get("expected_payer"),
        "flags": inv["flags"].replace("", None),
    })
    fi.to_sql("fact_invoice", con, if_exists="append", index=False)

    ln = lines.copy()
    ln["line_no"] = ln.groupby("invoice_no").cumcount() + 1
    fil = pd.DataFrame({
        "invoice_no": ln["invoice_no"], "line_no": ln["line_no"],
        "unit_no": ln["unit_no"], "date_key": _date_key(ln["invoice_date"]),
        "line_type": ln["line_type"], "description": ln["description"],
        "qty": ln["qty"], "unit_price": ln["unit_price"], "amount": ln["amount"],
    })
    fil.to_sql("fact_invoice_line", con, if_exists="append", index=False)

    con.commit()
    counts = {}
    for tbl in ["ref_assumption",
                "dim_date", "dim_truck", "dim_trailer", "dim_driver", "dim_shop",
                "fact_truck_day", "fact_trailer_day", "fact_assignment",
                "fact_invoice", "fact_invoice_line"]:
        counts[tbl] = con.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
    con.close()

    width = max(len(k) for k in counts)
    for k, v in counts.items():
        print(f"  {k:<{width}}  {v:>7,}")
    return db_path


def query(sql: str, db_path: Path = DB_PATH) -> pd.DataFrame:
    con = sqlite3.connect(db_path)
    try:
        return pd.read_sql_query(sql, con)
    finally:
        con.close()
