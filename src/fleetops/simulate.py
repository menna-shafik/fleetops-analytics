"""
Operational simulator: produces the day-by-day ground truth for the fleet.

This module is the only place in the project that knows the truth.  Everything
downstream -- the vendor exports, the roster sheet, the invoices -- is derived
from this and then deliberately degraded, so that the cleaning, validation and
matching layers have something real to recover.

Output
------
``simulate(seed)`` returns three DataFrames:

truck_truth   : date, truck_unit, driver, authority, status, lat, lon, odometer
trailer_truth : date, trailer_unit, authority, status, lat, lon, attached_truck
events        : the maintenance / breakdown events that invoices are built from
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

from . import fleet as F
from .gazetteer import TOWNS, YARD, haversine_mi, interpolate, offset_point

# Great-circle miles -> driven miles.  Highways are not straight lines.
ROAD_FACTOR = 1.18
MILES_PER_DAY = 520.0


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def daterange(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def _starting_odometer(model_year: int, rng: random.Random) -> int:
    """Plausible accumulated mileage for a tractor of a given model year."""
    age = 2026 - model_year
    return int(max(2_000, rng.gauss(age * 108_000, age * 9_000 + 4_000)))


def _jitter(point: tuple[float, float], miles: float,
            rng: random.Random) -> tuple[float, float]:
    """Nudge a point by up to `miles`, to mimic two devices on one rig."""
    return offset_point(point, rng.uniform(0, miles), rng.uniform(0, 360))


# ---------------------------------------------------------------------------
# Per-truck itinerary
# ---------------------------------------------------------------------------
@dataclass
class DayState:
    status: str
    pos: tuple[float, float]
    miles: float = 0.0
    shop: F.Shop | None = None
    dwell: bool = False          # at a shipper/receiver, not rolling


def _pick_shop(pos: tuple[float, float], rng: random.Random,
               roadside: bool) -> F.Shop:
    """
    Choose where a repair happens.

    A fleet does not pick shops at random: it hauls work back to its primary
    vendor whenever the truck is close enough, and only uses a stranger when
    the truck is far from home or stranded.  That behaviour is exactly what
    produces the vendor concentration the analysis later measures.
    """
    candidates = [s for s in F.SHOPS if (s.kind == "roadside") == roadside] or F.SHOPS
    weights = []
    for s in candidates:
        d = haversine_mi(pos, TOWNS[(s.city, s.state)])
        pull = s.weight * math.exp(-d / 215.0)
        if s.kind == "primary":
            pull *= 1.22         # real preference for the in-network shop
        weights.append(max(pull, 1e-6))
    return rng.choices(candidates, weights=weights, k=1)[0]


def _truck_itinerary(truck: F.Truck, rng: random.Random
                     ) -> tuple[dict[date, DayState], list[dict]]:
    """Build one tractor's whole year, day by day, plus its service events."""
    start = max(truck.hired, F.PERIOD_START)
    end = min(truck.released or F.PERIOD_END, F.PERIOD_END)
    days: dict[date, DayState] = {}
    events: list[dict] = []

    pos = TOWNS[YARD]
    odo = float(_starting_odometer(truck.model_year, rng))
    miles_since_pm = rng.uniform(0, 24_000)
    cursor = start
    unit = F.truck_unit(truck)

    while cursor <= end:
        roll = rng.random()

        # --- scheduled preventive maintenance, driven by mileage ------------
        if miles_since_pm > rng.uniform(22_000, 28_000):
            shop = _pick_shop(pos, rng, roadside=False)
            pos = TOWNS[(shop.city, shop.state)]
            length = rng.choice([1, 1, 1, 2])
            for i in range(length):
                if cursor > end:
                    break
                days[cursor] = DayState("Maintenance", pos, shop=shop)
                cursor += timedelta(days=1)
            events.append(dict(date=min(cursor - timedelta(days=1), end), unit=unit,
                               asset_type="truck", kind="pm_check", shop=shop.name,
                               odometer=int(odo), severity="routine"))
            miles_since_pm = 0.0
            continue

        # --- unplanned breakdown -------------------------------------------
        age = 2026 - truck.model_year
        breakdown_p = 0.006 + 0.0022 * age
        if roll < breakdown_p:
            roadside = rng.random() < 0.34
            shop = _pick_shop(pos, rng, roadside=roadside)
            if not roadside:
                pos = TOWNS[(shop.city, shop.state)]
            length = rng.choice([1, 2, 2, 3, 4, 6])
            for _ in range(length):
                if cursor > end:
                    break
                days[cursor] = DayState("Maintenance", pos, shop=shop)
                cursor += timedelta(days=1)
            severity = "major" if length >= 4 else ("mid" if length >= 2 else "minor")
            events.append(dict(date=min(cursor - timedelta(days=1), end), unit=unit,
                               asset_type="truck",
                               kind="roadside" if roadside else "repair",
                               shop=shop.name, odometer=int(odo), severity=severity))
            continue

        # --- driver home time ----------------------------------------------
        if roll < breakdown_p + 0.085:
            for _ in range(rng.choice([2, 2, 3, 3, 4, 5])):
                if cursor > end:
                    break
                days[cursor] = DayState("Off", pos)
                cursor += timedelta(days=1)
            continue

        # --- a day sitting in the yard --------------------------------------
        if roll < breakdown_p + 0.085 + 0.075:
            pos = TOWNS[YARD]
            for _ in range(rng.choice([1, 1, 1, 2, 2, 3])):
                if cursor > end:
                    break
                days[cursor] = DayState("Yard", pos)
                cursor += timedelta(days=1)
            continue

        # --- otherwise: run a load -----------------------------------------
        if truck.dedicated_lane:
            o, d = F.DEDICATED_LANE_ROUTE
            target = TOWNS[d] if haversine_mi(pos, TOWNS[d]) > 60 else TOWNS[o]
        else:
            lane = rng.choice(F.LANES)
            target = TOWNS[rng.choice(lane)]
            if haversine_mi(pos, target) < 90:
                target = TOWNS[lane[1] if target == TOWNS[lane[0]] else lane[0]]

        gc = haversine_mi(pos, target)
        n_days = max(1, int(math.ceil(gc * ROAD_FACTOR / MILES_PER_DAY)))
        origin = pos
        for i in range(1, n_days + 1):
            if cursor > end:
                break
            leg = interpolate(origin, target, i / n_days)
            step = haversine_mi(pos, leg) * ROAD_FACTOR
            odo += step
            miles_since_pm += step
            days[cursor] = DayState("OTR", leg, miles=step)
            pos = leg
            cursor += timedelta(days=1)
        # Unloading / reloading day at the receiver.
        if cursor <= end and rng.random() < 0.55:
            days[cursor] = DayState("OTR", pos, dwell=True)
            cursor += timedelta(days=1)

    # --- minor drop-in service, proportional to miles run ---------------
    # Tyres, lamps, air leaks, DPF cleans, mudflaps, small electrical: work a
    # truck has done without ever going out of service for a day.  This is the
    # bulk of a real fleet's invoice volume and the reason invoice counts are
    # far higher than downtime events.
    rate_per_mile = 1.0 / rng.uniform(13_000, 19_000)
    for d, stt in sorted(days.items()):
        if stt.miles <= 0:
            continue
        if rng.random() < stt.miles * rate_per_mile * (1 + 0.06 * (2026 - truck.model_year)):
            shop = _pick_shop(stt.pos, rng, roadside=False)
            events.append(dict(date=d, unit=unit, asset_type="truck",
                               kind=rng.choices(["tires", "service", "service", "brakes"],
                                                weights=[0.22, 0.52, 0.16, 0.10], k=1)[0],
                               shop=shop.name, odometer=None, severity="minor"))

    # Carry the odometer back through the record for reporting.
    running = odo
    for d in sorted(days, reverse=True):
        days[d].odo = running          # type: ignore[attr-defined]
        running -= days[d].miles
    return days, events


