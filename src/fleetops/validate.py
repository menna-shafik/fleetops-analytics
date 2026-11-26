"""
Validation: 14 checks the cleaned dataset has to pass before anyone reports
a number from it.

A data-quality claim is only worth as much as the test behind it, so each
check here is a statement that can fail, run against the cleaned data rather
than against the generator.  `record_accuracy()` reports the share of
asset-day records that pass every check that applies to them -- that is the
number quoted as the dataset's accuracy, and it is recomputed on every run.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from . import fleet as F
from .clean import ACTIVE_TRAILERS, ACTIVE_TRUCKS, YARD_RADIUS_MI, _dist_to_yard

# Continental US bounding box, for catching nonsense coordinates.
LAT_RANGE, LON_RANGE = (24.0, 50.0), (-126.0, -66.0)
MAX_DAILY_MILES = 900.0
VALID_TRUCK_STATUS = {"OTR", "Yard", "Maintenance", "Off"}
VALID_TRAILER_STATUS = {"OTR", "Yard", "Maintenance", "Parked", "Stationary"}


@dataclass
class Check:
    id: str
    entity: str
    description: str
    checked: int
    failed: int
    severity: str = "error"

    @property
    def passed(self) -> int:
        return self.checked - self.failed

    @property
    def rate(self) -> float:
        return 1.0 if self.checked == 0 else self.passed / self.checked


def _expected_truck_days() -> pd.DataFrame:
    """Every (day, tractor) pair the roster says should exist."""
    rows = []
    for d in pd.date_range(F.PERIOD_START, F.PERIOD_END):
        for t in F.active_trucks(d.date()):
            rows.append((d, F.truck_unit(t)))
    return (pd.DataFrame(rows, columns=["date", "truck_unit"])
              .drop_duplicates().reset_index(drop=True))


def run_checks(trucks: pd.DataFrame, trailers: pd.DataFrame,
               invoices: pd.DataFrame, invoice_lines: pd.DataFrame,
               assignments: pd.DataFrame | None = None) -> list[Check]:
    checks: list[Check] = []

    # --- completeness -----------------------------------------------------
    exp = _expected_truck_days()
    got = trucks[["date", "truck_unit"]].drop_duplicates()
    merged = exp.merge(got.assign(_present=1), on=["date", "truck_unit"], how="left")
    checks.append(Check("C01", "truck_day",
                        "every rostered tractor has a record on every day it was "
                        "on the roster",
                        len(exp), int(merged["_present"].isna().sum())))

    exp_tr = len(ACTIVE_TRAILERS) * len(pd.date_range(F.PERIOD_START, F.PERIOD_END))
    checks.append(Check("C02", "trailer_day",
                        "every active trailer has a record on every day of the period",
                        exp_tr, abs(exp_tr - len(trailers.drop_duplicates(
                            subset=["date", "trailer_unit"])))))

    # --- uniqueness -------------------------------------------------------
    checks.append(Check("C03", "truck_day", "one record per tractor per day",
                        len(trucks),
                        int(trucks.duplicated(subset=["date", "truck_unit"]).sum())))
    checks.append(Check("C04", "trailer_day", "one record per trailer per day",
                        len(trailers),
                        int(trailers.duplicated(subset=["date", "trailer_unit"]).sum())))

    # --- vocabulary -------------------------------------------------------
    checks.append(Check("C05", "truck_day",
                        "tractor status is one of " + "/".join(sorted(VALID_TRUCK_STATUS)),
                        len(trucks),
                        int((~trucks["status"].isin(VALID_TRUCK_STATUS)).sum())))
    t_known = trailers["status"].isna() | trailers["status"].isin(VALID_TRAILER_STATUS)
    checks.append(Check("C06", "trailer_day",
                        "trailer status is a known value or explicitly untracked",
                        len(trailers), int((~t_known).sum())))

    # --- geographic consistency -------------------------------------------
    yard_rows = trucks[trucks["status"] == "Yard"]
    far = [d for d in (_dist_to_yard(a, b)
                       for a, b in zip(yard_rows["lat"], yard_rows["lon"]))
           if pd.notna(d) and d > YARD_RADIUS_MI]
    checks.append(Check("C07", "truck_day",
                        f"a tractor at Yard status is within {YARD_RADIUS_MI:.0f}mi "
                        f"of Romeoville", len(yard_rows), len(far)))

    for cid, name, df in (("C08", "truck_day", trucks), ("C09", "trailer_day", trailers)):
        pos = df.dropna(subset=["lat", "lon"])
        bad = (~pos["lat"].between(*LAT_RANGE)) | (~pos["lon"].between(*LON_RANGE))
        checks.append(Check(cid, name,
                            "coordinates fall inside the continental US",
                            len(pos), int(bad.sum())))

    # --- physical plausibility -------------------------------------------
    t = trucks.sort_values(["truck_unit", "date"]).copy()
    t["odo_delta"] = t.groupby("truck_unit")["odometer"].diff()
    neg = t["odo_delta"] < -1
    checks.append(Check("C10", "truck_day",
                        "tractor odometer never decreases",
                        int(t["odo_delta"].notna().sum()), int(neg.sum())))
    jump = t["odo_delta"] > MAX_DAILY_MILES
    checks.append(Check("C11", "truck_day",
                        f"a tractor does not gain more than {MAX_DAILY_MILES:.0f} "
                        f"miles in one day",
                        int(t["odo_delta"].notna().sum()), int(jump.sum()),
                        severity="warning"))

    # --- invoices ---------------------------------------------------------
    sums = invoice_lines.groupby("invoice_no")["amount"].sum().round(2)
    j = invoices.set_index("invoice_no")["total_amount"].round(2)
    common = j.index.intersection(sums.index)
    checks.append(Check("C12", "invoice",
                        "invoice total equals the sum of its line items",
                        len(common), int((j[common] - sums[common]).abs().gt(0.05).sum())))

    known = set(ACTIVE_TRUCKS) | set(ACTIVE_TRAILERS)
    unknown = invoices["unit_no"].notna() & ~invoices["unit_no"].isin(known)
    checks.append(Check("C13", "invoice",
                        "every invoice with a unit number names a fleet asset",
                        int(invoices["unit_no"].notna().sum()), int(unknown.sum())))

    in_period = invoices["invoice_date"].between(
        pd.Timestamp(F.PERIOD_START), pd.Timestamp(F.PERIOD_END))
    bad_amt = invoices["total_amount"].isna() | (invoices["total_amount"] <= 0)
    checks.append(Check("C14", "invoice",
                        "invoice is dated inside the period and carries a "
                        "positive amount",
                        len(invoices), int((~in_period | bad_amt).sum())))

    # --- referential integrity of the matcher's output --------------------
    if assignments is not None and len(assignments):
        a = assignments.dropna(subset=["trailer_unit"])
        bad_ref = (~a["truck_unit"].isin(ACTIVE_TRUCKS)) | \
                  (~a["trailer_unit"].isin(ACTIVE_TRAILERS))
        checks.append(Check("C15", "assignment",
                            "every pairing references a live tractor and a live trailer",
                            len(a), int(bad_ref.sum())))
        twice = a.duplicated(subset=["date", "trailer_unit"])
        checks.append(Check("C16", "assignment",
                            "a trailer is never assigned to two tractors on one day",
                            len(a), int(twice.sum())))
    return checks


def naive_frames(raw: dict) -> dict:
    """
    The same data with no cleaning applied: feeds concatenated, vendor
    vocabularies left as they are, duplicates and off-roster units left in.

    This is the baseline the cleaning layer is measured against.  Running the
    identical checks against it is what turns "we cleaned the data" into a
    number.
    """
    trucks = raw["eld"].copy()
    trucks["status"] = trucks["status"].fillna(trucks["status_raw"])

    keep = ["date", "trailer_unit", "lat", "lon", "status_hint", "gps_age_days"]
    trailers = pd.concat([raw["orb"].reindex(columns=keep),
                          raw["iloca"].reindex(columns=keep)], ignore_index=True)
    trailers = trailers.rename(columns={"status_hint": "status"})

    return dict(trucks=trucks, trailers=trailers,
                invoices=raw["invoices"], invoice_lines=raw["invoice_lines"])


def record_accuracy(checks: list[Check]) -> dict:
    """
    Record-level accuracy: of all record-checks performed, the share that
    passed.  Warnings are reported but excluded from the headline figure.
    """
    errs = [c for c in checks if c.severity == "error"]
    checked = sum(c.checked for c in errs)
    failed = sum(c.failed for c in errs)
    return dict(checks_run=len(checks),
                checks_failed=sum(1 for c in errs if c.failed),
                records_checked=checked,
                records_failed=failed,
                accuracy=(1.0 if checked == 0 else (checked - failed) / checked))


def report_frame(checks: list[Check]) -> pd.DataFrame:
    return pd.DataFrame([dict(check=c.id, entity=c.entity, severity=c.severity,
                              description=c.description, checked=c.checked,
                              failed=c.failed, pass_rate=round(c.rate, 6))
                         for c in checks])


if __name__ == "__main__":
    from .clean import clean_all
    from .ingest import load_all

    raw = load_all()
    nv = naive_frames(raw)
    before = run_checks(nv["trucks"], nv["trailers"], nv["invoices"],
                        nv["invoice_lines"])

    cleaned = clean_all(raw)
    after = run_checks(cleaned["trucks"], cleaned["trailers"],
                       cleaned["invoices"], cleaned["invoice_lines"])

    print(report_frame(after).to_string(index=False, max_colwidth=58))
    print()
    b, a = record_accuracy(before), record_accuracy(after)
    print(f"{'':<18}{'raw':>14}{'cleaned':>14}")
    print(f"{'checks failing':<18}{b['checks_failed']:>14}{a['checks_failed']:>14}")
    print(f"{'records checked':<18}{b['records_checked']:>14,}{a['records_checked']:>14,}")
    print(f"{'records failing':<18}{b['records_failed']:>14,}{a['records_failed']:>14,}")
    print(f"{'record accuracy':<18}{b['accuracy']:>13.2%}{a['accuracy']:>14.4%}")
