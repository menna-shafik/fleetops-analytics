"""
Maintenance invoice generator.

Scope note, which matters for reading every cost figure in this project:
these are **shop maintenance and repair invoices only**.  Fuel, tolls, driver
pay, insurance, tractor lease and warranty-covered work are not in the
invoice workflow and are therefore not in this dataset.

Invoices are built from the bottom up -- labour hours at the shop's own rate,
parts lines, shop supplies, then tax -- rather than by drawing a total.  That
is what produces a realistic line-item count per invoice and lets the analysis
separate parts spend from labour spend.
"""

from __future__ import annotations

import random
from datetime import timedelta

import pandas as pd

from . import fleet as F

BASE_LABOR_RATE = 132.0          # USD/hour, fleet-average 2026 shop rate

# State sales tax applied to parts only.
PARTS_TAX = {"IL": 0.0825, "OH": 0.0725, "IN": 0.0700, "TX": 0.0825,
             "TN": 0.0950, "MO": 0.0760, "GA": 0.0800, "IA": 0.0700,
             "MN": 0.0788, "AZ": 0.0860}

COMPONENTS = {
    "pm_check":   ["Engine oil & filters", "Chassis lube & PM A", "PM B service"],
    "inspection": ["Annual DOT inspection", "FHWA periodic inspection"],
    "service":    ["Aftertreatment / DPF", "Air system", "Electrical", "Cooling system",
                   "Lighting", "Suspension", "Starter / alternator", "HVAC",
                   "Fifth wheel", "Exhaust", "Steering", "Fuel system"],
    "repair":     ["Aftertreatment / DPF", "Engine", "Transmission", "Cooling system",
                   "Electrical", "Air system", "Differential", "Turbocharger",
                   "Clutch", "Suspension"],
    "roadside":   ["Tow & recovery", "Roadside tyre", "Jump start / batteries",
                   "Air line failure", "Fuel system"],
    "tires":      ["Drive tyres", "Steer tyres", "Trailer tyres"],
    "brakes":     ["Brake shoes & drums", "Air brake valves", "Brake chambers"],
    "structural": ["Landing gear", "Rear doors", "Floor repair", "Roof panel",
                   "Side panel", "Mudflaps & lights"],
}

# labour hours (lo, hi), parts lines (lo, hi), per-parts-line cost (lo, hi)
PROFILE = {
    ("truck", "pm_check"):   ((1.0, 1.7), (2, 3), (22, 44)),
    ("truck", "inspection"): ((0.7, 1.2), (0, 2), (15, 42)),
    ("truck", "service"):    ((0.5, 1.6), (1, 3), (24, 86)),
    ("truck", "tires"):      ((0.4, 1.0), (1, 2), (240, 300)),
    ("truck", "brakes"):     ((1.8, 3.6), (2, 3), (80, 190)),
    ("truck", "repair"):     ((0.9, 2.6), (1, 2), (55, 215)),
    ("truck", "roadside"):   ((1.1, 2.6), (0, 2), (105, 300)),
    ("trailer", "pm_check"): ((0.7, 1.3), (1, 2), (20, 42)),
    ("trailer", "inspection"): ((0.6, 1.1), (0, 1), (14, 36)),
    ("trailer", "repair"):   ((0.7, 2.2), (1, 2), (40, 165)),
    ("trailer", "tires"):    ((0.4, 0.9), (1, 2), (215, 295)),
    ("trailer", "structural"): ((1.2, 3.2), (1, 2), (70, 215)),
}

SEVERITY_SCALE = {"routine": 1.00, "minor": 1.00, "mid": 1.30, "major": 1.90}

# Fraction of repair-type jobs that come back for the same component within a
# month.  Surfacing these is one of the project's findings, so they are seeded
# explicitly rather than left to chance.
COMEBACK_RATE = 0.055


# A unit's invoices are paid by the authority it runs under.  Entry errors
# against this rule are injected downstream, in the raw-source writer.
_AUTHORITY: dict[str, str] = {t.unit: t.authority for t in F.TRUCKS}
_AUTHORITY.update({F.truck_unit(t): t.authority for t in F.TRUCKS})
_AUTHORITY.update({t.unit: t.authority for t in F.TRAILERS})


def _shop(name: str) -> F.Shop:
    return next(s for s in F.SHOPS if s.name == name)


