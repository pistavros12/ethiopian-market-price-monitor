# Eba — Data Import, Python CLI, and Report 1

**Author:** Eba (`eba/import-and-cli`)  
**Files:** `sql/report1_price_history.sql`, `python/db.py`, `python/import_data.py`, `python/queries.py`, `python/cli.py`, `tests/test_report1.sql`, `tests/test_import_and_cli.py`

## 1. Design Choices

### Repeatable CSV Import (`python/import_data.py`)
Before touching the database, the importer computes SHA-256 digests for `wfp_markets_eth.csv` and `wfp_food_prices_eth.csv` and verifies them against `data/Data_Source.txt`. Every execution creates an `import_run` record with timestamps, checksum, and counts (`rows_read`, `rows_loaded`, `rows_skipped`, `rows_rejected`). Blank optional fields (`admin1`, `admin2`, `latitude`, `longitude`, `category`, `usdprice`) are converted to SQL `NULL` so absent values are never coerced to zero or empty strings.

Each CSV row is validated in Python for column count, ISO date format, numeric range (`price >= 0`), valid `market_id`, and intra-file duplicate natural keys. Invalid rows and in-file duplicates are written to `import_reject` with their line number, raw text, and reason instead of aborting the whole load. Valid rows stage into temporary tables via `COPY` and insert using `ON CONFLICT DO NOTHING` on the agreed natural key (`uq_observation`). Re-importing the same snapshot skips already-loaded rows (`rows_skipped`) while leaving existing `observation_id`s, `review_case` records, and `review_audit` history untouched, and refreshes `mv_monthly_series_summary` via `refresh_monthly_summary()` when present (falling back to a direct refresh in standalone schemas).

### Report 1 & Parameterized CLI (`sql/report1_price_history.sql`, `python/cli.py`)
Report 1 (`price_history`) uses a `WITH RECURSIVE` CTE (`calendar_months`) to generate every calendar month in the selected range and `LEFT JOIN`s qualifying `price_observation` rows (`is_test = false`), returning `NULL` (`status = 'missing'`) for months without data. The interactive CLI runs through `psycopg` using bound `%s` parameters (with explicit casts such as `%s::numeric` and `%s::bigint[]`) and never constructs SQL strings from user input. Credentials stay outside git in `.env` or environment variables (documented in `.env.example`). Every report displays the included `priceflag`, supports tracing results back to source `observation_id`s, and connects to the review queue (ordered `high` priority first, then oldest first).

## 2. Verification and Test Results

Checking the course snapshot confirmed `Teff (white)` has `commodity_id = 767`, all `market_id`s in the price file exist in the market directory (`0` missing), and the price file contains `0` blank, `0` zero, and `0` negative prices.

| Check | Result |
| --- | --- |
| Snapshot SHA-256 verification | Both CSVs matched `data/Data_Source.txt` (`327` markets, `66,125` price rows) |
| 1st full import (`import_data.py`) | Loaded `327` markets (`96` commodities) and `66,125` observations (`0` rejected); market `3060` (`Bichena`) stored `NULL` optional fields |
| 2nd full import (idempotency) | Loaded `0`, skipped `327` markets and `66,125` observations (`0` rejected) |
| `tests/test_report1.sql` | Passed (`All Report 1 tests passed`) — verified missing months return `NULL`/`missing`, while `'aggregate'` and `is_test = true` rows are excluded |
| `tests/test_import_and_cli.py` | `4/4` tests passed (`0.963s`) — verified checksum failure handling, `NULL` optional fields, intra-file duplicate and invalid row logging in `import_reject`, review history preservation on re-import, queue ordering, SQL-injection safety, and CLI execution across Reports 1–4 (including `python/coverage.py`) |
| Role integration (`01_roles.sql`, `02_monthly_view.sql`) | Verified `importer_user` runs `import_data.py` and refreshes `mv_monthly_series_summary` (`66,125` rows); `analyst_user` runs Reports 1–4 and is denied writes; `reviewer_user` opens and resolves cases |

## 3. Data Ethics

Reliable food-price analysis depends on accurate provenance at ingestion time. Converting empty CSV fields to `NULL` rather than `0` prevents missing reports from looking like zero prices or artificial price crashes. Preserving source `priceflag` values (`actual`, `aggregate`, `actual,aggregate`) and separating test records with `is_test = true` ensures analysts and food-security decision-makers do not base comparisons on synthetic test rows or mixed reporting types. Logging bad rows in `import_reject` keeps data cleaning transparent and auditable, while bound query parameters protect database integrity against accidental or malicious input.

## 4. Libraries, Dataset, and Sources

- **Python libraries:** `psycopg` (PostgreSQL adapter for Python) and Python standard library modules (`argparse`, `csv`, `dataclasses`, `datetime`, `decimal`, `hashlib`, `io`, `os`, `pathlib`, `sys`, `tempfile`, `unittest`).
- **Dataset:** World Food Programme (WFP) Price Database — Ethiopia Food Prices (`wfp_food_prices_eth.csv`, `wfp_markets_eth.csv`), Humanitarian Data Exchange (HDX): <https://data.humdata.org/dataset/wfp-food-prices-for-ethiopia>, licensed under CC BY 3.0 IGO (<https://creativecommons.org/licenses/by/3.0/igo/legalcode>), with course snapshot checksums in `data/Data_Source.txt`.
