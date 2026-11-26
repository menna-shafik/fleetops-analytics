"""
End-to-end pipeline.  One command, raw files to queryable warehouse.

    python -m src.fleetops.pipeline

Stages, in order: ingest -> clean -> match -> validate -> warehouse, with the
processed tables written to `data/processed/` for the Excel and Power BI
layers, and the data-quality report written to `reports/`.
"""

from __future__ import annotations

import time
from pathlib import Path

import pandas as pd

from . import warehouse
from .clean import clean_all
from .ingest import load_all
from .match import derive_power_only, match_all, score
from .validate import naive_frames, record_accuracy, report_frame, run_checks

ROOT = Path(__file__).resolve().parents[2]
PROCESSED = ROOT / "data" / "processed"
REPORTS = ROOT / "reports"
TRUTH = ROOT / "data" / "_ground_truth" / "truck_truth.csv.gz"


def run(verbose: bool = True) -> dict:
    t0 = time.time()

    def say(msg: str) -> None:
        if verbose:
            print(msg)

    say("[1/5] ingest")
    raw = load_all()
    for lg in raw["logs"]:
        say(f"      {lg}")

    say("[2/5] clean")
    cleaned = clean_all(raw)
    if verbose:
        print(cleaned["report"])

    say("[3/5] match")
    power_only = derive_power_only(cleaned["trucks"], cleaned["trailers"])
    assignments = match_all(cleaned["trucks"], cleaned["trailers"], raw["roster"])
    say(f"      power-only tractors detected from position data: "
        f"{', '.join(sorted(power_only))}")
    say(f"      {len(assignments):,} tractor-days resolved, "
        f"{int(assignments['needs_confirmation'].sum()):,} flagged for confirmation "
        f"({assignments['needs_confirmation'].mean():.1%})")

    say("[4/5] validate")
    nv = naive_frames(raw)
    before = run_checks(nv["trucks"], nv["trailers"], nv["invoices"],
                        nv["invoice_lines"])
    after = run_checks(cleaned["trucks"], cleaned["trailers"],
                       cleaned["invoices"], cleaned["invoice_lines"], assignments)
    acc_before, acc_after = record_accuracy(before), record_accuracy(after)
    say(f"      raw     : {acc_before['checks_failed']} checks failing, "
        f"{acc_before['records_failed']:,} bad records "
        f"({acc_before['accuracy']:.2%} clean)")
    say(f"      cleaned : {acc_after['checks_failed']} checks failing, "
        f"{acc_after['records_failed']:,} bad records "
        f"({acc_after['accuracy']:.4%} clean)")

    matcher_score = None
    if TRUTH.exists():
        matcher_score = score(assignments, pd.read_csv(TRUTH), raw["roster"])
        if verbose:
            s = matcher_score.copy()
            s["accuracy"] = (s["accuracy"] * 100).round(2).astype(str) + "%"
            print(s.to_string(index=False))

    say("[5/5] warehouse")
    PROCESSED.mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(parents=True, exist_ok=True)
    cleaned["trucks"].to_csv(PROCESSED / "truck_days.csv", index=False)
    cleaned["trailers"].to_csv(PROCESSED / "trailer_days.csv", index=False)
    cleaned["invoices"].to_csv(PROCESSED / "invoices.csv", index=False)
    cleaned["invoice_lines"].to_csv(PROCESSED / "invoice_lines.csv", index=False)
    assignments.to_csv(PROCESSED / "assignments.csv", index=False)

    cleaned["report"].frame().to_csv(REPORTS / "cleaning_rules_applied.csv",
                                     index=False)
    report_frame(after).to_csv(REPORTS / "validation_checks.csv", index=False)
    if matcher_score is not None:
        matcher_score.to_csv(REPORTS / "matcher_accuracy.csv", index=False)

    db = warehouse.build(cleaned, assignments, power_only)
    say(f"      warehouse written to {db.relative_to(ROOT)}")
    say(f"done in {time.time() - t0:.1f}s")

    return dict(raw=raw, cleaned=cleaned, assignments=assignments,
                power_only=power_only, checks_before=before, checks_after=after,
                accuracy_before=acc_before, accuracy_after=acc_after,
                matcher_score=matcher_score, db=db)


if __name__ == "__main__":
    run()
