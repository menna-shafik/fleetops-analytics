"""
Ingestion: read four unrelated feeds into one consistent shape.

Each loader is responsible only for *reading* its own feed faithfully and
recording what it had to do.  Judgement calls -- which status wins, whether a
position can be trusted, whether a unit belongs in the report at all -- live
in `clean.py`, so that the raw reading stays auditable.

Every loader returns a DataFrame plus an `IngestLog` recording row counts and
each anomaly it saw, because a silent ingestion is an unverifiable one.
"""

from __future__ import annotations

import glob
import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from . import fleet as F
from .gazetteer import TOWNS, parse_position

RAW = Path(__file__).resolve().parents[2] / "data" / "raw"


@dataclass
class IngestLog:
    source: str
    files: int = 0
    rows_in: int = 0
    rows_out: int = 0
    notes: dict[str, int] = field(default_factory=dict)

    def note(self, key: str, n: int = 1) -> None:
        if n:
            self.notes[key] = self.notes.get(key, 0) + n

    def __str__(self) -> str:
        bits = ", ".join(f"{k}={v}" for k, v in sorted(self.notes.items()))
        return (f"{self.source:<9} files={self.files:<3} rows {self.rows_in}->"
                f"{self.rows_out}" + (f"  [{bits}]" if bits else ""))


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------
def unit_str(value) -> str | None:
    """
    Canonical unit number.

    Unit numbers are identifiers that merely look numeric.  Read naively they
    become floats (``533496.0``), lose leading zeros, or arrive with a vendor
    prefix (``TRL-531053``).  Everything downstream joins on this, so it is
    normalised in exactly one place.
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    s = str(value).strip().upper()
    if not s or s in {"NAN", "NONE", "-", "--"}:
        return None
    s = re.sub(r"^(TRL|TRLR|TR|TRK|UNIT)[-_\s]*", "", s)
    s = re.sub(r"\.0$", "", s)
    return s or None


def clean_person(name) -> str | None:
    """Collapse whitespace and case so one human is one string."""
    if name is None or (isinstance(name, float) and pd.isna(name)):
        return None
    s = re.sub(r"\s+", " ", str(name)).strip()
    if not s:
        return None
    return s.title() if (s.isupper() or s.islower()) else s


# One human, two spellings upstream -> one canonical name.
DRIVER_ALIASES = {t.alt_driver_name: t.driver for t in F.TRUCKS if t.alt_driver_name}


def canonical_driver(name) -> str | None:
    n = clean_person(name)
    return DRIVER_ALIASES.get(n, n)


# ---------------------------------------------------------------------------
# ELD feed -- tractors
# ---------------------------------------------------------------------------
ELD_STATUS_MAP = {
    "in transit": "OTR",
    "at yard": "Yard",
    "in shop": "Maintenance",
    "off duty": "Off",
    "on-duty": "OTR",      # vendor's catch-all; treated as running
    "on duty": "OTR",
}


def load_eld(pattern: str | None = None) -> tuple[pd.DataFrame, IngestLog]:
    files = sorted(glob.glob(pattern or str(RAW / "eld" / "eld_export_*.csv")))
    log = IngestLog("eld", files=len(files))
    frames = []
    for fp in files:
        df = pd.read_csv(fp, dtype=str)
        df["source_file"] = Path(fp).name
        frames.append(df)
    if not frames:
        raise FileNotFoundError("no ELD exports found")
    raw = pd.concat(frames, ignore_index=True)
    log.rows_in = len(raw)

    out = pd.DataFrame({
        "date": pd.to_datetime(raw["Last Updated"], format="%m/%d/%Y %H:%M").dt.normalize(),
        "reported_at": pd.to_datetime(raw["Last Updated"], format="%m/%d/%Y %H:%M"),
        "truck_unit": raw["Vehicle"].map(unit_str),
        "authority": raw["Authority"].str.strip(),
        "driver": raw["Driver Name"].map(canonical_driver),
        "status_raw": raw["Status"].str.strip(),
        "position_text": raw["Location"].fillna("").str.strip(),
        "odometer": pd.to_numeric(raw["Odometer"], errors="coerce"),
        "source_file": raw["source_file"],
    })
    out["status"] = out["status_raw"].str.lower().map(ELD_STATUS_MAP)

    log.note("unmapped_status", int(out["status"].isna().sum()))
    log.note("blank_position", int((out["position_text"] == "").sum()))
    log.note("blank_odometer", int(out["odometer"].isna().sum()))
    log.note("blank_driver", int(out["driver"].isna().sum()))

    coords = out["position_text"].map(parse_position)
    out["lat"] = [c[0] if c else None for c in coords]
    out["lon"] = [c[1] if c else None for c in coords]
    log.note("unresolved_position",
             int(((out["position_text"] != "") & out["lat"].isna()).sum()))

    log.rows_out = len(out)
    return out, log


# ---------------------------------------------------------------------------
# ORB tracker -- trailers.  Free-text position, motion state, no coordinates.
# ---------------------------------------------------------------------------
ORB_MOTION_MAP = {"moving": "OTR", "stopped": None, "idle": None, "unknown": None}


def load_orb(pattern: str | None = None) -> tuple[pd.DataFrame, IngestLog]:
    files = sorted(glob.glob(pattern or str(RAW / "orb" / "orb_trailer_export_*.csv")))
    log = IngestLog("orb", files=len(files))
    frames = []
    for fp in files:
        df = pd.read_csv(fp, dtype=str)
        df["source_file"] = Path(fp).name
        frames.append(df)
    if not frames:
        raise FileNotFoundError("no ORB exports found")
    raw = pd.concat(frames, ignore_index=True)
    log.rows_in = len(raw)

    out = pd.DataFrame({
        "date": pd.to_datetime(raw["Last Report"], format="%m/%d/%Y %H:%M").dt.normalize(),
        "reported_at": pd.to_datetime(raw["Last Report"], format="%m/%d/%Y %H:%M"),
        "trailer_unit": raw["Asset ID"].map(unit_str),
        "position_text": raw["Position"].fillna("").str.strip(),
        "motion": raw["Motion Status"].str.strip(),
        "odometer": pd.to_numeric(raw["Odometer (mi)"], errors="coerce"),
        "source_file": raw["source_file"],
        "tracker": "ORB",
    })
    # ORB reports motion, not operating status: "Stopped" is not a status, so
    # it is left null here and resolved from position in clean.py.
    out["status_hint"] = out["motion"].str.lower().map(ORB_MOTION_MAP)

    coords = out["position_text"].map(parse_position)
    out["lat"] = [c[0] if c else None for c in coords]
    out["lon"] = [c[1] if c else None for c in coords]
    out["gps_age_days"] = 0.0          # ORB timestamps are the report time

    log.note("blank_position", int((out["position_text"] == "").sum()))
    log.note("unresolved_position",
             int(((out["position_text"] != "") & out["lat"].isna()).sum()))
    dupes = out.duplicated(subset=["date", "trailer_unit"], keep=False)
    log.note("duplicate_unit_day_rows", int(dupes.sum()))
    log.rows_out = len(out)
    return out, log


# ---------------------------------------------------------------------------
# iLoca tracker -- trailers.  Different schema, coordinates present, and
# timestamps that can be weeks stale when a tracker stops reporting.
# ---------------------------------------------------------------------------
ILOCA_STATUS_MAP = {
    "in transit": "OTR", "at yard": "Yard", "parked": "Parked",
    "stationary": "Stationary", "in service": "Maintenance",
}

STALE_WARN_DAYS = 3        # beyond this the reading is suspect
STALE_REJECT_DAYS = 14     # beyond this the position is not usable at all


def load_iloca(pattern: str | None = None) -> tuple[pd.DataFrame, IngestLog]:
    files = sorted(glob.glob(pattern or str(RAW / "iloca" / "iloca_export_*.csv")))
    log = IngestLog("iloca", files=len(files))
    frames = []
    for fp in files:
        df = pd.read_csv(fp, dtype=str)
        df["source_file"] = Path(fp).name
        frames.append(df)
    if not frames:
        raise FileNotFoundError("no iLoca exports found")
    raw = pd.concat(frames, ignore_index=True)
    log.rows_in = len(raw)

    export_date = pd.to_datetime(raw["export_date"]).dt.normalize()
    gps_ts = pd.to_datetime(raw["gps_timestamp"], format="%Y-%m-%dT%H:%M:%SZ")

    out = pd.DataFrame({
        "date": export_date,
        "reported_at": gps_ts,
        "trailer_unit": raw["unit_no"].map(unit_str),
        "status_raw": raw["status_desc"].str.strip(),
        "lat": pd.to_numeric(raw["lat"], errors="coerce"),
        "lon": pd.to_numeric(raw["lon"], errors="coerce"),
        "city": raw["city"].str.strip(),
        "state": raw["state"].str.strip().str.upper(),
        "source_file": raw["source_file"],
        "tracker": "ILOCA",
    })
    out["status_hint"] = out["status_raw"].str.lower().map(ILOCA_STATUS_MAP)
    out["gps_age_days"] = (export_date - gps_ts.dt.normalize()).dt.days.clip(lower=0)

    # Fall back to the town centroid when the coordinate columns are null but
    # the city/state columns are populated.
    missing = out["lat"].isna() & out["city"].notna()
    filled = 0
    for i in out.index[missing]:
        key = (out.at[i, "city"], out.at[i, "state"])
        if key in TOWNS:
            out.at[i, "lat"], out.at[i, "lon"] = TOWNS[key]
            filled += 1
    log.note("coords_backfilled_from_city", filled)
    log.note("null_coords_remaining", int(out["lat"].isna().sum()))
    log.note("stale_gps_over_3d", int((out["gps_age_days"] > STALE_WARN_DAYS).sum()))
    log.note("stale_gps_over_14d", int((out["gps_age_days"] > STALE_REJECT_DAYS).sum()))

    out["position_text"] = out["city"].fillna("") + ", " + out["state"].fillna("")
    out["odometer"] = pd.NA
    out["motion"] = pd.NA
    log.rows_out = len(out)
    return out, log


# ---------------------------------------------------------------------------
# Roster sheet -- hand-maintained, and therefore advisory only.
# ---------------------------------------------------------------------------
def load_roster(path: str | None = None) -> tuple[pd.DataFrame, IngestLog]:
    fp = Path(path or RAW / "roster" / "weekly_asset_review.xlsx")
    log = IngestLog("roster", files=1)
    raw = pd.read_excel(fp, sheet_name="Asset Review", dtype=str)
    log.rows_in = len(raw)

    out = pd.DataFrame({
        "truck_unit": raw["Truck #"].map(unit_str),
        "driver": raw["Driver"].map(canonical_driver),
        "trailer_unit": raw["Trailer #"].map(unit_str),
        "authority": raw["Authority"].str.strip(),
        "notes": raw["Notes"].fillna("").str.strip(),
    })

    dup_trailers = (out.dropna(subset=["trailer_unit"])
                      .duplicated(subset=["trailer_unit"], keep=False))
    log.note("trailer_claimed_by_two_trucks", int(dup_trailers.sum()))
    log.note("trucks_without_trailer", int(out["trailer_unit"].isna().sum()))
    dup_trucks = out.duplicated(subset=["truck_unit"], keep=False)
    log.note("duplicate_truck_rows", int(dup_trucks.sum()))
    log.rows_out = len(out)
    return out, log


# ---------------------------------------------------------------------------
# Invoice register
# ---------------------------------------------------------------------------
def load_invoices(register: str | None = None,
                  line_items: str | None = None
                  ) -> tuple[pd.DataFrame, pd.DataFrame, IngestLog]:
    rp = Path(register or RAW / "invoices" / "invoice_register.csv")
    lp = Path(line_items or RAW / "invoices" / "invoice_line_items.csv")
    log = IngestLog("invoices", files=2)

    raw = pd.read_csv(rp, dtype=str)
    log.rows_in = len(raw)
    inv = pd.DataFrame({
        "invoice_no": raw["Invoice #"].str.strip(),
        "invoice_date": pd.to_datetime(raw["Date"]),
        "unit_no": raw["Unit #"].map(unit_str),
        "asset_type": raw["Asset Type"].str.strip().str.lower(),
        "shop_name": raw["Shop"].str.strip(),
        "shop_address": raw["Shop Address"].str.strip(),
        "category": raw["Classification"].str.strip(),
        "component": raw["Component"].str.strip(),
        "description": raw["Description"].str.strip(),
        "odometer": pd.to_numeric(raw["Odometer"], errors="coerce"),
        "total_amount": pd.to_numeric(raw["Total Paid"], errors="coerce"),
        "payer": raw["Payer"].str.strip(),
    })
    inv["shop_city"] = inv["shop_address"].str.split(",").str[-2].str.strip()
    inv["shop_state"] = inv["shop_address"].str.split(",").str[-1].str.strip()

    lines = pd.read_csv(lp)
    lines["unit_no"] = lines["unit_no"].map(unit_str)
    lines["invoice_date"] = pd.to_datetime(lines["invoice_date"])

    log.note("missing_unit_no", int(inv["unit_no"].isna().sum()))
    log.note("missing_amount", int(inv["total_amount"].isna().sum()))
    log.note("duplicate_invoice_no", int(inv.duplicated(subset=["invoice_no"]).sum()))
    # Same unit, same shop, same day, same amount: a candidate double-entry.
    same_day = inv.duplicated(subset=["unit_no", "shop_name", "invoice_date",
                                      "total_amount"], keep=False)
    log.note("possible_double_entry", int(same_day.sum()))
    log.rows_out = len(inv)
    return inv, lines, log


def load_all() -> dict:
    """Load every feed and return the frames plus the ingestion logs."""
    eld, l1 = load_eld()
    orb, l2 = load_orb()
    iloca, l3 = load_iloca()
    roster, l4 = load_roster()
    inv, lines, l5 = load_invoices()
    return dict(eld=eld, orb=orb, iloca=iloca, roster=roster,
                invoices=inv, invoice_lines=lines,
                logs=[l1, l2, l3, l4, l5])


if __name__ == "__main__":
    d = load_all()
    for lg in d["logs"]:
        print(lg)
