-- report1_price_history.sql | Owner: Eba
-- Report 1: Monthly price history for one market and one series.
-- Uses a recursive CTE to build every calendar month in the range so months
-- with no qualifying row stay visible with price = NULL (never 0).
-- Default series filter uses Retail, ETB, priceflag = 'actual', test rows excluded.

CREATE OR REPLACE FUNCTION price_history(
    p_commodity int,
    p_unit      text,
    p_market    int,
    p_start     date,
    p_end       date,
    p_pricetype text DEFAULT 'Retail',
    p_currency  text DEFAULT 'ETB',
    p_priceflag text DEFAULT 'actual'
)
RETURNS TABLE (
    month           date,
    market_id       integer,
    market_name     text,
    commodity_id    integer,
    commodity_name  text,
    unit            text,
    pricetype       text,
    currency        text,
    priceflag       text,
    price           numeric,
    status          text,
    observation_ids bigint[]
)
LANGUAGE sql STABLE AS $$
    WITH RECURSIVE calendar_months AS (
        SELECT date_trunc('month', p_start)::date AS month
        WHERE date_trunc('month', p_start)::date <= date_trunc('month', p_end)::date
        UNION ALL
        SELECT (cm.month + interval '1 month')::date
        FROM calendar_months cm
        WHERE cm.month < date_trunc('month', p_end)::date
    ),
    monthly_obs AS (
        SELECT date_trunc('month', po.obs_date)::date AS month,
               round(avg(po.price), 2) AS price,
               array_agg(po.observation_id ORDER BY po.observation_id) AS observation_ids
        FROM price_observation po
        WHERE po.commodity_id = p_commodity
          AND po.unit = p_unit
          AND po.market_id = p_market
          AND po.pricetype = p_pricetype
          AND po.currency::text = p_currency
          AND po.priceflag = p_priceflag
          AND po.is_test = false
          AND po.obs_date >= date_trunc('month', p_start)::date
          AND po.obs_date < (date_trunc('month', p_end)::date + interval '1 month')::date
        GROUP BY date_trunc('month', po.obs_date)::date
    )
    SELECT cm.month,
           p_market AS market_id,
           m.market_name,
           p_commodity AS commodity_id,
           c.commodity_name,
           p_unit AS unit,
           p_pricetype AS pricetype,
           p_currency AS currency,
           p_priceflag AS priceflag,
           mo.price,
           CASE WHEN mo.price IS NULL THEN 'missing' ELSE 'available' END AS status,
           mo.observation_ids
    FROM calendar_months cm
    LEFT JOIN market m ON m.market_id = p_market
    LEFT JOIN commodity c ON c.commodity_id = p_commodity
    LEFT JOIN monthly_obs mo ON mo.month = cm.month
    ORDER BY cm.month;
$$;
