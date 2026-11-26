#!/usr/bin/env python3
"""Collect everything the published dashboard renders into one JSON payload."""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DB = ROOT / "data" / "warehouse" / "fleetops.db"
SQL = ROOT / "sql" / "analysis"
OUT = ROOT / "docs" / "dashboard-data.json"


def q(prefix: str) -> pd.DataFrame:
    path = next(SQL.glob(f"{prefix}*.sql"))
    con = sqlite3.connect(DB)
    try:
        return pd.read_sql_query(path.read_text(), con)
    finally:
        con.close()


def main() -> None:
    ins = json.loads((ROOT / "reports" / "insights.json").read_text())
    vendors = q("01")
    lfl = q("11")
    monthly = q("07")
    util = q("04")
    idle = q("05a")
    empty = q("05b")
    cpm = q("02").dropna(subset=["cost_per_mile"])
    tracker = q("08")
    flags = q("10")
    repeats = q("03")
    checks = pd.read_csv(ROOT / "reports" / "validation_checks.csv")
    rules = pd.read_csv(ROOT / "reports" / "cleaning_rules_applied.csv")
    acc = pd.read_csv(ROOT / "reports" / "matcher_accuracy.csv")

    payload = dict(
        insights=ins,
        vendors=vendors.to_dict("records"),
        price_like_for_like=lfl.to_dict("records"),
        monthly_spend=monthly.to_dict("records"),
        utilisation=util.to_dict("records"),
        trailer_idle=idle.to_dict("records"),
        empty_tractors=empty[empty["otr_days_empty"] > 0].to_dict("records"),
        cost_per_mile=cpm[["truck_unit", "authority", "age_years", "miles_run",
                           "total_spend", "cost_per_mile"]].to_dict("records"),
        tracker=tracker.to_dict("records"),
        flags=flags.to_dict("records"),
        repeat_repairs=repeats.to_dict("records"),
        validation=checks.to_dict("records"),
        cleaning_rules=rules.to_dict("records"),
        matcher_accuracy=acc.to_dict("records"),
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, separators=(",", ":"), default=str))
    print(f"{OUT.relative_to(ROOT)}  {OUT.stat().st_size/1024:,.0f} KB")


if __name__ == "__main__":
    main()
