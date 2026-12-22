-- test_reports.sql | Owner: Rebira
-- Run from the project folder.
-- Everything happens in a temporary schema and is rolled back at the end.

BEGIN;
CREATE SCHEMA rule_test;
SET LOCAL search_path TO rule_test;
\i sql/schema.sql
\i sql/reports.sql

INSERT INTO market (market_id, market_name, countryiso3)
VALUES (475, 'Kobo', 'ETH'), (483, 'Robe', 'ETH');
INSERT INTO commodity VALUES (1, 'Teff (white)', 'test');

-- Made-up prices. Kobo has no April on purpose (edge case).
INSERT INTO price_observation
    (obs_date, market_id, commodity_id, unit, priceflag, pricetype, currency, price)
SELECT d::date, m, 1, '100 KG', 'actual', 'Retail', 'ETB', p
FROM (VALUES
    ('2025-01-15', 475, 100), ('2025-02-15', 475, 110), ('2025-03-15', 475, 120),
    ('2025-05-15', 475, 200), ('2025-06-15', 475, 210), ('2025-07-15', 475, 220),
    ('2025-01-15', 483, 100), ('2025-02-15', 483, 130), ('2025-03-15', 483, 130),
    ('2025-04-15', 483, 130)
) AS t(d, m, p);

DO $$
BEGIN
    -- rule: only March (100,110,120) and July (200,210,220)
    ASSERT (SELECT string_agg(to_char(month,'MM') || '=' || average, ' ' ORDER BY month)
            FROM three_month_average(1,'100 KG',475,'2025-01-01','2025-12-01'))
           = '03=110.00 07=210.00', 'group rule is wrong';

    -- matched months: Jan, Feb, Mar
    ASSERT (SELECT count(*) FROM compare_markets(1,'100 KG',475,483,'2025-01-01','2025-12-01')) = 3,
           'matched month count is wrong';

    -- the other 9 months are excluded
    ASSERT (SELECT count(*) FROM excluded_months(1,'100 KG',475,483,'2025-01-01','2025-12-01')) = 9,
           'excluded months are wrong';

    -- March to May jumps a lot, but April is missing, so nothing is reported
    -- (20 is passed here so the small made-up steps are not counted)
    ASSERT (SELECT count(*) FROM large_changes(1,'100 KG',475,'2025-01-01','2025-12-01',20)) = 0,
           'compared across a gap';

    -- Robe Jan to Feb is +30%
    ASSERT (SELECT change_percent FROM large_changes(1,'100 KG',483,'2025-01-01','2025-12-01',20)) = 30.00,
           'large change is wrong';

    RAISE NOTICE 'All report tests passed';
END $$;

ROLLBACK;