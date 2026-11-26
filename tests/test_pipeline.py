"""
Tests for the pieces that would fail silently.

The priority here is not coverage for its own sake: it is the handful of
places where a bug produces a plausible-looking wrong number instead of an
error.  Unit-number coercion, the distance maths, the yard rule and the
matcher's behaviour in an ambiguous cluster are all in that category.

Run with:  python -m pytest tests -q      (or: python -m unittest discover tests)
"""

from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.fleetops import fleet as F
from src.fleetops.clean import CleanReport, clean_trucks
from src.fleetops.gazetteer import (TOWNS, format_position, haversine_mi,
                                    offset_point, parse_position)
from src.fleetops.ingest import canonical_driver, unit_str
from src.fleetops.match import AMBIGUITY_MI, match_day, pairwise_miles
from src.fleetops.validate import run_checks


class TestGazetteer(unittest.TestCase):
    def test_haversine_known_distance(self):
        # Chicago -> Dallas is about 800 statute miles great-circle.
        d = haversine_mi(TOWNS[("Chicago", "IL")], TOWNS[("Dallas", "TX")])
        self.assertAlmostEqual(d, 805, delta=15)

    def test_position_round_trip(self):
        """A rendered position must parse back to the same point."""
        for town in [("Utica", "MI"), ("Laredo", "TX"), ("Buffalo", "NY")]:
            for dist, brg in [(3, 315), (41, 90), (7.5, 200)]:
                p = offset_point(TOWNS[town], dist, brg)
                back = parse_position(format_position(p))
                self.assertIsNotNone(back)
                self.assertLess(haversine_mi(p, back), 1.0)

    def test_position_at_town_centre_has_no_offset(self):
        self.assertEqual(format_position(TOWNS[("Romeoville", "IL")]),
                         "Romeoville, IL")

    def test_unparseable_positions_return_none(self):
        """An unresolvable position must not silently become (0, 0)."""
        for bad in ["", None, "garbage", "Nowhere, ZZ", "12mi NW of Atlantis, XX"]:
            self.assertIsNone(parse_position(bad))


class TestNormalisation(unittest.TestCase):
    def test_unit_numbers_that_only_look_numeric(self):
        for raw, want in [("533496.0", "533496"), (533496.0, "533496"),
                          ("TRL-531053", "531053"), ("  4015 ", "4015"),
                          ("trl_530084", "530084")]:
            self.assertEqual(unit_str(raw), want)

    def test_blank_units_become_none(self):
        for raw in [None, "", "  ", "nan", float("nan"), "-"]:
            self.assertIsNone(unit_str(raw))

    def test_driver_name_variants_collapse_to_one(self):
        variants = ["Bahaa Zain", "  BAHAA ZAIN ", "Bahaa  Zain"]
        self.assertEqual(len({canonical_driver(v) for v in variants}), 1)

    def test_known_alias_maps_to_canonical_name(self):
        alias = next(t for t in F.TRUCKS if t.alt_driver_name)
        self.assertEqual(canonical_driver(alias.alt_driver_name), alias.driver)


class TestDistanceMatrix(unittest.TestCase):
    def test_matches_scalar_haversine(self):
        a = [TOWNS[("Chicago", "IL")], TOWNS[("Dallas", "TX")]]
        b = [TOWNS[("Toledo", "OH")], TOWNS[("Houston", "TX")],
             TOWNS[("Denver", "CO")]]
        m = pairwise_miles([p[0] for p in a], [p[1] for p in a],
                           [p[0] for p in b], [p[1] for p in b])
        for i, pa in enumerate(a):
            for j, pb in enumerate(b):
                self.assertAlmostEqual(m[i, j], haversine_mi(pa, pb), delta=0.5)

    def test_missing_coordinates_are_infinite_not_zero(self):
        """A null position must never look like a perfect match."""
        m = pairwise_miles([41.0], [-88.0], [np.nan], [np.nan])
        self.assertTrue(np.isinf(m[0, 0]))


def _truck_row(unit, lat, lon, status="OTR", driver="Test Driver"):
    return dict(date=pd.Timestamp("2026-06-01"), truck_unit=unit, driver=driver,
                authority="AMG", status=status, lat=lat, lon=lon,
                odometer=100_000, position_trusted=True, flags="")


def _trailer_row(unit, lat, lon, status="OTR", trusted=True):
    return dict(date=pd.Timestamp("2026-06-01"), trailer_unit=unit, status=status,
                lat=lat, lon=lon, position_trusted=trusted, tracker="ORB",
                authority="AMG", gps_age_days=0, flags="")


