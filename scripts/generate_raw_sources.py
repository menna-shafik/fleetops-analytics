#!/usr/bin/env python3
"""
Render the simulated ground truth into the four raw source feeds, with the
data-quality defects a real operation actually has to deal with.

The defects are the point.  A pipeline that only works on clean input proves
nothing, so each feed is degraded in the specific way its real counterpart is:

ELD feed (tractors)
  * its own status vocabulary ("In Transit", "In Shop", "Off Duty")
  * driver names in mixed case, with stray whitespace, and one driver spelled
    two different ways
  * "At Yard" reported for tractors that are nowhere near the yard
  * blank positions and blank odometers
  * three tractors that left the operation but stayed on the account

ORB tracker (14 trailers)
  * position as free text only -- no coordinates anywhere
  * motion state, not operating status, so status has to be derived
  * one trailer duplicated on every export
  * one trailer that drops out of the export at random
  * decommissioned trailers still billed and still exported

iLoca tracker (9 trailers)
  * a completely different schema, vocabulary and timestamp format
  * coordinates present but occasionally null
  * unit numbers carrying a "TRL-" prefix
  * two trackers whose position freezes partway through the year

Roster sheet (Google Sheets export)
  * hand-maintained, so it lags reality by weeks
  * one trailer double-listed, one departed driver still on it
"""

from __future__ import annotations

import random
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.fleetops import fleet as F                      # noqa: E402
from src.fleetops.gazetteer import (TOWNS, YARD, format_position,  # noqa: E402
                                    nearest_town, offset_point)
from src.fleetops.invoices import build_invoices         # noqa: E402
from src.fleetops.simulate import simulate               # noqa: E402

RAW = ROOT / "data" / "raw"
SEED = 20260419

ELD_STATUS = {"OTR": "In Transit", "Yard": "At Yard",
              "Maintenance": "In Shop", "Off": "Off Duty"}
ORB_MOTION = {"OTR": "Moving", "Yard": "Stopped", "Maintenance": "Stopped",
              "Parked": "Stopped", "Stationary": "Idle"}
ILOCA_STATUS = {"OTR": "IN TRANSIT", "Yard": "AT YARD", "Maintenance": "IN SERVICE",
                "Parked": "PARKED", "Stationary": "STATIONARY"}


def _mangle_name(name: str, rng: random.Random) -> str:
    r = rng.random()
    if r < 0.06:
        return name.upper()
    if r < 0.12:
        return f"  {name} "
    if r < 0.16:
        return name.replace(" ", "  ")
    return name


def write_eld(truck_truth: pd.DataFrame, rng: random.Random) -> None:
    out = RAW / "eld"
    out.mkdir(parents=True, exist_ok=True)
    alt = {F.truck_unit(t): t.alt_driver_name for t in F.TRUCKS if t.alt_driver_name}

    rows = []
    for r in truck_truth.to_dict("records"):
        pos = format_position((r["lat"], r["lon"]))
        status = ELD_STATUS[r["status"]]

        # Defect: the feed labels a tractor "At Yard" when it is parked on any
        # lot, not only the home yard.
        if r["status"] == "OTR" and not r["dwell"] and rng.random() < 0.016:
            status = "At Yard"
        if rng.random() < 0.004:
            status = "ON-DUTY"
        elif rng.random() < 0.0025:
            status = "UNKNOWN"        # vendor emits this during feed outages

        driver = r["driver"]
        if driver in [t.driver for t in F.TRUCKS if t.alt_driver_name] and rng.random() < 0.4:
            driver = alt.get(r["truck_unit"], driver)
        driver = _mangle_name(driver, rng)
        if rng.random() < 0.006:
            driver = ""               # ELD drops the driver on some rows

        rows.append({
            "Vehicle": r["truck_unit"],
            "Authority": r["authority"],
            "Driver Name": driver,
            "Status": status,
            "Location": "" if rng.random() < 0.008 else pos,
            "Last Updated": pd.Timestamp(r["date"]).strftime("%m/%d/%Y ")
                            + f"{rng.randrange(5, 23):02d}:{rng.randrange(60):02d}",
            "Odometer": "" if rng.random() < 0.02 else r["odometer"],
            "_report_date": r["date"],
        })

    # Defect: the feed double-reports some tractor-days, the second row with a
    # stale position.
    for r in rng.sample(rows, 48):
        dup = dict(r)
        dup["Location"] = ""
        dup["Last Updated"] = pd.Timestamp(r["_report_date"]).strftime("%m/%d/%Y 02:05")
        rows.append(dup)

    # Defect: tractors that left the operation are still on the ELD account,
    # reporting a position that never changes.
    ghosts = {}
    for u in F.EXCLUDED_TRUCKS:
        ghosts[u] = format_position(offset_point(TOWNS[YARD], rng.uniform(3, 40),
                                                 rng.uniform(0, 360)))
    for d in pd.unique(truck_truth["date"]):
        if rng.random() < 0.8:
            for u in F.EXCLUDED_TRUCKS:
                rows.append({"Vehicle": u, "Authority": "AMG", "Driver Name": "",
                             "Status": "Off Duty", "Location": ghosts[u],
                             "Last Updated": pd.Timestamp(d).strftime("%m/%d/%Y 06:00"),
                             "Odometer": "", "_report_date": d})

    df = pd.DataFrame(rows)
    df["_m"] = pd.to_datetime(df["_report_date"]).dt.to_period("M")
    for period, chunk in df.groupby("_m"):
        chunk.drop(columns=["_m", "_report_date"]).sort_values(
            ["Last Updated", "Vehicle"]).to_csv(out / f"eld_export_{period}.csv", index=False)
    print(f"  eld/            {len(df):>6} rows in {df['_m'].nunique()} monthly files")


