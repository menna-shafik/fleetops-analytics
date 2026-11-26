"""
Fleet reference data: the roster, tracker-vendor assignment and repair shops.

Every identifier, driver name and shop in this module is synthetic.  The
*shape* of the roster mirrors a real mixed-authority dry-van operation -- two
operating authorities, a handful of power-only tractors, one dedicated lane
running two trailers, a set of decommissioned units that still turn up in
vendor exports -- because that shape is what the pipeline has to cope with.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

# ---------------------------------------------------------------------------
# Reporting window
# ---------------------------------------------------------------------------
PERIOD_START = date(2025, 12, 1)
PERIOD_END = date(2026, 11, 30)

# ---------------------------------------------------------------------------
# Tractors
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Truck:
    unit: str
    authority: str                 # "AMG" or "AAA"
    driver: str
    model_year: int
    power_only: bool = False       # runs without a company trailer
    dedicated_lane: bool = False   # fixed lane, rotates two trailers
    hired: date = PERIOD_START     # first day on the active roster
    released: date | None = None   # last day on the roster, None = still active
    alt_driver_name: str | None = None  # same human, spelled differently upstream


TRUCKS: list[Truck] = [
    Truck("1140", "AMG", "Dwayne Carlisle",     2021, power_only=True),
    Truck("1141", "AMG", "Grigor Kavanagh",     2020),
    Truck("1150", "AMG", "Sarkis Yousef",       2021),
    Truck("1152", "AMG", "Milan Khoury",        2022),
    Truck("1153", "AMG", "Samir Polat",         2022, dedicated_lane=True),
    Truck("1154", "AMG", "Samuel Mattei",       2023, hired=date(2026, 2, 16)),
    Truck("1155", "AMG", "Terrence Whitfield",  2023),
    Truck("1156", "AMG", "Haroun Sahli",        2024, hired=date(2026, 9, 21)),
    Truck("3028", "AAA", "Mateo Alonzo",        2019, power_only=True),
    Truck("3059", "AAA", "Amir Tamimi",         2020),
    Truck("3068", "AAA", "Adel Fouad",          2020),
    Truck("3069", "AAA", "Ayouba Yerima",       2021),
    Truck("4001", "AMG", "Marcus Bramley",      2022, power_only=True),
    Truck("4002", "AMG", "Antonio Jimenez",     2022, power_only=True),
    Truck("4004", "AMG", "Ahmad Bawi",          2022),
    Truck("4005", "AMG", "Yoan Castellanos",    2023),
    Truck("4006", "AMG", "Daniel Moss",         2023),
    Truck("4007", "AMG", "Ilyas Wardah",        2023),
    # Driver change mid-period: the roster sheet lags by weeks.
    Truck("4010", "AMG", "Rodney Marimon",      2023, released=date(2026, 7, 31)),
    Truck("4010B", "AMG", "Artavis Clarke",     2023, hired=date(2026, 8, 1)),
    Truck("4012", "AAA", "Bashar Odisho",       2021),
    Truck("4013", "AAA", "Oscar Fontaine",      2021),
    Truck("4014", "AMG", "Nawar Jammal",        2022),
    # Same human, two spellings across the ELD feed and the roster sheet.
    Truck("4015", "AMG", "Bahaa Zain",          2022, alt_driver_name="Bahaa Zainulabedeen"),
    Truck("4016", "AMG", "Hadi Jasem",          2023, released=date(2026, 10, 15)),
    Truck("4017", "AMG", "Fadi Yacoub",         2024),
    Truck("4018", "AMG", "Haydar Khatib",       2024, hired=date(2026, 1, 12)),
    Truck("4019", "AMG", "Abdullah Gburi",      2024),
]

# Unit 4010 is one tractor driven by two people in sequence.  The simulator
# treats "4010B" as a continuation of "4010" and emits a single unit number.
TRUCK_UNIT_ALIAS = {"4010B": "4010"}

# Tractors that appear in upstream exports but are not part of the active
# operation (sold, transferred to another carrier, or owner-operator).
EXCLUDED_TRUCKS = ["3032", "1146", "1148"]

# ---------------------------------------------------------------------------
# Trailers
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Trailer:
    unit: str
    authority: str
    tracker: str            # "ORB" | "ILOCA" | "NONE"
    model_year: int
    note: str = ""


TRAILERS: list[Trailer] = [
    Trailer("530079", "AMG", "ORB",   2019),
    Trailer("530080", "AMG", "ORB",   2019),
    # Physical tracker unit is dead; never appears in either vendor export.
    Trailer("530084", "AMG", "NONE",  2019, note="tracker hardware failed"),
    Trailer("530085", "AMG", "ORB",   2019),
    Trailer("530090", "AMG", "ORB",   2020),
    Trailer("531053", "AAA", "ILOCA", 2020),
    Trailer("531054", "AAA", "ILOCA", 2020),
    Trailer("531062", "AAA", "ILOCA", 2020),
    Trailer("533248", "AMG", "ORB",   2021, note="duplicated in ORB export"),
    Trailer("533280", "AMG", "ORB",   2021, note="intermittently absent from export"),
    Trailer("533292", "AMG", "ORB",   2021),
    Trailer("533390", "AMG", "ORB",   2022),
    Trailer("533408", "AMG", "ORB",   2022),
    Trailer("533409", "AMG", "ORB",   2022),
    Trailer("533423", "AMG", "ORB",   2022),
    Trailer("533448", "AMG", "ORB",   2022),
    # Tracker stops reporting a new position partway through the period.
    Trailer("533450", "AMG", "ILOCA", 2022, note="position frozen from 2026-09-28"),
    Trailer("533454", "AMG", "ORB",   2022),
    Trailer("533496", "AMG", "ORB",   2023),
    Trailer("533502", "AMG", "ILOCA", 2023, note="position frozen from 2026-10-06"),
    Trailer("534442", "AAA", "ILOCA", 2024),
    Trailer("534443", "AAA", "ILOCA", 2024),
    Trailer("534444", "AAA", "ILOCA", 2024),
    Trailer("534445", "AMG", "ORB",   2024),
]

# Decommissioned / totalled trailers still carried on the vendor accounts.
EXCLUDED_TRAILERS = ["530098", "531045", "531047", "533293", "533294", "533295"]

FROZEN_TRACKERS = {"533450": date(2026, 9, 28), "533502": date(2026, 10, 6)}
NO_TRACKER = {"530084"}
DUPLICATED_IN_EXPORT = {"533248"}
INTERMITTENTLY_MISSING = {"533280"}

DEDICATED_LANE_TRAILERS = ("533390", "533409")
DEDICATED_LANE_DROP = ("Avon Lake", "OH")

# ---------------------------------------------------------------------------
# Repair shops.  `share` is the intended fraction of total spend -- the
# concentration on the primary vendor is the central finding of the project.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Shop:
    name: str
    address: str
    city: str
    state: str
    kind: str          # "primary" | "regional" | "roadside" | "dealer"
    weight: float      # relative likelihood of being chosen
    price_index: float = 1.00   # multiplier against the fleet-average labour rate


SHOPS: list[Shop] = [
    Shop("Ridgeline Truck & Trailer Service", "1471 Normantown Rd", "Romeoville", "IL",
         "primary", weight=0.52, price_index=1.14),
    Shop("Crossroads Diesel Repair", "908 S Larkin Ave", "Joliet", "IL",
         "regional", weight=0.09, price_index=0.93),
    Shop("Great Lakes Fleet Services", "2210 Enterprise Dr", "Toledo", "OH",
         "regional", weight=0.07, price_index=0.97),
    Shop("Midway Trailer Works", "615 W 41st St", "Chicago", "IL",
         "regional", weight=0.06, price_index=0.91),
    Shop("Summit Freightliner of Indy", "4420 W Morris St", "Indianapolis", "IN",
         "dealer", weight=0.05, price_index=1.31),
    Shop("Lone Star Diesel Center", "3300 S Lamar Blvd", "Dallas", "TX",
         "regional", weight=0.05, price_index=0.95),
    Shop("Volunteer Truck Care", "1820 Brick Church Pike", "Nashville", "TN",
         "regional", weight=0.04, price_index=0.98),
    Shop("Gateway Commercial Tire", "7100 N Broadway", "St. Louis", "MO",
         "regional", weight=0.04, price_index=0.89),
    Shop("Peach State Fleet Repair", "5125 Fulton Industrial Blvd", "Atlanta", "GA",
         "regional", weight=0.03, price_index=1.02),
    Shop("I-80 Roadside Assist", "Mile 284 I-80", "Des Moines", "IA",
         "roadside", weight=0.02, price_index=1.42),
    Shop("Twin Ports Mobile Repair", "4401 Grand Ave", "Minneapolis", "MN",
         "roadside", weight=0.02, price_index=1.38),
    Shop("Sunbelt Kenworth Service", "7412 E Washington St", "Phoenix", "AZ",
         "dealer", weight=0.01, price_index=1.29),
]

PRIMARY_SHOP = SHOPS[0].name

# ---------------------------------------------------------------------------
# Lanes the fleet actually runs, as (origin, destination) town keys.
# ---------------------------------------------------------------------------
LANES: list[tuple[tuple[str, str], tuple[str, str]]] = [
    (("Romeoville", "IL"), ("Dallas", "TX")),
    (("Romeoville", "IL"), ("Atlanta", "GA")),
    (("Romeoville", "IL"), ("Harrisburg", "PA")),
    (("Romeoville", "IL"), ("Minneapolis", "MN")),
    (("Romeoville", "IL"), ("Kansas City", "MO")),
    (("Romeoville", "IL"), ("Memphis", "TN")),
    (("Chicago", "IL"), ("Detroit", "MI")),
    (("Chicago", "IL"), ("Columbus", "OH")),
    (("Gary", "IN"), ("Louisville", "KY")),
    (("Dallas", "TX"), ("Phoenix", "AZ")),
    (("Dallas", "TX"), ("Laredo", "TX")),
    (("Atlanta", "GA"), ("Jacksonville", "FL")),
    (("Atlanta", "GA"), ("Charlotte", "NC")),
    (("Memphis", "TN"), ("Houston", "TX")),
    (("Nashville", "TN"), ("Savannah", "GA")),
    (("Minneapolis", "MN"), ("Denver", "CO")),
    (("Kansas City", "MO"), ("Salt Lake City", "UT")),
    (("Harrisburg", "PA"), ("Buffalo", "NY")),
    (("Columbus", "OH"), ("Richmond", "VA")),
    (("Detroit", "MI"), ("Toledo", "OH")),
    (("Louisville", "KY"), ("Birmingham", "AL")),
    (("Houston", "TX"), ("El Paso", "TX")),
    (("Des Moines", "IA"), ("Omaha", "NE")),
    (("Grand Rapids", "MI"), ("Cleveland", "OH")),
    (("Tampa", "FL"), ("Orlando", "FL")),
    (("Oklahoma City", "OK"), ("Amarillo", "TX")),
    (("Milwaukee", "WI"), ("Madison", "WI")),
    (("Little Rock", "AR"), ("Shreveport", "LA")),
]

# The dedicated lane: a fixed weekly out-and-back.
DEDICATED_LANE_ROUTE = (("Romeoville", "IL"), ("Avon Lake", "OH"))

# Operating statuses used across the whole project.
STATUSES = ["OTR", "Yard", "Maintenance", "Off", "Parked", "Stationary"]


def active_trucks(on: date) -> list[Truck]:
    """Roster as it stood on a given day."""
    out = []
    for t in TRUCKS:
        if t.hired <= on and (t.released is None or on <= t.released):
            out.append(t)
    return out


def truck_unit(t: Truck) -> str:
    """Public unit number, collapsing the driver-change alias."""
    return TRUCK_UNIT_ALIAS.get(t.unit, t.unit)
