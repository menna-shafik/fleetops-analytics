-- ---------------------------------------------------------------------------
-- FleetOps analytical warehouse -- star schema
--
-- Four fact tables, each at a stated grain, around shared conformed
-- dimensions.  The grain is written on every fact table because almost every
-- wrong fleet number comes from joining two facts at different grains and
-- double-counting: a tractor-day joined to an invoice will multiply the
-- tractor's miles by the number of invoices it had that day unless the
-- aggregation is done on one side first.
-- ---------------------------------------------------------------------------

DROP TABLE IF EXISTS ref_assumption;
DROP TABLE IF EXISTS fact_invoice_line;
DROP TABLE IF EXISTS fact_invoice;
DROP TABLE IF EXISTS fact_assignment;
DROP TABLE IF EXISTS fact_trailer_day;
DROP TABLE IF EXISTS fact_truck_day;
DROP TABLE IF EXISTS dim_shop;
DROP TABLE IF EXISTS dim_driver;
DROP TABLE IF EXISTS dim_trailer;
DROP TABLE IF EXISTS dim_truck;
DROP TABLE IF EXISTS dim_date;

-- Stated inputs behind every derived figure.  Queries join to this instead of
-- hard-coding a rate, so one change moves SQL, Excel and Power BI together.
CREATE TABLE ref_assumption (
    key    TEXT PRIMARY KEY,
    value  REAL NOT NULL,
    unit   TEXT,
    note   TEXT,
    source TEXT
);

-- --------------------------------------------------------------- dimensions
CREATE TABLE dim_date (
    date_key      INTEGER PRIMARY KEY,   -- yyyymmdd
    date          TEXT    NOT NULL,
    year          INTEGER NOT NULL,
    month         INTEGER NOT NULL,
    month_name    TEXT    NOT NULL,
    year_month    TEXT    NOT NULL,      -- yyyy-mm, for ordering
    quarter       INTEGER NOT NULL,
    iso_week      INTEGER NOT NULL,
    day_of_week   INTEGER NOT NULL,      -- 0 = Monday
    day_name      TEXT    NOT NULL,
    is_weekend    INTEGER NOT NULL
);

CREATE TABLE dim_truck (
    truck_unit    TEXT PRIMARY KEY,
    authority     TEXT,
    model_year    INTEGER,
    age_years     INTEGER,
    is_power_only INTEGER,               -- derived from position data
    first_seen    TEXT,
    last_seen     TEXT,
    days_on_fleet INTEGER
);

CREATE TABLE dim_trailer (
    trailer_unit  TEXT PRIMARY KEY,
    authority     TEXT,
    tracker       TEXT,                  -- ORB | ILOCA | NONE
    model_year    INTEGER,
    age_years     INTEGER,
    data_quality_note TEXT
);

CREATE TABLE dim_driver (
    driver_key    INTEGER PRIMARY KEY,
    driver_name   TEXT UNIQUE NOT NULL,
    first_seen    TEXT,
    last_seen     TEXT,
    days_driving  INTEGER,
    trucks_driven TEXT
);

CREATE TABLE dim_shop (
    shop_key      INTEGER PRIMARY KEY,
    shop_name     TEXT UNIQUE NOT NULL,
    shop_city     TEXT,
    shop_state    TEXT,
    shop_kind     TEXT                   -- primary | regional | dealer | roadside
);

-- --------------------------------------------------------------------- facts
-- Grain: one row per tractor per calendar day.
CREATE TABLE fact_truck_day (
    date_key         INTEGER NOT NULL REFERENCES dim_date(date_key),
    truck_unit       TEXT    NOT NULL REFERENCES dim_truck(truck_unit),
    driver_key       INTEGER REFERENCES dim_driver(driver_key),
    status           TEXT    NOT NULL,   -- OTR | Yard | Maintenance | Off
    lat              REAL,
    lon              REAL,
    position_trusted INTEGER NOT NULL,
    odometer         INTEGER,
    miles            REAL,               -- derived from the odometer delta
    yard_dist_mi     REAL,
    flags            TEXT,
    PRIMARY KEY (date_key, truck_unit)
);

-- Grain: one row per trailer per calendar day.
CREATE TABLE fact_trailer_day (
    date_key         INTEGER NOT NULL REFERENCES dim_date(date_key),
    trailer_unit     TEXT    NOT NULL REFERENCES dim_trailer(trailer_unit),
    status           TEXT,               -- NULL = absent from both trackers
    lat              REAL,
    lon              REAL,
    position_trusted INTEGER NOT NULL,
    gps_age_days     INTEGER,
    is_tracked       INTEGER NOT NULL,
    flags            TEXT,
    PRIMARY KEY (date_key, trailer_unit)
);

-- Grain: one row per tractor per calendar day -- the matcher's output.
CREATE TABLE fact_assignment (
    date_key          INTEGER NOT NULL REFERENCES dim_date(date_key),
    truck_unit        TEXT    NOT NULL REFERENCES dim_truck(truck_unit),
    trailer_unit      TEXT    REFERENCES dim_trailer(trailer_unit),
    truck_status      TEXT,
    distance_mi       REAL,
    margin_mi         REAL,
    match_source      TEXT,              -- location | roster_fallback | none
    confidence        TEXT,              -- high | medium | low | n/a
    roster_agrees     INTEGER,
    needs_confirmation INTEGER,
    flags             TEXT,
    PRIMARY KEY (date_key, truck_unit)
);

-- Grain: one row per invoice.
CREATE TABLE fact_invoice (
    invoice_no      TEXT PRIMARY KEY,
    date_key        INTEGER NOT NULL REFERENCES dim_date(date_key),
    unit_no         TEXT,                -- NULL where the entry omitted it
    asset_type      TEXT,                -- truck | trailer
    shop_key        INTEGER REFERENCES dim_shop(shop_key),
    category        TEXT,                -- PM check | Repair | Tires | ...
    component       TEXT,
    severity        TEXT,
    odometer        INTEGER,
    total_amount    REAL NOT NULL,
    payer           TEXT,
    expected_payer  TEXT,
    flags           TEXT
);

-- Grain: one row per invoice line.
CREATE TABLE fact_invoice_line (
    invoice_no      TEXT NOT NULL REFERENCES fact_invoice(invoice_no),
    line_no         INTEGER NOT NULL,
    unit_no         TEXT,
    date_key        INTEGER NOT NULL REFERENCES dim_date(date_key),
    line_type       TEXT,                -- Labor | Parts | Shop supplies | Tax
    description     TEXT,
    qty             REAL,
    unit_price      REAL,
    amount          REAL NOT NULL,
    PRIMARY KEY (invoice_no, line_no)
);

CREATE INDEX idx_truck_day_unit    ON fact_truck_day(truck_unit);
CREATE INDEX idx_truck_day_status  ON fact_truck_day(status);
CREATE INDEX idx_trailer_day_unit  ON fact_trailer_day(trailer_unit);
CREATE INDEX idx_assign_trailer    ON fact_assignment(trailer_unit);
CREATE INDEX idx_invoice_unit      ON fact_invoice(unit_no);
CREATE INDEX idx_invoice_shop      ON fact_invoice(shop_key);
CREATE INDEX idx_invoice_date      ON fact_invoice(date_key);
CREATE INDEX idx_line_invoice      ON fact_invoice_line(invoice_no);