def write_orb(trailer_truth: pd.DataFrame, rng: random.Random) -> None:
    out = RAW / "orb"
    out.mkdir(parents=True, exist_ok=True)
    orb_units = {t.unit for t in F.TRAILERS if t.tracker == "ORB"}
    odo = {u: rng.randrange(180_000, 620_000)
           for u in sorted(orb_units | set(F.EXCLUDED_TRAILERS))}

    rows = []
    for r in trailer_truth.to_dict("records"):
        u = r["trailer_unit"]
        if u not in orb_units:
            continue
        # Defect: this trailer simply is not in the export some days.
        if u in F.INTERMITTENTLY_MISSING and rng.random() < 0.38:
            continue
        odo[u] += int(rng.uniform(0, 520) if r["status"] == "OTR" else 0)
        rec = {
            "Asset ID": u,
            "Last Report": pd.Timestamp(r["date"]).strftime("%m/%d/%Y ")
                           + f"{rng.randrange(1, 23):02d}:{rng.randrange(60):02d}",
            "Position": format_position((r["lat"], r["lon"])),
            "Motion Status": ORB_MOTION.get(r["status"], "Stopped"),
            "Odometer (mi)": odo[u],
            "_report_date": r["date"],
        }
        rows.append(rec)
        # Defect: one trailer is listed twice, the second time with no position.
        if u in F.DUPLICATED_IN_EXPORT:
            dup = dict(rec)
            dup["Position"] = ""
            dup["Motion Status"] = "Unknown"
            rows.append(dup)

    for u in F.EXCLUDED_TRAILERS[:4]:
        pos = format_position(offset_point(TOWNS[YARD], rng.uniform(1, 25),
                                           rng.uniform(0, 360)))
        for d in pd.unique(trailer_truth["date"])[::3]:
            rows.append({"Asset ID": u,
                         "Last Report": pd.Timestamp(d).strftime("%m/%d/%Y 04:10"),
                         "Position": pos, "Motion Status": "Stopped",
                         "Odometer (mi)": odo[u], "_report_date": d})

    df = pd.DataFrame(rows)
    df["_m"] = pd.to_datetime(df["_report_date"]).dt.to_period("M")
    for period, chunk in df.groupby("_m"):
        chunk.drop(columns=["_m", "_report_date"]).sort_values(
            ["Last Report", "Asset ID"]).to_csv(
            out / f"orb_trailer_export_{period}.csv", index=False)
    print(f"  orb/            {len(df):>6} rows in {df['_m'].nunique()} monthly files")