class TestMatcher(unittest.TestCase):
    def test_unambiguous_pair_is_high_confidence(self):
        far = offset_point(TOWNS[("Dallas", "TX")], 1.0, 90)
        trucks = pd.DataFrame([_truck_row("4001", *TOWNS[("Chicago", "IL")]),
                               _truck_row("4002", *TOWNS[("Dallas", "TX")])])
        trailers = pd.DataFrame([
            _trailer_row("530001", *offset_point(TOWNS[("Chicago", "IL")], 0.5, 10)),
            _trailer_row("530002", *far)])
        out = match_day(trucks, trailers, roster={}, power_only=set())
        got = dict(zip(out["truck_unit"], out["trailer_unit"]))
        self.assertEqual(got["4001"], "530001")
        self.assertEqual(got["4002"], "530002")
        self.assertTrue((out["confidence"] == "high").all())
        self.assertFalse(out["needs_confirmation"].any())

    def test_global_solution_beats_greedy(self):
        """
        Two tractors at one hub. The trailer nearest tractor A is actually
        B's, and taking it greedily would strand A with nothing. The global
        assignment has to keep total distance minimal and pair both.
        """
        base = TOWNS[("Memphis", "TN")]
        a_pos = offset_point(base, 0.0, 0)
        b_pos = offset_point(base, 30.0, 90)
        trucks = pd.DataFrame([_truck_row("A", *a_pos), _truck_row("B", *b_pos)])
        trailers = pd.DataFrame([
            _trailer_row("T_FAR", *offset_point(base, 28.0, 90)),
            _trailer_row("T_NEAR", *offset_point(base, 1.0, 0))])
        out = match_day(trucks, trailers, roster={}, power_only=set())
        got = dict(zip(out["truck_unit"], out["trailer_unit"]))
        self.assertEqual(got["A"], "T_NEAR")
        self.assertEqual(got["B"], "T_FAR")

    def test_crowded_yard_is_flagged_not_guessed(self):
        """
        Four trailers parked within a mile of two tractors. Distance cannot
        decide this, so the engine must flag it rather than pick one and call
        it certain.
        """
        yard = TOWNS[("Romeoville", "IL")]
        trucks = pd.DataFrame([
            _truck_row("1101", *offset_point(yard, 0.2, 0), status="Yard"),
            _truck_row("1102", *offset_point(yard, 0.3, 180), status="Yard")])
        trailers = pd.DataFrame([
            _trailer_row(f"53000{i}", *offset_point(yard, 0.1 * i, 45 * i),
                         status="Yard") for i in range(1, 5)])
        out = match_day(trucks, trailers, roster={}, power_only=set())
        matched = out.dropna(subset=["trailer_unit"])
        self.assertEqual(len(matched), 2)
        self.assertTrue(matched["needs_confirmation"].all())
        self.assertTrue(matched["flags"].str.contains("ambiguous_cluster").all())
        self.assertTrue((matched["margin_mi"] < AMBIGUITY_MI).all())

    def test_continuity_survives_a_crowded_yard(self):
        """Yesterday's pairing is evidence: it should hold where distance ties."""
        yard = TOWNS[("Romeoville", "IL")]
        trucks = pd.DataFrame([_truck_row("1101", *offset_point(yard, 0.2, 0),
                                          status="Yard")])
        trailers = pd.DataFrame([
            _trailer_row("530001", *offset_point(yard, 0.6, 30), status="Yard"),
            _trailer_row("530002", *offset_point(yard, 0.1, 30), status="Yard")])
        out = match_day(trucks, trailers, roster={},
                        power_only=set(), previous={"1101": "530001"})
        self.assertEqual(out.iloc[0]["trailer_unit"], "530001")
        self.assertFalse(bool(out.iloc[0]["needs_confirmation"]))

    def test_trailer_beyond_range_is_not_paired(self):
        trucks = pd.DataFrame([_truck_row("4001", *TOWNS[("Chicago", "IL")])])
        trailers = pd.DataFrame([_trailer_row("530001", *TOWNS[("Phoenix", "AZ")])])
        out = match_day(trucks, trailers, roster={}, power_only=set())
        self.assertIsNone(out.iloc[0]["trailer_unit"])
        self.assertIn("no_trailer", out.iloc[0]["flags"])

    def test_untrusted_position_falls_back_to_roster_and_says_so(self):
        trucks = pd.DataFrame([_truck_row("4001", *TOWNS[("Chicago", "IL")])])
        trailers = pd.DataFrame([_trailer_row("530084", None, None, trusted=False)])
        out = match_day(trucks, trailers, roster={"4001": "530084"},
                        power_only=set())
        row = out.iloc[0]
        self.assertEqual(row["trailer_unit"], "530084")
        self.assertEqual(row["match_source"], "roster_fallback")
        self.assertTrue(bool(row["needs_confirmation"]))

    def test_power_only_tractor_is_never_given_a_trailer(self):
        trucks = pd.DataFrame([_truck_row("4001", *TOWNS[("Chicago", "IL")])])
        trailers = pd.DataFrame([
            _trailer_row("530001", *offset_point(TOWNS[("Chicago", "IL")], 0.1, 0))])
        out = match_day(trucks, trailers, roster={}, power_only={"4001"})
        self.assertIsNone(out.iloc[0]["trailer_unit"])
        self.assertIn("power_only", out.iloc[0]["flags"])

    def test_one_trailer_is_never_behind_two_tractors(self):
        pos = TOWNS[("Nashville", "TN")]
        trucks = pd.DataFrame([_truck_row("A", *offset_point(pos, 0.1, 0)),
                               _truck_row("B", *offset_point(pos, 0.2, 90))])
        trailers = pd.DataFrame([_trailer_row("530001", *pos)])
        out = match_day(trucks, trailers, roster={}, power_only=set())
        self.assertEqual(out["trailer_unit"].notna().sum(), 1)