# ---------------------------------------------------------------------------
# Trailer allocation
# ---------------------------------------------------------------------------
def _base_assignment(rng: random.Random) -> dict[str, str]:
    """Opening truck -> trailer pairing, respecting authority where possible."""
    needs = [F.truck_unit(t) for t in F.TRUCKS if not t.power_only]
    needs = list(dict.fromkeys(needs))
    pool = [t.unit for t in F.TRAILERS
            if t.unit not in F.DEDICATED_LANE_TRAILERS]
    rng.shuffle(pool)
    assign: dict[str, str] = {}
    for u in needs:
        truck = next(t for t in F.TRUCKS if F.truck_unit(t) == u)
        if truck.dedicated_lane:
            assign[u] = F.DEDICATED_LANE_TRAILERS[0]
            continue
        same = [p for p in pool
                if next(x for x in F.TRAILERS if x.unit == p).authority == truck.authority]
        pick = same[0] if same else (pool[0] if pool else None)
        if pick is None:
            continue
        pool.remove(pick)
        assign[u] = pick
    return assign


def simulate(seed: int = 20260419) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    rng = random.Random(seed)

    itineraries: dict[str, dict[date, DayState]] = {}
    all_events: list[dict] = []
    drivers: dict[str, list[tuple[date, date, str, str]]] = {}

    for truck in F.TRUCKS:
        days, evs = _truck_itinerary(truck, rng)
        unit = F.truck_unit(truck)
        itineraries.setdefault(unit, {}).update(days)
        all_events.extend(evs)
        drivers.setdefault(unit, []).append(
            (max(truck.hired, F.PERIOD_START),
             min(truck.released or F.PERIOD_END, F.PERIOD_END),
             truck.driver, truck.authority))

    # A tractor keeps one odometer across a driver change.  The itinerary for
    # each driver is generated independently, so the reading is re-derived
    # cumulatively per unit instead of per driver.
    for unit, days in itineraries.items():
        ordered = sorted(days)
        if not ordered:
            continue
        first = days[ordered[0]]
        running = getattr(first, "odo", 0.0) - first.miles
        for d in ordered:
            running += days[d].miles
            days[d].odo = running          # type: ignore[attr-defined]

    def driver_on(unit: str, d: date) -> tuple[str, str]:
        for s, e, name, auth in drivers[unit]:
            if s <= d <= e:
                return name, auth
        return drivers[unit][-1][2], drivers[unit][-1][3]

    # --- trailer state machine ---------------------------------------------
    attached = _base_assignment(rng)                     # truck -> trailer
    trailer_pos: dict[str, tuple[float, float]] = {
        t.unit: TOWNS[YARD] for t in F.TRAILERS}
    trailer_status: dict[str, str] = {t.unit: "Yard" for t in F.TRAILERS}
    ded_hooked = F.DEDICATED_LANE_TRAILERS[0]

    truck_rows, trailer_rows = [], []
    trailer_events: list[dict] = []
    trailer_miles = {t.unit: 0.0 for t in F.TRAILERS}

    for d in daterange(F.PERIOD_START, F.PERIOD_END):
        active = [F.truck_unit(t) for t in F.active_trucks(d)]
        active = list(dict.fromkeys(active))

        # Trailers held by trucks that are no longer on the roster go back.
        for u in list(attached):
            if u not in active:
                attached.pop(u, None)

        free = [t.unit for t in F.TRAILERS
                if t.unit not in attached.values()
                and t.unit not in F.DEDICATED_LANE_TRAILERS]

        for unit in active:
            truck = next(t for t in F.TRUCKS if F.truck_unit(t) == unit)
            st = itineraries[unit].get(d)
            if st is None:
                continue
            name, auth = driver_on(unit, d)

            # -- trailer events for this truck ------------------------------
            if truck.power_only:
                attached.pop(unit, None)
            elif truck.dedicated_lane:
                # Swap which of the two lane trailers is hooked at the turn.
                if st.status == "OTR" and haversine_mi(
                        st.pos, TOWNS[F.DEDICATED_LANE_DROP]) < 40 and rng.random() < 0.5:
                    ded_hooked = (F.DEDICATED_LANE_TRAILERS[1]
                                  if ded_hooked == F.DEDICATED_LANE_TRAILERS[0]
                                  else F.DEDICATED_LANE_TRAILERS[0])
                attached[unit] = ded_hooked
            else:
                if st.status == "Maintenance" and unit in attached and rng.random() < 0.6:
                    # Trailer is dropped rather than sitting in the shop.
                    dropped = attached.pop(unit)
                    trailer_status[dropped] = "Parked"
                    free.append(dropped)
                elif unit not in attached and st.status in ("Yard", "OTR") and free:
                    near = sorted(free, key=lambda t: haversine_mi(trailer_pos[t], st.pos))
                    if haversine_mi(trailer_pos[near[0]], st.pos) < 260 or rng.random() < 0.25:
                        attached[unit] = near[0]
                        free.remove(near[0])
                elif unit in attached and st.status == "Yard" and rng.random() < 0.018:
                    dropped = attached.pop(unit)        # planned trailer swap
                    trailer_status[dropped] = "Yard"
                    free.append(dropped)

            truck_rows.append(dict(
                date=d, truck_unit=unit, driver=name, authority=auth,
                status=st.status, lat=st.pos[0], lon=st.pos[1],
                odometer=int(getattr(st, "odo", 0)), miles=round(st.miles, 1),
                dwell=st.dwell, shop=st.shop.name if st.shop else None,
                trailer_unit=attached.get(unit),
            ))

        # -- trailer ground truth ------------------------------------------
        hooked = {v: k for k, v in attached.items()}
        for tr in F.TRAILERS:
            tu = tr.unit
            holder = hooked.get(tu)
            if holder:
                st = itineraries[holder].get(d)
                if st is not None:
                    prev = trailer_pos[tu]
                    trailer_pos[tu] = _jitter(st.pos, 1.4, rng)
                    trailer_miles[tu] += haversine_mi(prev, trailer_pos[tu])
                    if st.status == "Maintenance":
                        trailer_status[tu] = "Maintenance"
                    elif st.status in ("Off", "Yard"):
                        trailer_status[tu] = ("Yard" if haversine_mi(st.pos, TOWNS[YARD]) < 12
                                              else "Stationary")
                    else:
                        trailer_status[tu] = "OTR"
            else:
                if haversine_mi(trailer_pos[tu], TOWNS[YARD]) < 12:
                    trailer_status[tu] = "Yard"
                elif trailer_status[tu] not in ("Parked", "Maintenance"):
                    trailer_status[tu] = "Stationary"

            # Dedicated-lane trailer that is dropped rather than hooked.
            if tu in F.DEDICATED_LANE_TRAILERS and tu != ded_hooked:
                trailer_pos[tu] = TOWNS[F.DEDICATED_LANE_DROP]
                trailer_status[tu] = "Stationary"

            # Trailer maintenance: lights, doors, landing gear, tyres.
            if rng.random() < 0.0062 and trailer_status[tu] != "Maintenance":
                shop = _pick_shop(trailer_pos[tu], rng, roadside=False)
                trailer_events.append(dict(
                    date=d, unit=tu, asset_type="trailer",
                    kind=rng.choices(["repair", "tires", "pm_check", "structural"],
                                     weights=[0.46, 0.22, 0.18, 0.14], k=1)[0],
                    shop=shop.name, odometer=None,
                    severity=rng.choice(["minor", "minor", "mid"])))

            trailer_rows.append(dict(
                date=d, trailer_unit=tu, authority=tr.authority,
                status=trailer_status[tu], lat=trailer_pos[tu][0],
                lon=trailer_pos[tu][1], attached_truck=holder,
                tracker=tr.tracker,
            ))

    truck_truth = pd.DataFrame(truck_rows)
    trailer_truth = pd.DataFrame(trailer_rows)
    events = pd.DataFrame(all_events + trailer_events).sort_values("date")

    # Annual DOT inspections, spread across the year, one per asset.
    extra = []
    for t in sorted({F.truck_unit(x) for x in F.TRUCKS}):
        extra.append(dict(date=F.PERIOD_START + timedelta(days=rng.randrange(360)),
                          unit=t, asset_type="truck", kind="inspection",
                          shop=F.PRIMARY_SHOP if rng.random() < 0.72
                          else _pick_shop(TOWNS[YARD], rng, False).name,
                          odometer=None, severity="routine"))
    for t in F.TRAILERS:
        extra.append(dict(date=F.PERIOD_START + timedelta(days=rng.randrange(360)),
                          unit=t.unit, asset_type="trailer", kind="inspection",
                          shop=F.PRIMARY_SHOP if rng.random() < 0.78
                          else _pick_shop(TOWNS[YARD], rng, False).name,
                          odometer=None, severity="routine"))
    events = pd.concat([events, pd.DataFrame(extra)], ignore_index=True)
    events = events.sort_values(["date", "unit"]).reset_index(drop=True)
    return truck_truth, trailer_truth, events


if __name__ == "__main__":
    tt, tr, ev = simulate()
    print(tt.shape, tr.shape, ev.shape)
    print(tt.status.value_counts().to_dict())
    print(tr.status.value_counts().to_dict())
    print(ev.groupby(["asset_type", "kind"]).size().to_dict())