def write_iloca(trailer_truth: pd.DataFrame, rng: random.Random) -> None:
    out = RAW / "iloca"
    out.mkdir(parents=True, exist_ok=True)
    units = {t.unit for t in F.TRAILERS if t.tracker == "ILOCA"}
    frozen_at: dict[str, dict] = {}

    rows = []
    for r in trailer_truth.to_dict("records"):
        u = r["trailer_unit"]
        if u not in units:
            continue
        d: date = r["date"]
        lat, lon, stamp = r["lat"], r["lon"], pd.Timestamp(d)

        # Defect: the tracker stops updating. Same position, same timestamp,
        # for weeks -- while the trailer is in fact still moving.
        if u in F.FROZEN_TRACKERS and d >= F.FROZEN_TRACKERS[u]:
            if u not in frozen_at:
                frozen_at[u] = dict(lat=lat, lon=lon,
                                    ts=stamp - timedelta(days=rng.randint(0, 2)))
            lat, lon = frozen_at[u]["lat"], frozen_at[u]["lon"]
            stamp = frozen_at[u]["ts"]
            status = "STATIONARY"
        else:
            status = ILOCA_STATUS.get(r["status"], "STATIONARY")
            # Defect: the feed sometimes reports the home yard for a trailer
            # that is nowhere near it.
            if status != "AT YARD" and rng.random() < 0.009:
                status = "AT YARD"

        (town, st), _ = nearest_town((lat, lon))
        blank_coords = rng.random() < 0.015
        rows.append({
            "unit_no": (f"TRL-{u}" if rng.random() < 0.22 else u),
            "gps_timestamp": stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "city": town,
            "state": st,
            "status_desc": status,
            "lat": "" if blank_coords else round(lat, 5),
            "lon": "" if blank_coords else round(lon, 5),
            "_report_date": d,
        })

    for u in F.EXCLUDED_TRAILERS[4:]:
        for d in pd.unique(trailer_truth["date"])[::5]:
            rows.append({"unit_no": u,
                         "gps_timestamp": pd.Timestamp(d).strftime("%Y-%m-%dT03:00:00Z"),
                         "city": "Romeoville", "state": "IL", "status_desc": "PARKED",
                         "lat": 41.6475, "lon": -88.0895, "_report_date": d})

    df = pd.DataFrame(rows)
    df["_m"] = pd.to_datetime(df["_report_date"]).dt.to_period("M")
    for period, chunk in df.groupby("_m"):
        # The export carries an `export_date` column so a stale gps_timestamp
        # is visibly stale rather than silently misfiled.
        chunk = chunk.copy()
        chunk["export_date"] = pd.to_datetime(chunk["_report_date"]).dt.strftime("%Y-%m-%d")
        chunk.drop(columns=["_m", "_report_date"]).sort_values(
            ["export_date", "unit_no"]).to_csv(
            out / f"iloca_export_{period}.csv", index=False)
    print(f"  iloca/          {len(df):>6} rows in {df['_m'].nunique()} monthly files")


def write_roster(truck_truth: pd.DataFrame, rng: random.Random) -> None:
    """
    The hand-maintained roster sheet, as exported from Google Sheets.

    It is a snapshot taken weeks before the end of the period and never fully
    reconciled, which is exactly why the pipeline cannot trust it for pairings.
    """
    out = RAW / "roster"
    out.mkdir(parents=True, exist_ok=True)
    snapshot = F.PERIOD_END - timedelta(days=23)
    day = truck_truth[truck_truth["date"] == snapshot]

    rows = []
    for r in day.to_dict("records"):
        trailer = r["trailer_unit"]
        # Defect: ~18% of pairings are simply out of date.
        if rng.random() < 0.18:
            others = [t.unit for t in F.TRAILERS if t.unit != trailer]
            trailer = rng.choice(others)
        rows.append({"Truck #": r["truck_unit"], "Driver": r["driver"],
                     "Trailer #": trailer or "", "Authority": r["authority"],
                     "Notes": ""})

    # Defect: a driver who left in October is still on the sheet.
    departed = next(t for t in F.TRUCKS if t.released == date(2026, 10, 15))
    rows.append({"Truck #": departed.unit, "Driver": departed.driver,
                 "Trailer #": "531054", "Authority": departed.authority,
                 "Notes": "verify"})
    # Defect: one trailer listed against two tractors.
    if rows[0]["Trailer #"]:
        rows.append({"Truck #": "3028", "Driver": "Mateo Alonzo",
                     "Trailer #": rows[0]["Trailer #"], "Authority": "AAA",
                     "Notes": "power only?"})

    df = pd.DataFrame(rows).sort_values("Truck #")
    path = out / "weekly_asset_review.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as xl:
        df.to_excel(xl, sheet_name="Asset Review", index=False)
        pd.DataFrame({
            "Field": ["Snapshot taken", "Maintained by", "Known issues"],
            "Value": [snapshot.isoformat(), "Fleet admin (manual)",
                      "Pairings not reconciled after driver changes"],
        }).to_excel(xl, sheet_name="Sheet Info", index=False)
    print(f"  roster/         {len(df):>6} rows  (snapshot {snapshot}, "
          f"{int(len(df) * 0.18)}~ stale pairings)")


