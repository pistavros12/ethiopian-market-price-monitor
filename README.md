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

## Fenet: roles, performance, recovery and coverage

**Database contribution:** [sql/01_roles.sql](sql/01_roles.sql), [sql/02_monthly_view.sql](sql/02_monthly_view.sql), [python/coverage.py](python/coverage.py)

**Test:** [tests/05_test_permissions.sql](tests/05_test_permissions.sql)

Run from the project folder, after `sql/schema.sql`, `sql/reports.sql` and `sql/01_roles.sql`:

    psql -U postgres -d market_price_monitor -f tests/05_test_permissions.sql

Expected output: seven PASS lines.

## Eba: Data import, Python CLI, and Report 1

**Database contribution:** [sql/report1_price_history.sql](sql/report1_price_history.sql)
- Recursive-CTE function `price_history(...)` showing every calendar month in the selected range, keeping missing months as `NULL` (`status = 'missing'`) rather than `0`.

**Application & import:**
- [python/db.py](python/db.py): PostgreSQL connection helper loading `.env` / `PG*` environment variables (`psycopg`).
- [python/import_data.py](python/import_data.py): Verifies SHA-256 checksums against `data/Data_Source.txt`, converts blank optional fields to `NULL`, rejects invalid/duplicate rows into `import_reject`, performs idempotent imports (`ON CONFLICT DO NOTHING`) that preserve existing `observation_id`s and review history, and refreshes `mv_monthly_series_summary` via `refresh_monthly_summary()`.
- [python/cli.py](python/cli.py): Interactive CLI using bound parameters only for Reports 1–4 (integrating Fenet's [python/coverage.py](python/coverage.py) for selected-region coverage), the Group 6 rolling 3-month average, observation tracing, and the review queue.

**Tests:** [tests/test_report1.sql](tests/test_report1.sql) and [tests/test_import_and_cli.py](tests/test_import_and_cli.py)

**Report section:** [docs/eba_report.md](docs/eba_report.md)

Run from the project folder (after creating the database and copying `.env.example` to `.env` or exporting `PG*` vars):

    psql -d market_price_monitor -v ON_ERROR_STOP=1 -f sql/schema.sql -f sql/report1_price_history.sql -f sql/reports.sql
    psql -d market_price_monitor -v ON_ERROR_STOP=1 -f tests/test_report1.sql
    python3 python/import_data.py
    python3 -m unittest tests/test_import_and_cli.py -v
    python3 python/cli.py

## External libraries, dataset, and sources

- **Python libraries:** `psycopg` (PostgreSQL adapter for Python) and Python standard library modules.
- **Dataset:** World Food Programme (WFP) Price Database — Ethiopia Food Prices (`wfp_food_prices_eth.csv`, `wfp_markets_eth.csv`), distributed via HDX (`https://data.humdata.org/dataset/wfp-food-prices-for-ethiopia`) under CC BY 3.0 IGO (`https://creativecommons.org/licenses/by/3.0/igo/legalcode`). Course snapshot checksums are recorded in [data/Data_Source.txt](data/Data_Source.txt).
