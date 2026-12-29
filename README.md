# Ethiopian Market Price Monitor

CS2030 Database Systems, Fall 2026 - Group 44 (Section A, Group 6)

A PostgreSQL database with a Python command line application. It helps an analyst
check World Food Programme (WFP) food prices in Ethiopian markets before a monthly
price comparison is published: which prices changed, which markets have missing
data, and which observations still need a review decision.

Team: Ribka (lead), Eba, Rebira, Bereket, Fenet.

## Assigned series and rule

- Commodity: Teff (white), commodity_id 767, unit 100 KG
- Markets: Kobo (market_id 475) and Robe (market_id 483). Markets are always
  selected by ID, never by name, because another market is called "Kobo (Meta)".
- Retail prices in ETB, January to December 2025, priceflag = 'actual' only
- Group rule: for each market, the average price of the current month and the two
  preceding calendar months. It is reported only when all three prices exist.
  A missing month is never skipped or filled in, so January and February 2025
  never get an average.
- Large change (Report 3): an absolute change of 8.5 percent or more compared with
  the immediately preceding calendar month. Months are never compared across a
  missing month. See docs/decisions.md.

## Requirements

- PostgreSQL 16 or newer, with psql, pg_dump and pg_restore, and a server where you
  can create roles and a second database
- Python 3.10 or newer (tested with 3.14.10)
- psycopg 3 (tested with 3.3.11), installed from requirements.txt
- Graphviz is only needed to redraw the ER diagram (optional)

## How to run from an empty database

1. Create a Python environment and install the driver:

       python3 -m venv venv
       source venv/bin/activate
       pip install -r requirements.txt

2. Create the database:

       createdb market_price_monitor

3. Copy the two course CSV files into the data/ folder. They are not stored in
   this repository. Their SHA-256 checksums are in data/Data_Source.txt and the
   import checks them.

   - data/wfp_food_prices_eth.csv
   - data/wfp_markets_eth.csv

4. Create your settings file and edit it:

       cp .env.example .env

   .env is ignored by Git and must never be committed. Set PGDATABASE and PGUSER.
   Leave PGHOST out to connect through the local socket (with PGHOST=localhost some
   installations ask for a password that is not set).

5. Create the tables. Warning: schema.sql drops existing tables first, so run it
   only on an empty or test database:

       psql -d market_price_monitor -f sql/schema.sql

6. Import the data (checks checksums, loads markets, commodities and prices):

       python python/import_data.py

7. Create the reports, the review workflow, the roles and the monthly view.
   The order matters (the roles need the report view, and the monthly view needs the roles):

       psql -d market_price_monitor -f sql/reports.sql
       psql -d market_price_monitor -f sql/report1_price_history.sql
       psql -d market_price_monitor -f sql/workflow.sql
       psql -d market_price_monitor -v analyst_pw=CHOOSE -v reviewer_pw=CHOOSE -v importer_pw=CHOOSE -f sql/01_roles.sql
       psql -d market_price_monitor -f sql/02_monthly_view.sql

   Choose the three passwords yourself. They are never stored in the repository.

8. Start the application and press Enter to accept the default values
   (Teff (white), 100 KG, Kobo, 2025):

       python python/cli.py

## Demo path (report result to recorded decision)

1. Option 3 shows the large changes and the group rule. March 2025 at Kobo is 10438.00.
2. Option 5 traces that result to its source observations (47288, 48103, 48879).
3. Option 6 opens a review case with a reason and a priority, shows the existing case
   if a second one is filed on the same observation, lists the queue (high priority
   first, then oldest), and resolves a case as Keep, Follow up or Insufficient evidence.
4. The status and decision are shown afterwards. The audit record is written by a trigger.

## What each part does

### Database design and constraints (Ribka)
- sql/schema.sql: seven tables (market, commodity, import_run, import_reject,
  price_observation, review_case, review_audit) with primary keys, foreign keys,
  NOT NULL, UNIQUE and CHECK constraints. One row of price_observation is one
  recorded price for one market, commodity, unit, price type, currency, flag and date.
- docs/ERD.png: ER diagram with cardinalities and participation constraints.
- docs/normalization.md: functional dependencies, attribute closures, candidate
  key, normal form, lossless decomposition and dependency preservation.
- docs/decisions.md: the rules the whole group agreed on.

### Import, price history and command line application (Eba)
- python/import_data.py: reads both CSV files, verifies their SHA-256 checksums,
  keeps source IDs, names, units and flags, stores blank optional fields as NULL,
  writes rejected rows to import_reject with a reason, and writes a summary row
  to import_run. A second import skips existing rows and keeps review history.
