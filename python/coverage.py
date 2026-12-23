# Owner: Fenet. Report 4: months with a price for each market in an area.
# Group rows use retail ETB prices, flag 'actual'.

COVERAGE_SQL = """
SELECT m.market_id,
       m.market_name,
       COUNT(DISTINCT date_trunc('month', p.obs_date)) AS months_with_price,
       COUNT(DISTINCT date_trunc('month', p.obs_date))
           FILTER (WHERE p.priceflag = 'actual') AS actual_months,
       COUNT(DISTINCT date_trunc('month', p.obs_date))
           FILTER (WHERE p.priceflag = 'aggregate') AS aggregate_months,
       COUNT(DISTINCT date_trunc('month', p.obs_date))
           FILTER (WHERE p.priceflag = 'actual,aggregate') AS mixed_months
FROM market m
LEFT JOIN price_observation p
       ON p.market_id = m.market_id
      AND p.commodity_id = %(commodity_id)s
      AND p.unit = %(unit)s
      AND p.pricetype = %(pricetype)s
      AND p.currency = %(currency)s
      AND p.priceflag = ANY(%(flags)s)
      AND p.obs_date >= %(start)s
      AND p.obs_date < %(end)s
      AND p.is_test = false
WHERE m.admin1 = %(area)s
GROUP BY m.market_id, m.market_name
ORDER BY months_with_price DESC, m.market_name
"""


def coverage_report(conn, area, commodity_id, unit="100 KG", pricetype="Retail",
                    currency="ETB", flags=("actual",),
                    start="2025-01-01", end="2026-01-01"):
    # end is not included
    params = {
        "area": area, "commodity_id": commodity_id, "unit": unit,
        "pricetype": pricetype, "currency": currency,
        "flags": list(flags), "start": start, "end": end,
    }
    return conn.execute(COVERAGE_SQL, params).fetchall()


def print_coverage(rows, flags=("actual",)):
    print("Flags included:", "; ".join(flags))
    print(f"{'ID':>6}  {'Market':<25} {'Months':>6} {'actual':>6} {'aggr':>5} {'mixed':>5}")
    for market_id, name, months, actual, aggregate, mixed in rows:
        print(f"{market_id:>6}  {name:<25} {months:>6} {actual:>6} {aggregate:>5} {mixed:>5}")
