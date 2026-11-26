#!/usr/bin/env python3
"""
Export the warehouse as the star-schema CSVs Power BI imports.

Power BI has no native SQLite connector, so the model is handed over as one
CSV per table, keeping the star shape exactly as it is in the warehouse: the
relationships in BUILD_GUIDE.md map one-to-one onto these files.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DB = ROOT / "data" / "warehouse" / "fleetops.db"
OUT = ROOT / "powerbi" / "model"

TABLES = ["dim_date", "dim_truck", "dim_trailer", "dim_driver", "dim_shop",
          "ref_assumption", "fact_truck_day", "fact_trailer_day",
          "fact_assignment", "fact_invoice", "fact_invoice_line"]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB)
    total = 0
    try:
        for t in TABLES:
            df = pd.read_sql_query(f"SELECT * FROM {t}", con)
            # Unit numbers are identifiers: quote them so Power BI's type
            # detection does not turn 530084 into a number and lose the join.
            for col in ("truck_unit", "trailer_unit", "unit_no"):
                if col in df.columns:
                    df[col] = df[col].astype("string")
            path = OUT / f"{t}.csv"
            df.to_csv(path, index=False)
            size = path.stat().st_size
            total += size
            print(f"  {t:<20} {len(df):>7,} rows  {size/1024:>8,.0f} KB")
    finally:
        con.close()
    # Repeat-repair detection is a self-join best done at the source, so it
    # is computed in SQL and imported as a fact rather than rebuilt in DAX.
    con = sqlite3.connect(DB)
    try:
        q = (ROOT / "sql" / "analysis" / "03_repeat_repairs.sql").read_text()
        rr = pd.read_sql_query(q, con)
    finally:
        con.close()
    rr.to_csv(OUT / "fact_repeat_repair.csv", index=False)
    total += (OUT / "fact_repeat_repair.csv").stat().st_size
    print(f"  {'fact_repeat_repair':<20} {len(rr):>7,} rows  "
          f"{(OUT / 'fact_repeat_repair.csv').stat().st_size/1024:>8,.0f} KB")

    print(f"  {'TOTAL':<20} {'':>7}       {total/1024/1024:>8,.1f} MB"
          f"  -> {OUT.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
