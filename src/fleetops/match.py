"""
Truck-to-trailer matching: deciding which tractor is pulling which trailer.

The problem
-----------
Nothing in the source data says which trailer a tractor is pulling.  The
roster sheet claims to, but it is hand-maintained and weeks out of date, and
drivers swap trailers without telling anyone.  The two systems that do report
reliably -- the ELD on the tractor and the tracker on the trailer -- report
only *position*, and they are separate systems that never reference each other.

So the pairing has to be inferred: on any given day, a tractor and the trailer
behind it are in the same place, and nothing else in the fleet is.

The approach
------------
1. Build a cost matrix of great-circle distances between every running tractor
   and every trailer whose position can be trusted.
2. Solve it as a global assignment problem (Hungarian / Jonker-Volgenant via
   `scipy.optimize.linear_sum_assignment`) rather than greedily taking each
   trailer's nearest tractor.  Greedy matching fails exactly where it matters:
   when two tractors are at the same freight hub, a greedy pass can take one
   tractor's trailer and leave the other stranded, while the global solution
   keeps total distance minimal and gets both right.
3. Break ties in favour of continuity, then the roster.  Position alone cannot
   separate six trailers parked in the same yard behind four tractors parked in
   the same yard: every distance there is near zero, so distance decides
   nothing.  What does decide it is that a trailer hooked yesterday is still
   hooked today unless the geography says otherwise.  Yesterday's pairing gets
   the larger credit, the roster a smaller one; neither can rescue a pairing
   the geography rules out, because infeasible pairs are pinned above any
   credit.
4. Where there is no usable position at all -- a dead tracker, a frozen
   reading, a trailer missing from the export -- resolve what is left by
   elimination, in order of how strong the evidence is: the pairing held
   yesterday, then the roster, then, if exactly one trailer and one tractor
   remain unaccounted for, the only pairing possible.  A trailer whose tracker
   died does not stop existing, and the tractor it is behind is usually the
   one tractor left with nothing.
5. Score each pairing on *margin*, not on distance.  A trailer half a mile
   from a tractor sounds certain until you notice five other trailers parked
   the same half mile away: the number that matters is how much better the
   winning candidate is than the runner-up.  Where that margin is thin and
   nothing else supports the pairing, the engine says so rather than
   presenting a coin-flip as a fact -- which is what turns into "ask driver X
   which trailer he has" in the daily report.

Everything the engine could not decide confidently comes out in `flags`, which
is what the daily report turns into "ask driver X about trailer Y".
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment

from . import fleet as F
from .gazetteer import EARTH_RADIUS_MI

# --- tuning constants, all in statute miles -------------------------------
MAX_PAIR_MI = 75.0        # beyond this, a tractor and trailer are not together
CONFIRM_MI = 40.0         # beyond this, a human confirms before it is reported
HIGH_CONF_MI = 5.0        # inside this, the pairing is unambiguous
MED_CONF_MI = 25.0
AMBIGUITY_MI = 8.0        # a winning margin thinner than this is not decisive
ROSTER_TIE_BREAK_MI = 3.0      # credit for a pairing the roster sheet backs
CONTINUITY_TIE_BREAK_MI = 9.0  # credit for keeping yesterday's pairing
INFEASIBLE = 10_000.0

# A tractor is offered a trailer whatever its duty status: a driver at home for
# the weekend still has his trailer behind him, and a tractor in a shop may or
# may not -- which is what the distance test is for.
MATCHABLE_STATUSES = {"OTR", "Yard", "Off", "Maintenance"}

# Power-only detection: a tractor that almost never has a trailer parked on top
# of it is running without one.
POWER_ONLY_MAX_SHARE = 0.25
POWER_ONLY_MIN_DAYS = 60


def pairwise_miles(a_lat, a_lon, b_lat, b_lon) -> np.ndarray:
    """
    Vectorised haversine: every point in A against every point in B.

    Returns an (len(A), len(B)) matrix of miles.  NaN coordinates come back as
    inf so they can never win an assignment.
    """
    a_lat = np.radians(np.asarray(a_lat, dtype=float))[:, None]
    a_lon = np.radians(np.asarray(a_lon, dtype=float))[:, None]
    b_lat = np.radians(np.asarray(b_lat, dtype=float))[None, :]
    b_lon = np.radians(np.asarray(b_lon, dtype=float))[None, :]

    dlat, dlon = b_lat - a_lat, b_lon - a_lon
    h = (np.sin(dlat / 2) ** 2
         + np.cos(a_lat) * np.cos(b_lat) * np.sin(dlon / 2) ** 2)
    d = 2 * EARTH_RADIUS_MI * np.arcsin(np.sqrt(np.clip(h, 0, 1)))
    return np.where(np.isnan(d), np.inf, d)


def _confidence(distance: float | None, margin: float | None,
                roster_agrees: bool, held_yesterday: bool, source: str) -> str:
    """
    Grade a pairing on the evidence behind it.

    `margin` is how much closer the winning trailer is than the next-best
    candidate -- the quantity that decides whether a short distance means
    anything.  Continuity counts as independent evidence: a trailer that was
    behind this tractor yesterday and is beside it today is a strong pairing
    even in a crowded yard.
    """
    if source == "continuity_fallback":
        return "medium"
    if source in ("roster_fallback", "elimination"):
        return "medium" if held_yesterday else "low"
    if distance is None:
        return "low"
    if distance > CONFIRM_MI:
        return "low"

    decisive = margin is not None and margin >= AMBIGUITY_MI
    if decisive and distance <= MED_CONF_MI:
        return "high"
    if held_yesterday and distance <= MED_CONF_MI:
        return "high" if (margin is None or margin >= 2.0) else "medium"
    if decisive or roster_agrees:
        return "medium"
    return "low"


def match_day(trucks: pd.DataFrame, trailers: pd.DataFrame,
              roster: dict[str, str], power_only: set[str],
              previous: dict[str, str] | None = None) -> pd.DataFrame:
    """
    Resolve one day's pairings.

    `trucks` and `trailers` are that day's cleaned records, `roster` the
    advisory truck -> trailer map, `power_only` the tractors that run without a
    company trailer, and `previous` yesterday's resolved pairings.
    """
    rows: list[dict] = []
    previous = previous or {}

    eligible = trucks[trucks["status"].isin(MATCHABLE_STATUSES)
                      & ~trucks["truck_unit"].isin(power_only)].copy()

    # Trailers already in a shop are not behind anyone.
    avail = trailers[trailers["status"] != "Maintenance"].copy()
    usable = avail[avail["position_trusted"].astype(bool)
                   & avail["lat"].notna()].reset_index(drop=True)
    unusable = avail[~avail.index.isin(
        avail.index[avail["position_trusted"].astype(bool)
                    & avail["lat"].notna()])].reset_index(drop=True)

    tk = eligible.reset_index(drop=True)
    assigned_trailer: dict[str, dict] = {}

    if len(tk) and len(usable):
        dist = pairwise_miles(tk["lat"], tk["lon"], usable["lat"], usable["lon"])

        # Cost = distance, with a credit where the roster already agrees. The
        # credit only decides ties; it cannot rescue a pairing the geography
        # rules out, because infeasible pairs are pinned above any credit.
        cost = dist.copy()
        for i, tu in enumerate(tk["truck_unit"]):
            for want, credit in ((previous.get(tu), CONTINUITY_TIE_BREAK_MI),
                                 (roster.get(tu), ROSTER_TIE_BREAK_MI)):
                if want is None:
                    continue
                j = usable.index[usable["trailer_unit"] == want]
                if len(j):
                    cost[i, j[0]] -= credit
        cost = np.where(dist > MAX_PAIR_MI, INFEASIBLE, cost)

        rows_i, cols_j = linear_sum_assignment(cost)
        for i, j in zip(rows_i, cols_j):
            if cost[i, j] >= INFEASIBLE:
                continue            # solver had to fill the matrix; not a pairing
            tu = tk.at[i, "truck_unit"]
            trl = usable.at[j, "trailer_unit"]
            d = float(dist[i, j])

            # How much better is this pairing than the runner-up, on either
            # side?  The thinner of the two margins is what decides whether the
            # match is actually determined by geography.
            other_trailers = np.delete(dist[i, :], j)
            other_trucks = np.delete(dist[:, j], i)
            m_trailer = (float(other_trailers.min()) - d
                         if len(other_trailers) else np.inf)
            m_truck = (float(other_trucks.min()) - d
                       if len(other_trucks) else np.inf)
            margin = float(min(m_trailer, m_truck))
            nearer = bool(len(other_trucks) and other_trucks.min() < d - 1.0)

            assigned_trailer[tu] = dict(
                trailer_unit=trl, distance_mi=round(d, 1),
                margin_mi=(None if not np.isfinite(margin) else round(margin, 1)),
                source="location", roster_agrees=(roster.get(tu) == trl),
                held_yesterday=(previous.get(tu) == trl), contested=nearer)

    # ------------------------------------------------------------------
    # Residual stage: resolve the trailers geography could not place.
    #
    # Worked in order of evidence strength, strongest first, so that a weaker
    # signal never takes a trailer a stronger one can account for.
    # ------------------------------------------------------------------
    # A trailer whose position IS known and which geography did not pair is
    # genuinely unassigned -- parked at a shipper, dropped in a yard -- and must
    # not be handed to a tractor on weaker evidence.  Only trailers with no
    # usable position are open to inference.
    claimed = {v["trailer_unit"] for v in assigned_trailer.values()}
    all_avail = set(avail["trailer_unit"])
    invisible = set(unusable["trailer_unit"]) if len(unusable) else set()
    trusted_by_unit = dict(zip(avail["trailer_unit"],
                               avail["position_trusted"].astype(bool)))
    # A tractor with no usable position of its own could not be matched by
    # geography either, so for those any unclaimed trailer is still open.
    blind_trucks = set(tk.loc[tk["lat"].isna(), "truck_unit"]) if len(tk) else set()

    def _open_to(tu: str) -> set[str]:
        return (all_avail if tu in blind_trucks else invisible) - claimed

    def _take(tu: str, want: str, source: str) -> None:
        assigned_trailer[tu] = dict(
            trailer_unit=want, distance_mi=None, margin_mi=None,
            source=source, roster_agrees=(roster.get(tu) == want),
            held_yesterday=(previous.get(tu) == want),
            contested=False, untracked=not trusted_by_unit.get(want, False))
        claimed.add(want)

    pending = [tu for tu in tk["truck_unit"] if tu not in assigned_trailer]

    # 1. the pairing that held yesterday
    for tu in list(pending):
        want = previous.get(tu)
        if want and want in _open_to(tu):
            _take(tu, want, "continuity_fallback")
            pending.remove(tu)

    # 2. what the roster sheet claims
    for tu in list(pending):
        want = roster.get(tu)
        if want and want in _open_to(tu):
            _take(tu, want, "roster_fallback")
            pending.remove(tu)

    # 3. elimination: one invisible trailer, one tractor with nothing
    leftover = [u for u in sorted(invisible) if u not in claimed]
    if len(leftover) == 1 and len(pending) == 1:
        _take(pending[0], leftover[0], "elimination")

    # --- emit one row per tractor -----------------------------------------
    for r in trucks.to_dict("records"):
        tu = r["truck_unit"]
        a = assigned_trailer.get(tu)
        flags: list[str] = []
        if tu in power_only:
            flags.append("power_only")
        if a is None:
            if tu not in power_only and r["status"] in MATCHABLE_STATUSES:
                flags.append("no_trailer")
            rows.append(dict(date=r["date"], truck_unit=tu, driver=r.get("driver"),
                             truck_status=r["status"], trailer_unit=None,
                             distance_mi=None, margin_mi=None, match_source="none",
                             roster_agrees=False, confidence="n/a",
                             needs_confirmation=False, flags=";".join(flags)))
            continue

        d, margin = a["distance_mi"], a.get("margin_mi")
        held = bool(a.get("held_yesterday"))
        conf = _confidence(d, margin, a["roster_agrees"], held, a["source"])
        ambiguous = (margin is not None and margin < AMBIGUITY_MI and not held)
        needs = bool((d is not None and d > CONFIRM_MI) or ambiguous
                     or a["source"] in ("roster_fallback", "elimination"))
        if ambiguous:
            flags.append("ambiguous_cluster")
        if a["source"] != "location":
            flags.append(a["source"])
            if a.get("untracked"):
                flags.append("untracked_trailer")
        if a.get("contested") and not held:
            flags.append("nearer_tractor_exists")
        if d is not None and d > CONFIRM_MI:
            flags.append("far_pairing")
        if not a["roster_agrees"] and a["source"] == "location":
            flags.append("roster_disagrees")

        rows.append(dict(date=r["date"], truck_unit=tu, driver=r.get("driver"),
                         truck_status=r["status"], trailer_unit=a["trailer_unit"],
                         distance_mi=d, margin_mi=margin, match_source=a["source"],
                         roster_agrees=a["roster_agrees"], confidence=conf,
                         needs_confirmation=needs, flags=";".join(flags)))

    return pd.DataFrame(rows)


def derive_power_only(trucks: pd.DataFrame, trailers: pd.DataFrame) -> set[str]:
    """
    Work out which tractors run without a company trailer -- from the data,
    not from the roster.

    The roster is the stated source and it is wrong: it leaves a trailer blank
    for some tractors that have one and lists one for tractors that do not.
    What is not wrong is the geometry.  A tractor pulling a company trailer has
    one sitting within a few miles of it on nearly every running day; a
    power-only tractor pulling broker trailers almost never does.

    So for each tractor the share of its running days with *any* trusted
    trailer inside `HIGH_CONF_MI` is measured, and anything below
    `POWER_ONLY_MAX_SHARE` is treated as power-only.
    """
    tr = trailers[trailers["position_trusted"].astype(bool)
                  & trailers["lat"].notna()]
    tr_by_day = {d: g for d, g in tr.groupby("date")}

    close_days: dict[str, int] = {}
    run_days: dict[str, int] = {}
    for d, tk in trucks[trucks["status"] == "OTR"].groupby("date"):
        g = tr_by_day.get(d)
        if g is None or not len(g):
            continue
        tk = tk.dropna(subset=["lat", "lon"])
        if not len(tk):
            continue
        dist = pairwise_miles(tk["lat"], tk["lon"], g["lat"], g["lon"])
        nearest = dist.min(axis=1)
        for u, nd in zip(tk["truck_unit"], nearest):
            run_days[u] = run_days.get(u, 0) + 1
            if nd <= HIGH_CONF_MI:
                close_days[u] = close_days.get(u, 0) + 1

    out = set()
    for u, n in run_days.items():
        if n < POWER_ONLY_MIN_DAYS:
            continue
        if close_days.get(u, 0) / n < POWER_ONLY_MAX_SHARE:
            out.add(u)
    return out


def match_all(trucks: pd.DataFrame, trailers: pd.DataFrame,
              roster: pd.DataFrame) -> pd.DataFrame:
    """Run the matcher across the whole period."""
    roster_map = (roster.dropna(subset=["truck_unit", "trailer_unit"])
                        .drop_duplicates(subset=["truck_unit"])
                        .set_index("truck_unit")["trailer_unit"].to_dict())
    power_only = derive_power_only(trucks, trailers)

    out = []
    previous: dict[str, str] = {}
    tr_by_day = dict(tuple(trailers.groupby("date")))
    for d, tk in trucks.groupby("date"):          # groupby sorts by date
        day = match_day(tk, tr_by_day.get(d, trailers.iloc[0:0]),
                        roster_map, power_only, previous)
        out.append(day)
        got = day.dropna(subset=["trailer_unit"])
        previous = dict(zip(got["truck_unit"], got["trailer_unit"]))
    res = pd.concat(out, ignore_index=True)
    return res.sort_values(["date", "truck_unit"]).reset_index(drop=True)


# ---------------------------------------------------------------------------
# Scoring against held-back ground truth
# ---------------------------------------------------------------------------
def score(assignments: pd.DataFrame, truth: pd.DataFrame,
          roster: pd.DataFrame) -> pd.DataFrame:
    """
    Compare the engine against the simulated truth, and against the roster
    sheet as a baseline.

    This is the project's one non-circular accuracy figure: the truth was
    generated before the feeds were degraded and is never read by the
    pipeline.
    """
    # Unit numbers only look numeric.  Read from CSV a column holding nulls
    # becomes float, so "533496" turns into "533496.0" and every comparison
    # silently fails.  Both sides go through the same canonicaliser.
    from .ingest import unit_str

    t = truth[["date", "truck_unit", "trailer_unit"]].copy()
    t["date"] = pd.to_datetime(t["date"])
    t["truck_unit"] = t["truck_unit"].map(unit_str)
    t["trailer_unit"] = t["trailer_unit"].map(unit_str)

    a = assignments[["date", "truck_unit", "trailer_unit", "confidence",
                     "match_source", "needs_confirmation"]].copy()
    a["truck_unit"] = a["truck_unit"].map(unit_str)
    a["trailer_unit"] = a["trailer_unit"].map(unit_str)

    j = t.merge(a, on=["date", "truck_unit"], how="inner",
                suffixes=("_true", "_pred"))

    roster_map = (roster.dropna(subset=["truck_unit", "trailer_unit"])
                        .drop_duplicates(subset=["truck_unit"])
                        .set_index("truck_unit")["trailer_unit"].to_dict())
    j["trailer_roster"] = j["truck_unit"].map(roster_map).map(unit_str)

    def _eq(x, y):
        both_null = x.isna() & y.isna()
        return both_null | (x.notna() & y.notna() & (x == y))

    j["engine_correct"] = _eq(j["trailer_unit_true"], j["trailer_unit_pred"])
    j["roster_correct"] = _eq(j["trailer_unit_true"], j["trailer_roster"])

    rows = [dict(method="Roster sheet only",
                 scope="all tractor-days", n=len(j),
                 correct=int(j["roster_correct"].sum()),
                 accuracy=j["roster_correct"].mean()),
            dict(method="Location-based matcher",
                 scope="all tractor-days", n=len(j),
                 correct=int(j["engine_correct"].sum()),
                 accuracy=j["engine_correct"].mean())]

    auto = j[~j["needs_confirmation"]]
    rows.append(dict(method="Location-based matcher",
                     scope="auto-accepted only (no human review)",
                     n=len(auto), correct=int(auto["engine_correct"].sum()),
                     accuracy=auto["engine_correct"].mean()))
    for c in ["high", "medium", "low"]:
        sub = j[j["confidence"] == c]
        if len(sub):
            rows.append(dict(method=f"  confidence = {c}", scope="breakdown",
                             n=len(sub), correct=int(sub["engine_correct"].sum()),
                             accuracy=sub["engine_correct"].mean()))
    return pd.DataFrame(rows)


if __name__ == "__main__":
    from pathlib import Path

    from .clean import clean_all
    from .ingest import load_all

    raw = load_all()
    cleaned = clean_all(raw)
    asg = match_all(cleaned["trucks"], cleaned["trailers"], raw["roster"])

    print(f"assignments: {len(asg):,} tractor-days")
    print("match source:", asg["match_source"].value_counts().to_dict())
    print("confidence  :", asg["confidence"].value_counts().to_dict())
    print(f"needing human confirmation: {int(asg['needs_confirmation'].sum()):,} "
          f"({asg['needs_confirmation'].mean():.1%})")
    print()
    truth = pd.read_csv(Path(__file__).resolve().parents[2]
                        / "data/_ground_truth/truck_truth.csv.gz")
    s = score(asg, truth, raw["roster"])
    s["accuracy"] = (s["accuracy"] * 100).round(2).astype(str) + "%"
    print(s.to_string(index=False))
