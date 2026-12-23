# Ethiopian Market Price Monitor

CS2030 Database Systems, Fall 2026 -AI Department (Section A, Group 6)

A PostgreSQL database with a Python command line application. It helps an analyst
check World Food Programme (WFP) food prices in Ethiopian markets before a monthly
price comparison is published: which prices changed, which markets have missing
data, and which observations still need a review decision.

Team: Ribka , Eba, Rebira, Bereket, Fenet.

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

- PostgreSQL 16 or newer (the current release is PostgreSQL 19). The project needs
  `psql`, `pg_dump` and `pg_restore`, and a server where you can create roles and
  a second database.
- Python 3.10 or newer
- psycopg 3.3.x (current release 3.3.10): `pip install "psycopg[binary]"`
- Graphviz is only needed to redraw the ER diagram (optional)

## How to run from an empty database

1. Create the database:

       createdb market_price_monitor

2. Create the tables:

       psql -d market_price_monitor -f sql/schema.sql

   Warning: schema.sql starts with DROP TABLE lines. Run it only on an empty or
   test database, because it deletes existing data.

3. Copy the two course CSV files into the data/ folder. They are not stored in
   this repository. Their SHA-256 checksums are in Data_Source.txt and the import
   checks them.

   - data/wfp_food_prices_eth.csv
   - data/wfp_markets_eth.csv

4. Put the database settings in a file named .env in the project folder. It is
   ignored by Git and must never be committed. The application uses the standard
   PostgreSQL variables:

       PGHOST=localhost
       PGPORT=5432
       PGDATABASE=market_price_monitor
       PGUSER=your_user
       PGPASSWORD=your_password

5. Run the import (loads markets, commodities and prices, then refreshes the
   materialized view):

       python python/import_data.py

6. Create the reports, the review workflow and the permissions:

       psql -d market_price_monitor -f sql/reports.sql
       psql -d market_price_monitor -f sql/review_workflow.sql
       psql -d market_price_monitor -f sql/permissions.sql

7. Start the command line application:

       python python/main.py

## What each part does

### Database design and constraints (Ribka)
- sql/schema.sql: seven tables (market, commodity, import_run, import_reject,
  price_observation, review_case, review_audit) with primary keys, foreign keys,
  NOT NULL, UNIQUE and CHECK constraints. One row of price_observation is one
  recorded price for one market, commodity, unit, price type, currency, flag and date.
- A partial unique index allows only one open review case per observation.
- docs/ERD.png: ER diagram with cardinalities and participation constraints.
- docs/normalization.md: functional dependencies, attribute closures, candidate
  key, normal form, lossless decomposition and dependency preservation.
- docs/decisions.md: the rules the whole group agreed on.

### Import and command line application (Eba)
- Reads both CSV files and checks their SHA-256 checksums.
- Keeps source IDs, names, units and price flags. Blank optional fields are stored as NULL.
- Rows that cannot be loaded go to import_reject with a reason. Every import writes
  a summary row to import_run with the loaded, skipped and rejected counts.
- A second import of the same snapshot keeps existing observations and review
  history (existing rows are skipped, not replaced).
- Command line menu: runs the reports, shows the months and markets behind a result,
  and opens the review queue. All user input is passed as bound parameters.
- Report 1, price history: a recursive common table expression generates every
  calendar month, including months with a missing price.

### Reports and group rule (Rebira)
- sql/reports.sql: market comparison, changes to review and the group rule.
- The view v_monthly_price gives one price per market and month and keeps the
  source observation IDs, so every result can be traced to its observations.
  If a month has several observations they are averaged.
- Market comparison: Kobo minus Robe for each matched month, excluded months with
  EXCEPT, and the number of matched months.
- Changes to review: LAG over consecutive calendar months, with both months, both
  prices and the change.
- Every report states that it uses priceflag = 'actual' and leaves out test rows.
- docs: relational algebra for the market comparison.

### Review workflow, audit and transactions (Bereket)
- A reviewer opens a case on an observation with a reason and a priority (normal or high).
- A second filing for the same observation returns the existing open case.
- The queue lists open cases with high priority first and, within a priority,
  the oldest case first.
- A case is resolved with Keep, Follow up or Insufficient evidence and a reason.
- A trigger writes an audit record (reviewer and time) in the same transaction as
  the resolution, so a resolution made outside the application is audited too.
- Tests: two concurrent attempts to resolve one case (one commit, one audit
  record), and a forced failure after a write that is rolled back.
- Review actions never change source prices.

### Roles, coverage, performance and recovery (Fenet)
- Report 4, coverage: distinct months with a qualifying price for each market,
  including markets with zero months, and counts per flag when more than one flag
  is selected.
- Materialized view mv_monthly_series_summary, refreshed after each import.
- Roles: analyst_role (reads reports and case status), reviewer_role (reads the
  queue, files and resolves cases, cannot change source prices or audit records)
  and importer_role (import privileges only). Passwords are kept outside the repository.
- EXPLAIN ANALYZE for one report query before and after an index, with fixed data
  and parameters and identical results.
- Backup with pg_dump, restore with pg_restore into a second database, and a
  comparison of row counts and the review history query.

## Folders

- sql/      schema, reports, review workflow, permissions, indexes
- python/   import and command line application
- tests/    test scripts and their saved outputs
- docs/     ER diagram, normalization, design decisions, report
- data/     place the course CSV files here (not committed)

## Tests

Run a test script against a test database, for example:

    psql -d market_price_monitor -f tests/test_constraints.sql
    psql -d market_price_monitor -f tests/test_reports.sql

The saved outputs are in tests/. Test rows have is_test = true, so they stay
distinguishable from source observations, and the reports leave them out.

## Team and contributions

| Member  | Database contribution                                      | Test                                  |
|---------|------------------------------------------------------------|---------------------------------------|
| Ribka   | Schema, constraints, ER diagram, keys and normalization    | tests/test_constraints.sql            |
| Eba     | Repeatable import, rejected rows, price history report, CLI | import tests (duplicate, invalid, re-import) |
| Rebira  | Market comparison, changes to review, group rule, view      | tests/test_reports.sql                |
| Bereket | Review cases, queue, audit trigger, transactions            | concurrency and rollback tests        |
| Fenet   | Roles and permissions, coverage report, materialized view, index plan comparison, backup and restore | permission, plan comparison and restore tests |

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
