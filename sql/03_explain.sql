-- Owner: Fenet. Same query and data, without and with an index.
-- Everything is rolled back, so the database is not changed.
--   psql -d market_price_monitor -f 03_explain.sql > explain_output.txt
\set ON_ERROR_STOP on
BEGIN;
DROP INDEX IF EXISTS ix_obs_series;
ANALYZE price_observation;

PREPARE report AS
SELECT m.market_name, p.obs_date, p.price
FROM price_observation p
JOIN market m ON m.market_id = p.market_id
WHERE p.commodity_id = (SELECT commodity_id FROM commodity
                        WHERE commodity_name = 'Teff (white)')
  AND p.market_id IN (475, 483)
  AND p.pricetype = 'Retail' AND p.currency = 'ETB' AND p.priceflag = 'actual'
  AND p.obs_date >= '2025-01-01' AND p.obs_date < '2026-01-01'
  AND p.is_test = false
ORDER BY m.market_name, p.obs_date;

\echo '--- BEFORE INDEX ---'
EXPLAIN (ANALYZE, BUFFERS) EXECUTE report;
CREATE TEMP TABLE result_before AS EXECUTE report;

CREATE INDEX ix_obs_series ON price_observation (commodity_id, market_id, obs_date);
ANALYZE price_observation;

\echo '--- AFTER INDEX ---'
EXPLAIN (ANALYZE, BUFFERS) EXECUTE report;
CREATE TEMP TABLE result_after AS EXECUTE report;

\echo '--- rows that differ (must be 0) ---'
SELECT COUNT(*) FROM (
    (TABLE result_before EXCEPT ALL TABLE result_after)
    UNION ALL
    (TABLE result_after EXCEPT ALL TABLE result_before)
) AS diff;
ROLLBACK;
