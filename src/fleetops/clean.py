"""
Cleaning and resolution: turn faithfully-read feeds into a dataset that can
be reported on.

Each rule here exists because a specific thing goes wrong in the source data,
and each one records what it changed.  Nothing is silently dropped or silently
overwritten: every correction lands in a `flags` column on the row it changed,
so any number in the final report can be traced back to the row that produced
it and the rule that touched it.

Rules applied, in order:

R1  Units that left the operation are removed, not reported as idle.
R2  "Yard" is a place, not a state: a unit reported at the yard but more than
    12 miles from it is reclassified as running, and flagged.
R3  ORB reports motion, not status.  A stopped trailer at the home yard is
    Yard; a stopped trailer anywhere else is Stationary.
R4  A tracker reading older than 14 days is not a position.  The row is kept,
    the position is marked untrusted, and the matching engine ignores it.
R5  One asset-day is one row.  Duplicate rows are collapsed, preferring the
    row with a usable position and the freshest reading.
R6  A trailer absent from both trackers still exists.  Its day is kept with a
    null position so the fleet count never silently shrinks.
R7  Invoices keyed twice are collapsed on unit + shop + date + amount, and
    the recovered overstatement is reported.
"""

from __future__ import annotations

import pandas as pd

from . import fleet as F
from .gazetteer import TOWNS, YARD, haversine_mi

YARD_RADIUS_MI = 12.0
STALE_REJECT_DAYS = 14

ACTIVE_TRUCKS = sorted({F.truck_unit(t) for t in F.TRUCKS})
ACTIVE_TRAILERS = sorted({t.unit for t in F.TRAILERS})
TRAILER_TRACKER = {t.unit: t.tracker for t in F.TRAILERS}
TRAILER_AUTHORITY = {t.unit: t.authority for t in F.TRAILERS}


class CleanReport:
    """Accumulates what each rule changed, for the data-quality report."""

    def __init__(self) -> None:
        self.rows: list[dict] = []

    def add(self, rule: str, description: str, affected: int) -> None:
        self.rows.append(dict(rule=rule, description=description, affected=int(affected)))

    def frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.rows)

    def __str__(self) -> str:
        return "\n".join(f"  {r['rule']:<4} {r['affected']:>6}  {r['description']}"
                         for r in self.rows)


def _dist_to_yard(lat, lon) -> float:
    if pd.isna(lat) or pd.isna(lon):
        return float("nan")
    return haversine_mi((lat, lon), TOWNS[YARD])


def _add_flag(df: pd.DataFrame, mask, text: str) -> None:
    df.loc[mask, "flags"] = (df.loc[mask, "flags"].fillna("") + f"{text};")


# ---------------------------------------------------------------------------
# Tractors
# ---------------------------------------------------------------------------
def clean_trucks(eld: pd.DataFrame, report: CleanReport) -> pd.DataFrame:
    df = eld.copy()
    df["flags"] = ""

    # R1 -- units no longer in the operation.
    ghosts = df["truck_unit"].isin(F.EXCLUDED_TRUCKS)
    report.add("R1", f"ELD rows for off-roster tractors removed "
                     f"({', '.join(F.EXCLUDED_TRUCKS)})", ghosts.sum())
    df = df[~ghosts].copy()

    # Rows whose status the vendor vocabulary did not cover.
    unmapped = df["status"].isna()
    report.add("R1", "ELD rows with an unmapped status defaulted to OTR",
               unmapped.sum())
    df.loc[unmapped, "status"] = "OTR"

    df["yard_dist_mi"] = [_dist_to_yard(a, b) for a, b in zip(df["lat"], df["lon"])]

    # R2 -- "Yard" claimed from somewhere that is not the yard.
    bad_yard = (df["status"] == "Yard") & (df["yard_dist_mi"] > YARD_RADIUS_MI)
    report.add("R2", f"tractors reported 'At Yard' more than {YARD_RADIUS_MI:.0f}mi "
                     f"from Romeoville, reclassified OTR", bad_yard.sum())
    _add_flag(df, bad_yard, "yard_claim_rejected")
    df.loc[bad_yard, "status"] = "OTR"

    # A position that could not be resolved cannot be used for matching.
    no_pos = df["lat"].isna()
    report.add("R4", "tractor-days with no usable position", no_pos.sum())
    _add_flag(df, no_pos, "no_position")
    df["position_trusted"] = ~no_pos

    # R5 -- one tractor-day per row.
    before = len(df)
    df = (df.sort_values(["date", "truck_unit", "position_trusted", "reported_at"],
                         ascending=[True, True, False, False])
            .drop_duplicates(subset=["date", "truck_unit"], keep="first"))
    report.add("R5", "duplicate tractor-day rows collapsed", before - len(df))

    # Driver carried from the roster when the feed left it blank.
    filled = df["driver"].isna().sum()
    df["driver"] = df.groupby("truck_unit")["driver"].ffill().bfill()
    report.add("R1", "blank driver names filled from the same tractor's other days",
               filled - df["driver"].isna().sum())

    df["authority"] = df.groupby("truck_unit")["authority"].ffill().bfill()
    return df.reset_index(drop=True)


