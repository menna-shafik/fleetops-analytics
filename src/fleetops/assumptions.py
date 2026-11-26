"""
Financial and operational assumptions, in one place and on the record.

Every dollar figure in this project that is not read straight off an invoice
depends on one of these.  They are collected here, loaded into the warehouse
as `ref_assumption`, and joined to from the SQL rather than hard-coded in each
query, so that the Excel layer, the Power BI model and the SQL all move
together when an assumption changes -- and so a reader can disagree with a
number by disagreeing with a stated input rather than guessing at one.

Invoice spend itself is measured, not assumed.  Opportunity cost is not: it
rests on the revenue and variable-cost figures below and should be read as an
order of magnitude, not an exact loss.
"""

from __future__ import annotations

ASSUMPTIONS: list[dict] = [
    dict(key="revenue_per_mile", value=2.05, unit="USD/mi",
         note="Average dry-van linehaul revenue including fuel surcharge",
         source="Fleet's own 2026 rate assumption"),
    dict(key="variable_cost_per_mile", value=1.38, unit="USD/mi",
         note="Fuel, driver pay, tolls, tyres and maintenance per mile",
         source="Fleet's own 2026 cost assumption"),
    dict(key="contribution_per_mile", value=0.67, unit="USD/mi",
         note="revenue_per_mile less variable_cost_per_mile",
         source="Derived"),
    dict(key="pm_interval_miles", value=25000.0, unit="mi",
         note="Target interval between PM services",
         source="OEM maintenance schedule"),
    dict(key="pm_interval_tolerance", value=0.10, unit="fraction",
         note="Interval overrun treated as still compliant",
         source="Fleet policy"),
    dict(key="trailer_daily_holding_cost", value=11.50, unit="USD/day",
         note="Lease, insurance, registration and yard cost per trailer per day",
         source="Fleet's own trailer cost assumption"),
    dict(key="warranty_recovery_rate", value=0.60, unit="fraction",
         note="Share of a comeback repair typically recoverable from the shop "
              "under a parts-and-labour warranty",
         source="Conservative estimate"),
]

BY_KEY = {a["key"]: a["value"] for a in ASSUMPTIONS}