class TestCleaningRules(unittest.TestCase):
    def test_yard_claimed_from_far_away_is_rejected(self):
        eld = pd.DataFrame([
            dict(date=pd.Timestamp("2026-06-01"), reported_at=pd.Timestamp("2026-06-01 08:00"),
                 truck_unit="4001", authority="AMG", driver="A B", status_raw="At Yard",
                 status="Yard", position_text="Dallas, TX", odometer=1,
                 source_file="x", lat=TOWNS[("Dallas", "TX")][0],
                 lon=TOWNS[("Dallas", "TX")][1]),
            dict(date=pd.Timestamp("2026-06-01"), reported_at=pd.Timestamp("2026-06-01 08:00"),
                 truck_unit="4002", authority="AMG", driver="C D", status_raw="At Yard",
                 status="Yard", position_text="Romeoville, IL", odometer=1,
                 source_file="x", lat=TOWNS[("Romeoville", "IL")][0],
                 lon=TOWNS[("Romeoville", "IL")][1])])
        out = clean_trucks(eld, CleanReport())
        by_unit = dict(zip(out["truck_unit"], out["status"]))
        self.assertEqual(by_unit["4001"], "OTR")      # reclassified
        self.assertEqual(by_unit["4002"], "Yard")     # genuinely at the yard
        self.assertIn("yard_claim_rejected",
                      out.loc[out["truck_unit"] == "4001", "flags"].iloc[0])

    def test_off_roster_tractors_are_removed(self):
        ghost = F.EXCLUDED_TRUCKS[0]
        eld = pd.DataFrame([
            dict(date=pd.Timestamp("2026-06-01"), reported_at=pd.Timestamp("2026-06-01 08:00"),
                 truck_unit=ghost, authority="AMG", driver=None, status_raw="Off Duty",
                 status="Off", position_text="Romeoville, IL", odometer=None,
                 source_file="x", lat=41.6, lon=-88.0)])
        self.assertEqual(len(clean_trucks(eld, CleanReport())), 0)


class TestValidationCatchesBadData(unittest.TestCase):
    """The validation suite is only worth anything if it can actually fail."""

    def _frames(self):
        trucks = pd.DataFrame([_truck_row("4001", 41.6, -88.0)])
        trailers = pd.DataFrame([_trailer_row("530001", 41.6, -88.0)])
        inv = pd.DataFrame([dict(invoice_no="X-1", invoice_date=pd.Timestamp("2026-06-01"),
                                 unit_no="4001", total_amount=100.0)])
        lines = pd.DataFrame([dict(invoice_no="X-1", amount=100.0)])
        return trucks, trailers, inv, lines

    def test_duplicate_asset_day_is_caught(self):
        trucks, trailers, inv, lines = self._frames()
        trucks = pd.concat([trucks, trucks], ignore_index=True)
        checks = {c.id: c for c in run_checks(trucks, trailers, inv, lines)}
        self.assertGreater(checks["C03"].failed, 0)

    def test_invoice_not_summing_to_its_lines_is_caught(self):
        trucks, trailers, inv, lines = self._frames()
        lines.loc[0, "amount"] = 7.0
        checks = {c.id: c for c in run_checks(trucks, trailers, inv, lines)}
        self.assertGreater(checks["C12"].failed, 0)

    def test_coordinates_outside_the_us_are_caught(self):
        trucks, trailers, inv, lines = self._frames()
        trucks.loc[0, "lat"], trucks.loc[0, "lon"] = 0.0, 0.0
        checks = {c.id: c for c in run_checks(trucks, trailers, inv, lines)}
        self.assertGreater(checks["C08"].failed, 0)

    def test_invoice_for_an_unknown_unit_is_caught(self):
        trucks, trailers, inv, lines = self._frames()
        inv.loc[0, "unit_no"] = "999999"
        checks = {c.id: c for c in run_checks(trucks, trailers, inv, lines)}
        self.assertGreater(checks["C13"].failed, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
