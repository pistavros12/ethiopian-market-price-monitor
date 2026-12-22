# Ethiopian-market-price-monitor
## Rebira: SQL reports and group rule

**Database contribution:** [sql/reports.sql](sql/reports.sql)
- View `v_monthly_price`
- `compare_markets` and `excluded_months` (market comparison)
- `large_changes` (changes to review, 8.5% by default)
- `three_month_average` (group rule)

**Test:** [tests/test_reports.sql](tests/test_reports.sql)

Run from the project folder:

    psql -U postgres -d market_price_monitor -v ON_ERROR_STOP=1 -f tests/test_reports.sql

Expected output includes `All report tests passed`.
