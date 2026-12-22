-- schema.sql
-- Ethiopian Market Price Monitor
-- Section A, Group 6  |  Teff (white), 100 KG, Retail, ETB, priceflag = 'actual'
-- Owner: Ribka
--
-- Running this file on an existing database drops everything and rebuilds it.

DROP TABLE IF EXISTS review_audit      CASCADE;
DROP TABLE IF EXISTS review_case       CASCADE;
DROP TABLE IF EXISTS price_observation CASCADE;
DROP TABLE IF EXISTS import_reject     CASCADE;
DROP TABLE IF EXISTS import_run        CASCADE;
DROP TABLE IF EXISTS commodity         CASCADE;
DROP TABLE IF EXISTS market            CASCADE;


-- One row = one market listed in the WFP market directory.
CREATE TABLE market (
    market_id    integer PRIMARY KEY,          -- source id from the CSV
    market_name  text    NOT NULL,
    countryiso3  char(3) NOT NULL DEFAULT 'ETH',
    admin1       text,                         -- region
    admin2       text,                         -- zone
    latitude     numeric(9,5) CHECK (latitude  BETWEEN  -90 AND  90),
    longitude    numeric(9,5) CHECK (longitude BETWEEN -180 AND 180)
);


-- One row = one commodity that appears in the price file.
CREATE TABLE commodity (
    commodity_id    integer PRIMARY KEY,       -- source id from the CSV
    commodity_name  text    NOT NULL,
    category        text
);


-- One row = one run of the import script on one source file.
CREATE TABLE import_run (
    import_run_id  serial PRIMARY KEY,
    source_file    text        NOT NULL,
    sha256         char(64)    NOT NULL,       -- checked against Data_Source.txt
    started_at     timestamptz NOT NULL DEFAULT now(),
    finished_at    timestamptz,
    rows_read      integer,
    rows_loaded    integer,
    rows_skipped   integer,                    -- already in the database
    rows_rejected  integer
);


-- One row = one source line that the import refused, with the reason.
CREATE TABLE import_reject (
    reject_id      serial  PRIMARY KEY,
    import_run_id  integer NOT NULL REFERENCES import_run (import_run_id),
    line_number    integer NOT NULL,
    raw_row        text    NOT NULL,
    reason         text    NOT NULL
);


-- One row = one recorded price for one market, commodity, unit,
-- price type, currency, flag and month.
CREATE TABLE price_observation (
    observation_id  bigserial PRIMARY KEY,
    obs_date        date          NOT NULL,
    market_id       integer       NOT NULL REFERENCES market (market_id),
    commodity_id    integer       NOT NULL REFERENCES commodity (commodity_id),
    unit            text          NOT NULL,       -- '100 KG', 'KG', 'L'
    priceflag       text          NOT NULL,       -- 'actual', 'aggregate', ...
    pricetype       text          NOT NULL,       -- 'Retail', 'Wholesale'
    currency        char(3)       NOT NULL,
    price           numeric(14,2) NOT NULL CHECK (price >= 0),
    usdprice        numeric(14,4),                -- optional, NULL when blank
    import_run_id   integer       REFERENCES import_run (import_run_id),
    is_test         boolean       NOT NULL DEFAULT false,
    CONSTRAINT uq_observation
        UNIQUE (obs_date, market_id, commodity_id,
                unit, priceflag, pricetype, currency)
);

-- Reports always filter by commodity and market, then order by date.
CREATE INDEX ix_obs_series
    ON price_observation (commodity_id, market_id, obs_date);


-- One row = one review case opened on one observation.
CREATE TABLE review_case (
    case_id            serial PRIMARY KEY,
    observation_id     bigint      NOT NULL REFERENCES price_observation (observation_id),
    status             text        NOT NULL DEFAULT 'open',
    priority           text        NOT NULL DEFAULT 'normal',
    open_reason        text        NOT NULL,
    opened_by          text        NOT NULL DEFAULT current_user,
    opened_at          timestamptz NOT NULL DEFAULT now(),
    decision           text,
    resolution_reason  text,
    resolved_by        text,
    resolved_at        timestamptz,

    CONSTRAINT ck_status   CHECK (status   IN ('open', 'resolved')),
    CONSTRAINT ck_priority CHECK (priority IN ('normal', 'high')),
    CONSTRAINT ck_decision CHECK (decision IS NULL OR decision IN
                           ('Keep', 'Follow up', 'Insufficient evidence')),

    -- an open case has no decision, a resolved case must have one
    CONSTRAINT ck_resolution CHECK (
        (status = 'open'
            AND decision IS NULL
            AND resolution_reason IS NULL
            AND resolved_at IS NULL)
        OR
        (status = 'resolved'
            AND decision IS NOT NULL
            AND resolution_reason IS NOT NULL
            AND resolved_by IS NOT NULL
            AND resolved_at IS NOT NULL)
    )
);

-- Only one open case per observation. Resolved cases are not limited,
-- so an observation can be reviewed again later.
CREATE UNIQUE INDEX ux_one_open_case
    ON review_case (observation_id)
    WHERE status = 'open';

-- The queue: high priority first, then oldest first.
CREATE INDEX ix_queue
    ON review_case (priority DESC, opened_at)
    WHERE status = 'open';


-- One row = one audited action on a review case. Written by a trigger.
CREATE TABLE review_audit (
    audit_id    bigserial   PRIMARY KEY,
    case_id     integer     NOT NULL REFERENCES review_case (case_id),
    action      text        NOT NULL,     -- 'opened' or 'resolved'
    old_status  text,
    new_status  text,
    decision    text,
    reviewer    text        NOT NULL DEFAULT current_user,
    changed_at  timestamptz NOT NULL DEFAULT now()
);