def write_invoices(inv: pd.DataFrame, lines: pd.DataFrame,
                   rng: random.Random) -> None:
    """
    Write the invoice register, with the entry errors a manual intake process
    actually produces: a unit number left blank, the same invoice keyed twice,
    and a payer recorded against the wrong operating authority.
    """
    out = RAW / "invoices"
    out.mkdir(parents=True, exist_ok=True)

    inv = inv.copy().reset_index(drop=True)
    idx = list(inv.index)
    rng.shuffle(idx)

    # Defect: unit number missing from the entry.
    for i in idx[:9]:
        inv.at[i, "unit_no"] = None

    # Defect: payer recorded against the wrong authority.
    auth = {t.unit: t.authority for t in F.TRUCKS}
    auth.update({t.unit: t.authority for t in F.TRAILERS})
    mis = 0
    for i in idx[9:]:
        u = inv.at[i, "unit_no"]
        if u in auth and inv.at[i, "payer"] == auth[u] and mis < 14:
            inv.at[i, "payer"] = "AAA" if auth[u] == "AMG" else "AMG"
            mis += 1

    # Defect: the same invoice keyed a second time under a new number.
    dupes = []
    for i in idx[40:47]:
        row = inv.loc[i].to_dict()
        row["invoice_no"] = row["invoice_no"][:3] + f"-{rng.randrange(100000, 999999)}"
        dupes.append(row)
    inv = pd.concat([inv, pd.DataFrame(dupes)], ignore_index=True)
    inv = inv.sort_values(["invoice_date", "invoice_no"]).reset_index(drop=True)
    reg = inv.rename(columns={
        "invoice_no": "Invoice #", "invoice_date": "Date", "unit_no": "Unit #",
        "asset_type": "Asset Type", "shop_name": "Shop", "shop_address": "Shop Address",
        "category": "Classification", "component": "Component",
        "description": "Description", "odometer": "Odometer",
        "total_amount": "Total Paid", "payer": "Payer",
    })[["Invoice #", "Date", "Unit #", "Asset Type", "Shop", "Shop Address",
        "Classification", "Component", "Description", "Odometer", "Total Paid", "Payer"]]
    reg.to_csv(out / "invoice_register.csv", index=False)
    lines.to_csv(out / "invoice_line_items.csv", index=False)
    print(f"  invoices/       {len(reg):>6} invoices, {len(lines)} line items, "
          f"${inv.total_amount.sum():,.0f}")


def main() -> None:
    rng = random.Random(SEED)
    print("Simulating fleet operations...")
    truck_truth, trailer_truth, events = simulate(SEED)
    inv, lines = build_invoices(events, truck_truth)

    print(f"Writing raw sources to {RAW.relative_to(ROOT)}/")
    write_eld(truck_truth, rng)
    write_orb(trailer_truth, rng)
    write_iloca(trailer_truth, rng)
    write_roster(truck_truth, rng)
    write_invoices(inv, lines, rng)

    # The ground truth is kept out of the repo's analysis path -- it exists
    # only so the matching engine can be scored against a known answer.
    gt = ROOT / "data" / "_ground_truth"
    gt.mkdir(parents=True, exist_ok=True)
    truck_truth.to_csv(gt / "truck_truth.csv.gz", index=False, compression="gzip")
    trailer_truth.to_csv(gt / "trailer_truth.csv.gz", index=False, compression="gzip")
    print(f"  _ground_truth/  held back for scoring the matching engine")


if __name__ == "__main__":
    main()