- sql/report1_price_history.sql: Report 1, price history, with a recursive common
  table expression that generates every calendar month, including missing months.
- python/cli.py, python/queries.py, python/db.py: the command line application.
  All user input is passed as bound parameters.

### Reports and group rule (Rebira)
- sql/reports.sql: the view v_monthly_price (one price per market and month, with the
  source observation IDs) and the functions compare_markets, excluded_months
  (EXCEPT), large_changes (LAG) and three_month_average (the group rule).
- Every report states that it uses priceflag = 'actual' and leaves out test rows.

### Review workflow, audit and transactions (Bereket)
- sql/workflow.sql: the queue, the one-open-case rule, the trigger that checks a
  case before an update, and the trigger that writes the audit record (reviewer and
  time) in the same transaction, so a resolution made outside the application is
  audited too.
- Concurrency: two sessions resolve one case with SELECT ... FOR UPDATE at the
  default Read Committed level. The second session waits, then sees the case as
  resolved and its update is refused.

### Roles, coverage, performance and recovery (Fenet)
- sql/01_roles.sql: analyst_role (reads reports and case status), reviewer_role
  (reads the queue, files and resolves cases, cannot change source prices or audit
  records) and importer_role (import privileges only).
- sql/02_monthly_view.sql: materialized view mv_monthly_series_summary and the
  function that refreshes it after each import.
- python/coverage.py: Report 4, coverage per market, including markets with zero
  months and counts per price flag.
- sql/03_explain.sql: EXPLAIN ANALYZE before and after an index, same query and data.
- sql/04_backup_restore.sh: pg_dump, pg_restore into a second database, and a comparison.

## Folders

- sql/      schema, reports, review workflow, roles, monthly view, explain, backup
- python/   import and command line application
- tests/    test scripts and their saved outputs
- docs/     ER diagram, normalization, design decisions, report
- data/     place the course CSV files here (not committed)

## Tests

Test rows have is_test = true, so they stay distinguishable from source observations,
and the reports leave them out. Saved outputs are in tests/.

| Test | What it shows |
|---|---|
| tests/test_constraints.sql | six invalid inserts are rejected by constraints |
| tests/test_reports.sql | report results on made-up data (temporary schema, rolled back) |
| tests/test_edge_missing_month.sql | the group rule with a missing month |
| tests/test_report1.sql | price history shows missing months |
| tests/test_workflow.sql | open, resolve, audit, and a resolved case cannot change |
| tests/test_concurrency_setup.sql, tests/test_concurrency_run.sh | two sessions, one committed resolution, one resolution audit record |
| tests/test_rollback.sql | a failure after a write is rolled back (run after the concurrency setup) |
| tests/05_test_permissions.sql | forbidden actions of analyst, reviewer and importer are blocked |
| sql/03_explain.sql | plan before and after the index, identical results |
| sql/04_backup_restore.sh | restore into a second database matches |
| tests/test_import_and_cli.py | checksums, duplicate and invalid rows, NULL handling, second import, SQL injection (temporary schema) |

Examples:

    psql -d market_price_monitor -f tests/test_constraints.sql
    python tests/test_import_and_cli.py -v

## Team and contributions

| Member | Database contribution | Test |
|---|---|---|
| Ribka | Schema, constraints, ER diagram, keys and normalization | tests/test_constraints.sql |
| Eba | Repeatable import, rejected rows, price history report, command line application | tests/test_import_and_cli.py |
| Rebira | Market comparison, changes to review, group rule, monthly price view | tests/test_reports.sql |
| Bereket | Review cases, queue, audit trigger, transactions | tests/test_concurrency_run.sh and tests/test_rollback.sql |
| Fenet | Roles and permissions, coverage report, materialized view, index plan comparison, backup and restore | tests/05_test_permissions.sql and sql/04_backup_restore.sh |

## Data source and license

- Publisher: World Food Programme (WFP), WFP Price Database, through the
  Humanitarian Data Exchange (HDX)
- Catalog: https://data.humdata.org/dataset/wfp-food-prices-for-ethiopia
- License: Creative Commons Attribution 3.0 IGO (CC BY 3.0 IGO),
  https://creativecommons.org/licenses/by/3.0/igo/legalcode
- The course files are unmodified copies of the public CSV files retrieved on
  November 28, 2026. Results and derived tables in this project are our own
  analysis of that data and are identified as such. WFP is credited as the source.

## External libraries, datasets and sources

- WFP Ethiopia food prices and market directory (wfp_food_prices_eth.csv, wfp_markets_eth.csv)
- PostgreSQL
- Python
- psycopg 3 (PostgreSQL driver for Python)
- Graphviz (ER diagram, optional)
- Git and GitHub