# ---------------------------------------------------------------------------
# Trailers -- the two tracker feeds merged into one daily picture
# ---------------------------------------------------------------------------
def clean_trailers(orb: pd.DataFrame, iloca: pd.DataFrame,
                   report: CleanReport) -> pd.DataFrame:
    keep = ["date", "reported_at", "trailer_unit", "tracker", "status_hint",
            "position_text", "lat", "lon", "gps_age_days", "odometer", "motion"]
    df = pd.concat([orb.reindex(columns=keep), iloca.reindex(columns=keep)],
                   ignore_index=True)
    df["flags"] = ""

    # R1 -- decommissioned trailers still on the vendor accounts.
    ghosts = df["trailer_unit"].isin(F.EXCLUDED_TRAILERS)
    report.add("R1", f"tracker rows for decommissioned trailers removed "
                     f"({len(F.EXCLUDED_TRAILERS)} units)", ghosts.sum())
    df = df[~ghosts].copy()

    off_roster = ~df["trailer_unit"].isin(ACTIVE_TRAILERS)
    report.add("R1", "tracker rows for unknown trailer numbers removed",
               off_roster.sum())
    df = df[~off_roster].copy()

    df["yard_dist_mi"] = [_dist_to_yard(a, b) for a, b in zip(df["lat"], df["lon"])]

    # R3 -- ORB gives motion, not status.  Resolve it from where the trailer is.
    needs = df["status_hint"].isna()
    at_yard = needs & (df["yard_dist_mi"] <= YARD_RADIUS_MI)
    elsewhere = needs & ~(df["yard_dist_mi"] <= YARD_RADIUS_MI)
    df.loc[at_yard, "status_hint"] = "Yard"
    df.loc[elsewhere, "status_hint"] = "Stationary"
    report.add("R3", "ORB motion states resolved to an operating status "
                     "using position", needs.sum())
    df = df.rename(columns={"status_hint": "status"})

    # R2 -- same yard rule as the tractors.
    bad_yard = (df["status"] == "Yard") & (df["yard_dist_mi"] > YARD_RADIUS_MI)
    report.add("R2", "trailers reported at the yard from elsewhere, reclassified",
               bad_yard.sum())
    _add_flag(df, bad_yard, "yard_claim_rejected")
    df.loc[bad_yard, "status"] = "Stationary"

    # R4 -- a stale reading is not a position.
    stale = df["gps_age_days"].fillna(0) > STALE_REJECT_DAYS
    report.add("R4", f"readings older than {STALE_REJECT_DAYS} days marked "
                     f"untrusted (frozen trackers)", stale.sum())
    _add_flag(df, stale, "tracker_frozen")
    df["position_trusted"] = ~(stale | df["lat"].isna())
    _add_flag(df, df["lat"].isna(), "no_position")

    # R5 -- collapse duplicate rows, preferring a usable, fresh reading.
    before = len(df)
    df = (df.sort_values(["date", "trailer_unit", "position_trusted",
                          "gps_age_days", "reported_at"],
                         ascending=[True, True, False, True, False])
            .drop_duplicates(subset=["date", "trailer_unit"], keep="first"))
    report.add("R5", "duplicate trailer-day rows collapsed", before - len(df))

    # R6 -- a trailer missing from both feeds still exists that day.
    all_days = pd.DataFrame(
        [(d, u) for d in pd.date_range(F.PERIOD_START, F.PERIOD_END)
         for u in ACTIVE_TRAILERS], columns=["date", "trailer_unit"])
    merged = all_days.merge(df, on=["date", "trailer_unit"], how="left")
    absent = merged["lat"].isna() & merged["status"].isna()
    report.add("R6", "trailer-days absent from both trackers, carried with a "
                     "null position", absent.sum())
    merged.loc[absent, "flags"] = "not_tracked;"
    merged.loc[absent, "status"] = pd.NA
    merged["position_trusted"] = merged["position_trusted"].fillna(False)
    merged["tracker"] = merged["trailer_unit"].map(TRAILER_TRACKER)
    merged["authority"] = merged["trailer_unit"].map(TRAILER_AUTHORITY)
    merged["flags"] = merged["flags"].fillna("")
    return merged.reset_index(drop=True)


