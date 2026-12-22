-- reports.sql | Owner: Rebira
-- Market comparison, changes to review, and the group rule.
-- All results use: Retail, ETB, priceflag = 'actual', test rows excluded.

-- One row per series, market and month.
-- observation_ids lets us trace a result back to the source rows.
CREATE OR REPLACE VIEW v_monthly_price AS
SELECT commodity_id,
       unit,
       market_id,
       date_trunc('month', obs_date)::date AS month,
       round(avg(price), 2) AS price,
       array_agg(observation_id ORDER BY observation_id) AS observation_ids
FROM price_observation
WHERE pricetype = 'Retail'
  AND currency = 'ETB'
  AND priceflag = 'actual'
  AND is_test = false
GROUP BY commodity_id, unit, market_id, date_trunc('month', obs_date);


-- REPORT 2: price at market A minus price at market B
CREATE OR REPLACE FUNCTION compare_markets(
    p_commodity int, p_unit text, p_market_a int, p_market_b int,
    p_start date, p_end date)
RETURNS TABLE (month date, price_a numeric, price_b numeric, difference numeric,
               ids_a bigint[], ids_b bigint[])
LANGUAGE sql STABLE AS $$
    SELECT a.month, a.price, b.price, a.price - b.price,
           a.observation_ids, b.observation_ids
    FROM v_monthly_price a
    JOIN v_monthly_price b
      ON b.month = a.month
     AND b.commodity_id = a.commodity_id
     AND b.unit = a.unit
    WHERE a.commodity_id = p_commodity
      AND a.unit = p_unit
      AND a.market_id = p_market_a
      AND b.market_id = p_market_b
      AND a.month BETWEEN p_start AND p_end
    ORDER BY a.month;
$$;

-- Months left out because one or both prices are missing.
-- p_start and p_end must be the first day of a month.
CREATE OR REPLACE FUNCTION excluded_months(
    p_commodity int, p_unit text, p_market_a int, p_market_b int,
    p_start date, p_end date)
RETURNS TABLE (month date)
LANGUAGE sql STABLE AS $$
    SELECT g::date
    FROM generate_series(p_start::timestamp, p_end::timestamp, interval '1 month') AS g
    EXCEPT
    SELECT c.month
    FROM compare_markets(p_commodity, p_unit, p_market_a, p_market_b, p_start, p_end) c
    ORDER BY 1;
$$;


-- REPORT 3: large changes between two calendar months in a row.
-- p_threshold is in percent. Our group uses 8.5.
CREATE OR REPLACE FUNCTION large_changes(
    p_commodity int, p_unit text, p_market int,
    p_start date, p_end date, p_threshold numeric DEFAULT 8.5)
RETURNS TABLE (prev_month date, month date, prev_price numeric, price numeric,
               change numeric, change_percent numeric,
               prev_ids bigint[], ids bigint[])
LANGUAGE sql STABLE AS $$
    WITH series AS (
        SELECT v.month, v.price, v.observation_ids,
               lag(v.month)           OVER (ORDER BY v.month) AS prev_month,
               lag(v.price)           OVER (ORDER BY v.month) AS prev_price,
               lag(v.observation_ids) OVER (ORDER BY v.month) AS prev_ids
        FROM v_monthly_price v
        WHERE v.commodity_id = p_commodity
          AND v.unit = p_unit
          AND v.market_id = p_market
          AND v.month BETWEEN p_start AND p_end
    )
    SELECT s.prev_month, s.month, s.prev_price, s.price,
           s.price - s.prev_price,
           round((s.price - s.prev_price) * 100 / nullif(s.prev_price, 0), 2),
           s.prev_ids, s.observation_ids
    FROM series s
    WHERE s.prev_month = (s.month - interval '1 month')::date  -- skip gaps
      AND abs(s.price - s.prev_price) * 100 / nullif(s.prev_price, 0) >= p_threshold
    ORDER BY s.month;
$$;


-- GROUP RULE (Section A, Group 6), shown with Report 3:
-- average of this month and the two months before it.
-- Shown only when all three prices exist.
CREATE OR REPLACE FUNCTION three_month_average(
    p_commodity int, p_unit text, p_market int, p_start date, p_end date)
RETURNS TABLE (month date, price numeric, average numeric, source_ids text)
LANGUAGE sql STABLE AS $$
    WITH series AS (
        SELECT v.month, v.price,
               count(*)     OVER w AS months_found,
               avg(v.price) OVER w AS avg_price,
               string_agg(array_to_string(v.observation_ids, ','), ',') OVER w AS source_ids
        FROM v_monthly_price v
        WHERE v.commodity_id = p_commodity
          AND v.unit = p_unit
          AND v.market_id = p_market
          AND v.month BETWEEN p_start AND p_end
        -- RANGE counts calendar months, not rows, so a gap stays a gap
        WINDOW w AS (ORDER BY v.month
                     RANGE BETWEEN interval '2 months' PRECEDING AND CURRENT ROW)
    )
    SELECT s.month, s.price, round(s.avg_price, 2), s.source_ids
    FROM series s
    WHERE s.months_found = 3
    ORDER BY s.month;
$$;