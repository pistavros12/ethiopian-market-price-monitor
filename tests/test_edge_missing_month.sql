-- Owner: Bereket. Edge case: a missing month (April).
-- The rule skips is_test rows, so these fake rows use the default (false).
-- ROLLBACK removes them all.
BEGIN;

INSERT INTO market (market_id, market_name) VALUES (999998, 'TEST market');
INSERT INTO commodity (commodity_id, commodity_name) VALUES (999998, 'TEST commodity');

INSERT INTO price_observation
    (obs_date, market_id, commodity_id, unit, priceflag, pricetype, currency, price)
VALUES
    ('2025-01-15', 999998, 999998, '100 KG', 'actual', 'Retail', 'ETB', 100),
    ('2025-02-15', 999998, 999998, '100 KG', 'actual', 'Retail', 'ETB', 200),
    ('2025-03-15', 999998, 999998, '100 KG', 'actual', 'Retail', 'ETB', 300),
    ('2025-05-15', 999998, 999998, '100 KG', 'actual', 'Retail', 'ETB', 500),
    ('2025-06-15', 999998, 999998, '100 KG', 'actual', 'Retail', 'ETB', 600),
    ('2025-07-15', 999998, 999998, '100 KG', 'actual', 'Retail', 'ETB', 700);

-- expect only March (200) and July (600)
SELECT month, price, average
FROM three_month_average(999998, '100 KG', 999998, '2025-01-01', '2025-12-01');

ROLLBACK;