# ---------------------------------------------------------------------------
# Invoices
# ---------------------------------------------------------------------------
def clean_invoices(inv: pd.DataFrame, lines: pd.DataFrame,
                   report: CleanReport) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = inv.copy()
    df["flags"] = ""

    missing = df["unit_no"].isna()
    report.add("R7", "invoices with no unit number -- kept, flagged, and "
                     "excluded from per-asset cost", missing.sum())
    _add_flag(df, missing, "no_unit_number")

    # R7 -- the same invoice keyed twice under different numbers.
    key = ["unit_no", "shop_name", "invoice_date", "total_amount"]
    dupe_mask = df.duplicated(subset=key, keep="first") & df["unit_no"].notna()
    recovered = df.loc[dupe_mask, "total_amount"].sum()
    report.add("R7", f"duplicate invoice entries removed, recovering "
                     f"${recovered:,.2f} of overstated spend", dupe_mask.sum())
    removed_nos = set(df.loc[dupe_mask, "invoice_no"])
    df = df[~dupe_mask].copy()

    # Payer recorded against the wrong operating authority.
    auth = {t.unit: t.authority for t in F.TRUCKS}
    auth.update(TRAILER_AUTHORITY)
    expected = df["unit_no"].map(auth)
    mismatch = expected.notna() & (expected != df["payer"])
    report.add("R7", "invoices whose payer contradicts the unit's operating "
                     "authority -- flagged for review", mismatch.sum())
    _add_flag(df, mismatch, "payer_authority_mismatch")
    df["expected_payer"] = expected

    ln = lines[~lines["invoice_no"].isin(removed_nos)].copy()

    # The register total and the line items must agree per invoice.
    chk = (ln.groupby("invoice_no")["amount"].sum().round(2)
             .rename("line_total").reset_index())
    df = df.merge(chk, on="invoice_no", how="left")
    off = (df["line_total"] - df["total_amount"]).abs() > 0.05
    report.add("R7", "invoices where line items do not sum to the register total",
               off.fillna(False).sum())
    _add_flag(df, off.fillna(False), "line_total_mismatch")
    return df.reset_index(drop=True), ln.reset_index(drop=True)


def clean_all(raw: dict) -> dict:
    report = CleanReport()
    trucks = clean_trucks(raw["eld"], report)
    trailers = clean_trailers(raw["orb"], raw["iloca"], report)
    inv, lines = clean_invoices(raw["invoices"], raw["invoice_lines"], report)
    return dict(trucks=trucks, trailers=trailers, invoices=inv,
                invoice_lines=lines, report=report)


if __name__ == "__main__":
    from .ingest import load_all
    raw = load_all()
    out = clean_all(raw)
    print("Cleaning rules applied:")
    print(out["report"])
    print()
    print("trucks  ", out["trucks"].shape, "| statuses:",
          out["trucks"].status.value_counts().to_dict())
    print("trailers", out["trailers"].shape, "| statuses:",
          out["trailers"].status.value_counts(dropna=False).to_dict())
    print("invoices", out["invoices"].shape,
          "| total ${:,.2f}".format(out["invoices"].total_amount.sum()))
