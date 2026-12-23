-- Owner: Fenet. Monthly summary of every price series.
\set ON_ERROR_STOP on

CREATE MATERIALIZED VIEW mv_monthly_series_summary AS
SELECT commodity_id, market_id, unit, pricetype, currency, priceflag,
       date_trunc('month', obs_date)::date AS month,
       COUNT(*)   AS observations,
       AVG(price) AS avg_price,
       MIN(price) AS min_price,
       MAX(price) AS max_price
FROM price_observation
WHERE is_test = false
GROUP BY commodity_id, market_id, unit, pricetype, currency, priceflag,
         date_trunc('month', obs_date)::date;

GRANT SELECT ON mv_monthly_series_summary TO analyst_role, reviewer_role;

-- Only the owner can refresh a view, so the importer calls this function.
CREATE FUNCTION refresh_monthly_summary() RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = public
AS 'REFRESH MATERIALIZED VIEW mv_monthly_series_summary';

REVOKE ALL ON FUNCTION refresh_monthly_summary() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION refresh_monthly_summary() TO importer_role;
