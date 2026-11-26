"""
Gazetteer of US freight-network towns used by the fleet.

The raw ELD / ORB tracker exports report position as free text in the form
``"3mi NW of Utica, MI"``.  There is no latitude/longitude anywhere in those
feeds, so every geographic calculation in this project depends on resolving
that string back to coordinates.  This module is that resolver.

Coordinates are town centroids (decimal degrees, WGS84).
"""

from __future__ import annotations

import math
import re
from typing import Optional, Tuple

EARTH_RADIUS_MI = 3958.7613

# ---------------------------------------------------------------------------
# Town centroids.  Keyed by ("Town", "ST") -> (lat, lon)
# ---------------------------------------------------------------------------
TOWNS: dict[tuple[str, str], tuple[float, float]] = {
    # --- Illinois (home base) ---
    ("Romeoville", "IL"): (41.6475, -88.0895),
    ("Joliet", "IL"): (41.5250, -88.0817),
    ("Lyons", "IL"): (41.8136, -87.8186),
    ("Chicago", "IL"): (41.8781, -87.6298),
    ("Rockford", "IL"): (42.2711, -89.0940),
    ("Bloomington", "IL"): (40.4842, -88.9937),
    ("Effingham", "IL"): (39.1200, -88.5434),
    ("Mount Vernon", "IL"): (38.3173, -88.9031),
    # --- Indiana ---
    ("Gary", "IN"): (41.5934, -87.3464),
    ("Fort Wayne", "IN"): (41.0793, -85.1394),
    ("Indianapolis", "IN"): (39.7684, -86.1581),
    ("Terre Haute", "IN"): (39.4667, -87.4139),
    # --- Ohio ---
    ("Toledo", "OH"): (41.6528, -83.5379),
    ("Cleveland", "OH"): (41.4993, -81.6944),
    ("Avon Lake", "OH"): (41.5053, -82.0282),
    ("Columbus", "OH"): (39.9612, -82.9988),
    ("Hilliard", "OH"): (40.0334, -83.1582),
    ("Dayton", "OH"): (39.7589, -84.1916),
    ("Cincinnati", "OH"): (39.1031, -84.5120),
    # --- Michigan ---
    ("Detroit", "MI"): (42.3314, -83.0458),
    ("Utica", "MI"): (42.6261, -83.0330),
    ("Grand Rapids", "MI"): (42.9634, -85.6681),
    ("Holland", "MI"): (42.7875, -86.1089),
    # --- Wisconsin / Minnesota ---
    ("Milwaukee", "WI"): (43.0389, -87.9065),
    ("Madison", "WI"): (43.0731, -89.4012),
    ("Eau Claire", "WI"): (44.8113, -91.4985),
    ("Minneapolis", "MN"): (44.9778, -93.2650),
    ("Cold Spring", "MN"): (45.4558, -94.4291),
    # --- Plains ---
    ("Des Moines", "IA"): (41.5868, -93.6250),
    ("Davenport", "IA"): (41.5236, -90.5776),
    ("Omaha", "NE"): (41.2565, -95.9345),
    ("Sioux Falls", "SD"): (43.5460, -96.7313),
    ("Fargo", "ND"): (46.8772, -96.7898),
    ("Kansas City", "MO"): (39.0997, -94.5786),
    ("St. Louis", "MO"): (38.6270, -90.1994),
    ("Springfield", "MO"): (37.2090, -93.2923),
    ("Wichita", "KS"): (37.6872, -97.3301),
    ("Tulsa", "OK"): (36.1540, -95.9928),
    ("Oklahoma City", "OK"): (35.4676, -97.5164),
    # --- South ---
    ("Memphis", "TN"): (35.1495, -90.0490),
    ("Nashville", "TN"): (36.1627, -86.7816),
    ("Knoxville", "TN"): (35.9606, -83.9207),
    ("Louisville", "KY"): (38.2527, -85.7585),
    ("Lexington", "KY"): (38.0406, -84.5037),
    ("Paducah", "KY"): (37.0834, -88.6000),
    ("Birmingham", "AL"): (33.5186, -86.8104),
    ("Atlanta", "GA"): (33.7490, -84.3880),
    ("Savannah", "GA"): (32.0809, -81.0912),
    ("Jackson", "MS"): (32.2988, -90.1848),
    ("Shreveport", "LA"): (32.5252, -93.7502),
    ("Little Rock", "AR"): (34.7465, -92.2896),
    # --- Florida ---
    ("Jacksonville", "FL"): (30.3322, -81.6557),
    ("Live Oak", "FL"): (30.2947, -82.9840),
    ("Chipley", "FL"): (30.7816, -85.5386),
    ("Orlando", "FL"): (28.5383, -81.3792),
    ("Tampa", "FL"): (27.9506, -82.4572),
    # --- Texas / Southwest ---
    ("Dallas", "TX"): (32.7767, -96.7970),
    ("Houston", "TX"): (29.7604, -95.3698),
    ("San Antonio", "TX"): (29.4241, -98.4936),
    ("Austin", "TX"): (30.2672, -97.7431),
    ("Laredo", "TX"): (27.5036, -99.5075),
    ("Amarillo", "TX"): (35.2220, -101.8313),
    ("Lubbock", "TX"): (33.5779, -101.8552),
    ("El Paso", "TX"): (31.7619, -106.4850),
    ("Albuquerque", "NM"): (35.0844, -106.6504),
    ("Phoenix", "AZ"): (33.4484, -112.0740),
    ("Denver", "CO"): (39.7392, -104.9903),
    ("Salt Lake City", "UT"): (40.7608, -111.8910),
    ("Billings", "MT"): (45.7833, -108.5007),
    # --- East ---
    ("Charlotte", "NC"): (35.2271, -80.8431),
    ("Greensboro", "NC"): (36.0726, -79.7920),
    ("Richmond", "VA"): (37.5407, -77.4360),
    ("Roanoke", "VA"): (37.2710, -79.9414),
    ("Hagerstown", "MD"): (39.6418, -77.7200),
    ("Harrisburg", "PA"): (40.2732, -76.8867),
    ("Allentown", "PA"): (40.6023, -75.4714),
    ("Buffalo", "NY"): (42.8864, -78.8784),
    ("Syracuse", "NY"): (43.0481, -76.1474),
}

