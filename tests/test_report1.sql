-- test_report1.sql | Owner: Eba
-- Tests Report 1 (price_history recursive CTE) inside a temporary schema.
-- Run from the project folder:
--   psql -d market_price_monitor -v ON_ERROR_STOP=1 -f tests/test_report1.sql

BEGIN;
CREATE SCHEMA report1_test;
SET LOCAL search_path TO report1_test;
\i sql/schema.sql
\i sql/report1_price_history.sql

INSERT INTO market (market_id, market_name, countryiso3, admin1, admin2)
VALUES (475, 'Kobo', 'ETH', 'Amhara', 'N. WELLO');

INSERT INTO commodity (commodity_id, commodity_name, category)
VALUES (767, 'Teff (white)', 'cereals and tubers');

-- Jan and Mar have actual Retail ETB prices; Feb is missing on purpose.
-- Feb has an 'aggregate' row and a test row to confirm both are excluded.
INSERT INTO price_observation
    (obs_date, market_id, commodity_id, unit, priceflag, pricetype, currency, price, is_test)
VALUES
    ('2025-01-15', 475, 767, '100 KG', 'actual',    'Retail', 'ETB',  9768.00, false),
    ('2025-02-15', 475, 767, '100 KG', 'aggregate', 'Retail', 'ETB', 10000.00, false),
    ('2025-02-15', 475, 767, '100 KG', 'actual',    'Retail', 'ETB', 10500.00, true),
    ('2025-03-15', 475, 767, '100 KG', 'actual',    'Retail', 'ETB', 10864.00, false);

DO $$
DECLARE
    v_total_months int;
    v_feb_price numeric;
    v_feb_status text;
    v_jan_price numeric;
    v_empty_range int;
BEGIN
    SELECT count(*)
    INTO v_total_months
    FROM price_history(767, '100 KG', 475, '2025-01-01', '2025-04-01');
    ASSERT v_total_months = 4, 'Expected 4 calendar months';

    SELECT price, status
    INTO v_feb_price, v_feb_status
    FROM price_history(767, '100 KG', 475, '2025-01-01', '2025-04-01')
    WHERE month = DATE '2025-02-01';
    ASSERT v_feb_price IS NULL, 'Missing month must have NULL price, not 0';
    ASSERT v_feb_status = 'missing', 'Missing month status should be missing';

    SELECT price
    INTO v_jan_price
    FROM price_history(767, '100 KG', 475, '2025-01-01', '2025-04-01')
    WHERE month = DATE '2025-01-01';
    ASSERT v_jan_price = 9768.00, 'January price mismatch';

    SELECT count(*)
    INTO v_empty_range
    FROM price_history(767, '100 KG', 475, '2025-05-01', '2025-01-01');
    ASSERT v_empty_range = 0, 'Inverted date range should return 0 rows';

    RAISE NOTICE 'All Report 1 tests passed';
END $$;

ROLLBACK;