def _invoice_lines(kind: str, asset_type: str, severity: str, shop: F.Shop,
                   component: str, rng: random.Random) -> list[dict]:
    hrs_r, n_r, cost_r = PROFILE[(asset_type, kind)]
    scale = SEVERITY_SCALE.get(severity, 1.0)
    rate = BASE_LABOR_RATE * shop.price_index

    lines: list[dict] = []
    hours = round(rng.uniform(*hrs_r) * scale, 1)
    lines.append(dict(line_type="Labor",
                      description=f"{component} - labor {hours:.1f}hr",
                      qty=hours, unit_price=round(rate, 2),
                      amount=round(hours * rate, 2)))

    if kind == "tires":
        n_parts = rng.choices([1, 2, 3, 4], weights=[0.63, 0.27, 0.07, 0.03], k=1)[0]
    else:
        n_parts = rng.randint(*n_r)
        if severity in ("mid", "major"):
            n_parts = min(n_parts + 1, 5)

    parts_total = 0.0
    for _ in range(n_parts):
        unit_price = round(rng.uniform(*cost_r) * (1.0 if kind == "tires" else scale)
                           * shop.price_index, 2)
        qty = 1 if kind != "tires" else 1
        amt = round(unit_price * qty, 2)
        parts_total += amt
        lines.append(dict(line_type="Parts", description=f"{component} - part",
                          qty=qty, unit_price=unit_price, amount=amt))

    if parts_total > 0:
        supplies = round(parts_total * rng.uniform(0.025, 0.055), 2)
        lines.append(dict(line_type="Shop supplies", description="Shop supplies",
                          qty=1, unit_price=supplies, amount=supplies))
        tax = round(parts_total * PARTS_TAX.get(shop.state, 0.075), 2)
        lines.append(dict(line_type="Tax", description=f"Sales tax ({shop.state})",
                          qty=1, unit_price=tax, amount=tax))
    return lines


def build_invoices(events: pd.DataFrame, truck_truth: pd.DataFrame,
                   seed: int = 77115) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Turn service events into invoice headers plus line items.

    Returns (invoice_headers, invoice_lines).
    """
    rng = random.Random(seed)

    odo_lookup = (truck_truth.set_index(["truck_unit", "date"])["odometer"].to_dict())

    rows = events.to_dict("records")

    # Seed comebacks: a share of real repairs return for the same component.
    extra: list[dict] = []
    for e in rows:
        if e["kind"] in ("repair", "brakes", "roadside", "structural") \
                and rng.random() < COMEBACK_RATE:
            follow = dict(e)
            follow["date"] = e["date"] + timedelta(days=rng.randint(4, 27))
            if follow["date"] <= F.PERIOD_END:
                follow["severity"] = "minor"
                follow["_comeback_of"] = e["kind"]
                follow["_force_component"] = True
                extra.append(follow)
    rows.extend(extra)
    rows.sort(key=lambda r: (r["date"], str(r["unit"])))

    seq: dict[str, int] = {}
    last_component: dict[tuple, str] = {}

    headers, lines = [], []
    for e in rows:
        shop = _shop(e["shop"])
        kind, asset_type = e["kind"], e["asset_type"]
        key = (e["unit"], kind)
        if e.get("_force_component") and key in last_component:
            component = last_component[key]
        else:
            component = rng.choice(COMPONENTS[kind])
            last_component[key] = component

        n = seq.get(shop.name, rng.randrange(1200, 8600))
        seq[shop.name] = n + rng.randint(3, 41)
        words = [w for w in shop.name.split() if w[0].isalpha()]
        prefix = "".join(w[0] for w in words[:3]).upper()
        invoice_no = f"{prefix}-{n:06d}"

        il = _invoice_lines(kind, asset_type, e["severity"], shop, component, rng)
        total = round(sum(x["amount"] for x in il), 2)

        odometer = None
        if kind == "pm_check" and asset_type == "truck":
            odometer = odo_lookup.get((e["unit"], e["date"]))

        headers.append(dict(
            invoice_no=invoice_no,
            invoice_date=e["date"],
            unit_no=e["unit"],
            asset_type=asset_type,
            shop_name=shop.name,
            shop_address=f"{shop.address}, {shop.city}, {shop.state}",
            shop_city=shop.city,
            shop_state=shop.state,
            shop_kind=shop.kind,
            category={"pm_check": "PM check", "inspection": "Inspection",
                      "service": "Repair", "repair": "Repair",
                      "roadside": "Roadside", "tires": "Tires",
                      "brakes": "Brakes", "structural": "Repair"}[kind],
            component=component,
            description=f"{component} - {kind.replace('_', ' ')}",
            severity=e["severity"],
            odometer=odometer,
            total_amount=total,
            payer=_AUTHORITY.get(e["unit"], "AMG"),
        ))
        for ln in il:
            lines.append(dict(invoice_no=invoice_no, unit_no=e["unit"],
                              invoice_date=e["date"], **ln))

    return pd.DataFrame(headers), pd.DataFrame(lines)


if __name__ == "__main__":
    from .simulate import simulate
    tt, tr, ev = simulate()
    inv, ln = build_invoices(ev, tt)
    print("invoices:", len(inv), "line items:", len(ln))
    print("total spend: ${:,.2f}".format(inv.total_amount.sum()))
    print("mean invoice: ${:,.2f}".format(inv.total_amount.mean()))
    print("median invoice: ${:,.2f}".format(inv.total_amount.median()))
    print("lines per invoice:", round(len(ln) / len(inv), 2))
    top = inv.groupby("shop_name").total_amount.sum().sort_values(ascending=False)
    print("\nvendor share:")
    for k, v in top.items():
        print(f"  {v/inv.total_amount.sum():6.1%}  ${v:>10,.0f}  {k}")
    print("\nby category:")
    print(inv.groupby("category").total_amount.agg(["count", "sum", "mean"]).round(0))