YARD = ("Romeoville", "IL")

# Compass bearings used in the position strings, in degrees.
_COMPASS = {
    "N": 0.0, "NNE": 22.5, "NE": 45.0, "ENE": 67.5,
    "E": 90.0, "ESE": 112.5, "SE": 135.0, "SSE": 157.5,
    "S": 180.0, "SSW": 202.5, "SW": 225.0, "WSW": 247.5,
    "W": 270.0, "WNW": 292.5, "NW": 315.0, "NNW": 337.5,
}
_COMPASS_ORDER = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
                  "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]


def haversine_mi(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Great-circle distance between two (lat, lon) points, in statute miles."""
    lat1, lon1 = math.radians(a[0]), math.radians(a[1])
    lat2, lon2 = math.radians(b[0]), math.radians(b[1])
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(math.sqrt(min(1.0, h)))


def bearing_deg(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Initial compass bearing from point a to point b, in degrees (0 = north)."""
    lat1, lon1 = math.radians(a[0]), math.radians(a[1])
    lat2, lon2 = math.radians(b[0]), math.radians(b[1])
    dlon = lon2 - lon1
    y = math.sin(dlon) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def offset_point(origin: tuple[float, float], distance_mi: float,
                 bearing: float) -> tuple[float, float]:
    """Project a point `distance_mi` from `origin` along `bearing` degrees."""
    ang = distance_mi / EARTH_RADIUS_MI
    brg = math.radians(bearing)
    lat1, lon1 = math.radians(origin[0]), math.radians(origin[1])
    lat2 = math.asin(math.sin(lat1) * math.cos(ang) +
                     math.cos(lat1) * math.sin(ang) * math.cos(brg))
    lon2 = lon1 + math.atan2(math.sin(brg) * math.sin(ang) * math.cos(lat1),
                             math.cos(ang) - math.sin(lat1) * math.sin(lat2))
    return (math.degrees(lat2), (math.degrees(lon2) + 540) % 360 - 180)


def compass_label(bearing: float) -> str:
    """Nearest 16-point compass label for a bearing in degrees."""
    return _COMPASS_ORDER[int((bearing + 11.25) % 360 // 22.5)]


def nearest_town(point: tuple[float, float]) -> tuple[tuple[str, str], float]:
    """Return the closest gazetteer town to `point` and the distance in miles."""
    best, best_d = None, float("inf")
    for key, coord in TOWNS.items():
        d = haversine_mi(point, coord)
        if d < best_d:
            best, best_d = key, d
    return best, best_d  # type: ignore[return-value]


def format_position(point: tuple[float, float]) -> str:
    """
    Render a coordinate the way the ELD and ORB feeds do.

    Within 2 miles of a town centroid the feeds drop the offset and report the
    bare town, e.g. ``"Romeoville, IL"``.  Otherwise they report an offset,
    e.g. ``"34mi SW of Toledo, OH"``.
    """
    (town, state), dist = nearest_town(point)
    if dist < 2.0:
        return f"{town}, {state}"
    brg = bearing_deg(TOWNS[(town, state)], point)
    return f"{round(dist)}mi {compass_label(brg)} of {town}, {state}"


_POS_RE = re.compile(
    r"^\s*(?:(?P<dist>\d+(?:\.\d+)?)\s*mi\s+(?P<dir>[NSEW]{1,3})\s+of\s+)?"
    r"(?P<town>[A-Za-z.\s\-']+?)\s*,\s*(?P<state>[A-Z]{2})\s*$"
)


def parse_position(text: Optional[str]) -> Optional[Tuple[float, float]]:
    """
    Resolve a free-text feed position back to (lat, lon).

    Handles both ``"Romeoville, IL"`` and ``"34mi SW of Toledo, OH"``.
    Returns None when the string is blank, malformed, or names a town that is
    not in the gazetteer -- the caller decides how to treat an unresolvable
    position rather than having a silent (0, 0) leak into the distance maths.
    """
    if not text or not str(text).strip():
        return None
    m = _POS_RE.match(str(text).strip())
    if not m:
        return None
    key = (m.group("town").strip(), m.group("state").upper())
    if key not in TOWNS:
        return None
    base = TOWNS[key]
    if m.group("dist") is None:
        return base
    return offset_point(base, float(m.group("dist")), _COMPASS[m.group("dir").upper()])


def interpolate(a: tuple[float, float], b: tuple[float, float],
                frac: float) -> tuple[float, float]:
    """Point a fraction `frac` of the way along the great circle from a to b."""
    frac = max(0.0, min(1.0, frac))
    total = haversine_mi(a, b)
    if total < 0.01:
        return a
    return offset_point(a, total * frac, bearing_deg(a, b))
