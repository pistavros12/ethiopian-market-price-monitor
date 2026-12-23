"""Repeatable CSV importer for WFP Ethiopia markets and food price observations.

Owner: Eba
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
import hashlib
from pathlib import Path
import sys

import psycopg

from db import PROJECT_ROOT, get_connection


DEFAULT_DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_DATA_SOURCE = DEFAULT_DATA_DIR / "Data_Source.txt"
DEFAULT_MARKETS_CSV = DEFAULT_DATA_DIR / "wfp_markets_eth.csv"
DEFAULT_PRICES_CSV = DEFAULT_DATA_DIR / "wfp_food_prices_eth.csv"

MARKET_HEADERS = [
    "market_id",
    "market",
    "countryiso3",
    "admin1",
    "admin2",
    "latitude",
    "longitude",
]

PRICE_HEADERS = [
    "date",
    "admin1",
    "admin2",
    "market",
    "market_id",
    "latitude",
    "longitude",
    "category",
    "commodity",
    "commodity_id",
    "unit",
    "priceflag",
    "pricetype",
    "currency",
    "price",
    "usdprice",
]


@dataclass
class RejectRecord:
    line_number: int
    raw_row: str
    reason: str


@dataclass
class ImportSummary:
    import_run_id: int
    source_file: str
    sha256: str
    checksum_verified: bool
    rows_read: int
    rows_loaded: int
    rows_skipped: int
    rows_rejected: int
    rejects: list[RejectRecord]


def empty_to_none(value: str | None) -> str | None:
    """Convert blank optional CSV fields to None (SQL NULL)."""
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned if cleaned != "" else None


def compute_sha256(file_path: Path) -> str:
    """Return the lowercase SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        while True:
            chunk = handle.read(65536)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def parse_expected_checksums(data_source_path: Path) -> dict[str, str]:
    """Extract expected CSV filename -> SHA-256 mappings from Data_Source.txt."""
    if not data_source_path.is_file():
        raise FileNotFoundError(f"Checksum file not found: {data_source_path}")

    checksums: dict[str, str] = {}
    current_file: str | None = None
    for raw_line in data_source_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line.endswith(".csv"):
            current_file = Path(line).name
        elif line.startswith("SHA-256:") and current_file:
            checksum = line.split(":", 1)[1].strip().lower()
            checksums[current_file] = checksum
            current_file = None
    return checksums


def verify_file_checksum(file_path: Path, expected_checksums: dict[str, str]) -> tuple[str, bool]:
    """Compute SHA-256 for file_path and compare against Data_Source.txt."""
    actual = compute_sha256(file_path)
    expected = expected_checksums.get(file_path.name)
    if expected is None:
        raise ValueError(f"No SHA-256 entry found for {file_path.name} in Data_Source.txt")
    return actual, (actual == expected)


def parse_decimal(value: str, field_name: str, max_abs: Decimal) -> Decimal:
    """Parse a finite Decimal within a PostgreSQL numeric precision limit."""
    try:
        num = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"invalid {field_name}: {value!r}") from exc
    if not num.is_finite():
        raise ValueError(f"non-finite {field_name}: {value!r}")
    if abs(num) >= max_abs:
        raise ValueError(f"{field_name} out of numeric range: {value!r}")
    return num


def _read_csv_header_and_lines(file_path: Path, expected_headers: list[str]):
    """Yield (line_number, raw_line, parsed_values_or_error) for each data row."""
    with file_path.open("r", encoding="utf-8-sig", newline="") as handle:
        header_line = handle.readline()
        if not header_line:
            raise ValueError(f"CSV file is empty: {file_path}")
        headers = next(csv.reader([header_line.rstrip("\r\n")]))
        if headers != expected_headers:
            raise ValueError(
                f"Unexpected CSV header in {file_path.name}: {headers} != {expected_headers}"
            )
        for line_number, raw_line in enumerate(handle, start=2):
            stripped = raw_line.rstrip("\r\n")
            if stripped == "":
                continue
            yield line_number, stripped


def _insert_rejects(cur: psycopg.Cursor, run_id: int, rejects: list[RejectRecord]) -> None:
    """Store rejected rows and reasons in import_reject."""
    if not rejects:
        return
    cur.executemany(
        """
        INSERT INTO import_reject (import_run_id, line_number, raw_row, reason)
        VALUES (%s, %s, %s, %s)
        """,
        [(run_id, r.line_number, r.raw_row, r.reason) for r in rejects],
    )


def _refresh_monthly_summary_if_present(cur: psycopg.Cursor) -> bool:
    """Refresh mv_monthly_series_summary via refresh_monthly_summary() or directly."""
    cur.execute(
        """
        SELECT 1
        FROM pg_proc p
        JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname = current_schema()
          AND p.proname = 'refresh_monthly_summary'
        """
    )
    if cur.fetchone():
        cur.execute("SELECT refresh_monthly_summary()")
        return True

    cur.execute(
        """
        SELECT 1
        FROM pg_matviews
        WHERE schemaname = current_schema()
          AND matviewname = 'mv_monthly_series_summary'
        """
    )
    if cur.fetchone():
        cur.execute("REFRESH MATERIALIZED VIEW mv_monthly_series_summary")
        return True
    return False


def import_markets(
    conn: psycopg.Connection,
    markets_csv: Path,
    data_source_path: Path | None = DEFAULT_DATA_SOURCE,
    verify_checksum: bool = True,
) -> ImportSummary:
    """Import markets from CSV into the market table, logging run and rejects."""
    if not markets_csv.is_file():
        raise FileNotFoundError(f"Markets CSV not found: {markets_csv}")

    if verify_checksum:
        if data_source_path is None:
            raise ValueError("data_source_path is required when verify_checksum is True")
        expected = parse_expected_checksums(data_source_path)
        sha256, matched = verify_file_checksum(markets_csv, expected)
        if not matched:
            raise ValueError(
                f"SHA-256 mismatch for {markets_csv.name}: got {sha256}, "
                f"expected {expected[markets_csv.name]}"
            )
    else:
        sha256 = compute_sha256(markets_csv)

    rows_read = 0
    valid_rows: list[tuple[object, ...]] = []
    rejects: list[RejectRecord] = []
    seen_market_ids: dict[int, int] = {}

    for line_number, raw_line in _read_csv_header_and_lines(markets_csv, MARKET_HEADERS):
        rows_read += 1
        try:
            fields = next(csv.reader([raw_line]))
        except csv.Error as exc:
            rejects.append(RejectRecord(line_number, raw_line, f"malformed CSV row: {exc}"))
            continue

        if len(fields) != len(MARKET_HEADERS):
            rejects.append(
                RejectRecord(
                    line_number,
                    raw_line,
                    f"expected {len(MARKET_HEADERS)} columns, found {len(fields)}",
                )
            )
            continue

        row = dict(zip(MARKET_HEADERS, fields))
        try:
            market_id = int(row["market_id"].strip())
        except ValueError:
            rejects.append(
                RejectRecord(line_number, raw_line, f"invalid market_id: {row['market_id']!r}")
            )
            continue

        if market_id in seen_market_ids:
            rejects.append(
                RejectRecord(
                    line_number,
                    raw_line,
                    f"duplicate market_id {market_id} in file (first seen at line {seen_market_ids[market_id]})",
                )
            )
            continue

        market_name = empty_to_none(row["market"])
        if market_name is None:
            rejects.append(RejectRecord(line_number, raw_line, "missing required market name"))
            continue

        countryiso3 = empty_to_none(row["countryiso3"])
        if countryiso3 is None or len(countryiso3) != 3:
            rejects.append(
                RejectRecord(
                    line_number,
                    raw_line,
                    f"countryiso3 must be 3 characters: {row['countryiso3']!r}",
                )
            )
            continue

        admin1 = empty_to_none(row["admin1"])
        admin2 = empty_to_none(row["admin2"])
        lat_raw = empty_to_none(row["latitude"])
        lon_raw = empty_to_none(row["longitude"])

        try:
            latitude = None
            if lat_raw is not None:
                latitude = parse_decimal(lat_raw, "latitude", Decimal("10000"))
                if latitude < Decimal("-90") or latitude > Decimal("90"):
                    raise ValueError(f"latitude out of range [-90, 90]: {latitude}")

            longitude = None
            if lon_raw is not None:
                longitude = parse_decimal(lon_raw, "longitude", Decimal("10000"))
                if longitude < Decimal("-180") or longitude > Decimal("180"):
                    raise ValueError(f"longitude out of range [-180, 180]: {longitude}")
        except ValueError as exc:
            rejects.append(RejectRecord(line_number, raw_line, str(exc)))
            continue

        seen_market_ids[market_id] = line_number
        valid_rows.append((market_id, market_name, countryiso3, admin1, admin2, latitude, longitude))

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO import_run (source_file, sha256)
            VALUES (%s, %s)
            RETURNING import_run_id
            """,
            (markets_csv.name, sha256),
        )
        run_id = cur.fetchone()[0]

        cur.execute(
            """
            CREATE TEMP TABLE stage_market (
                market_id    integer,
                market_name  text,
                countryiso3  char(3),
                admin1       text,
                admin2       text,
                latitude     numeric(9,5),
                longitude    numeric(9,5)
            ) ON COMMIT DROP
            """
        )

        if valid_rows:
            with cur.copy(
                """
                COPY stage_market (
                    market_id, market_name, countryiso3, admin1, admin2, latitude, longitude
                ) FROM STDIN
                """
            ) as copy:
                for item in valid_rows:
                    copy.write_row(item)

        cur.execute(
            """
            WITH ins AS (
                INSERT INTO market (
                    market_id, market_name, countryiso3, admin1, admin2, latitude, longitude
                )
                SELECT market_id, market_name, countryiso3, admin1, admin2, latitude, longitude
                FROM stage_market
                ON CONFLICT (market_id) DO NOTHING
                RETURNING market_id
            )
            SELECT count(*) FROM ins
            """
        )
        rows_loaded = cur.fetchone()[0]
        rows_skipped = len(valid_rows) - rows_loaded
        rows_rejected = len(rejects)

        _insert_rejects(cur, run_id, rejects)

        cur.execute(
            """
            UPDATE import_run
            SET finished_at   = now(),
                rows_read     = %s,
                rows_loaded   = %s,
                rows_skipped  = %s,
                rows_rejected = %s
            WHERE import_run_id = %s
            """,
            (rows_read, rows_loaded, rows_skipped, rows_rejected, run_id),
        )

    conn.commit()
    return ImportSummary(
        import_run_id=run_id,
        source_file=markets_csv.name,
        sha256=sha256,
        checksum_verified=verify_checksum,
        rows_read=rows_read,
        rows_loaded=rows_loaded,
        rows_skipped=rows_skipped,
        rows_rejected=rows_rejected,
        rejects=rejects,
    )


def import_prices(
    conn: psycopg.Connection,
    prices_csv: Path,
    data_source_path: Path | None = DEFAULT_DATA_SOURCE,
    verify_checksum: bool = True,
) -> ImportSummary:
    """Import price observations from CSV idempotently, logging rejects."""
    if not prices_csv.is_file():
        raise FileNotFoundError(f"Prices CSV not found: {prices_csv}")

    if verify_checksum:
        if data_source_path is None:
            raise ValueError("data_source_path is required when verify_checksum is True")
        expected = parse_expected_checksums(data_source_path)
        sha256, matched = verify_file_checksum(prices_csv, expected)
        if not matched:
            raise ValueError(
                f"SHA-256 mismatch for {prices_csv.name}: got {sha256}, "
                f"expected {expected[prices_csv.name]}"
            )
    else:
        sha256 = compute_sha256(prices_csv)

    with conn.cursor() as cur:
        cur.execute("SELECT market_id FROM market")
        known_market_ids = {row[0] for row in cur.fetchall()}

    rows_read = 0
    valid_rows: list[tuple[object, ...]] = []
    commodities: dict[int, tuple[str, str | None]] = {}
    rejects: list[RejectRecord] = []
    seen_keys: dict[tuple[object, ...], int] = {}

    for line_number, raw_line in _read_csv_header_and_lines(prices_csv, PRICE_HEADERS):
        rows_read += 1
        try:
            fields = next(csv.reader([raw_line]))
        except csv.Error as exc:
            rejects.append(RejectRecord(line_number, raw_line, f"malformed CSV row: {exc}"))
            continue

        if len(fields) != len(PRICE_HEADERS):
            rejects.append(
                RejectRecord(
                    line_number,
                    raw_line,
                    f"expected {len(PRICE_HEADERS)} columns, found {len(fields)}",
                )
            )
            continue

        row = dict(zip(PRICE_HEADERS, fields))

        date_raw = empty_to_none(row["date"])
        if date_raw is None:
            rejects.append(RejectRecord(line_number, raw_line, "missing required date"))
            continue
        try:
            obs_date = date.fromisoformat(date_raw)
        except ValueError:
            rejects.append(RejectRecord(line_number, raw_line, f"invalid date: {date_raw!r}"))
            continue

        try:
            market_id = int(row["market_id"].strip())
        except ValueError:
            rejects.append(
                RejectRecord(line_number, raw_line, f"invalid market_id: {row['market_id']!r}")
            )
            continue

        if market_id not in known_market_ids:
            rejects.append(
                RejectRecord(
                    line_number,
                    raw_line,
                    f"unknown market_id {market_id} (not present in market table)",
                )
            )
            continue

        try:
            commodity_id = int(row["commodity_id"].strip())
        except ValueError:
            rejects.append(
                RejectRecord(
                    line_number, raw_line, f"invalid commodity_id: {row['commodity_id']!r}"
                )
            )
            continue

        commodity_name = empty_to_none(row["commodity"])
        if commodity_name is None:
            rejects.append(RejectRecord(line_number, raw_line, "missing required commodity name"))
            continue
        category = empty_to_none(row["category"])

        unit = empty_to_none(row["unit"])
        priceflag = empty_to_none(row["priceflag"])
        pricetype = empty_to_none(row["pricetype"])
        currency = empty_to_none(row["currency"])

        if unit is None or priceflag is None or pricetype is None or currency is None:
            rejects.append(
                RejectRecord(
                    line_number,
                    raw_line,
                    "missing required series field (unit, priceflag, pricetype, or currency)",
                )
            )
            continue

        if len(currency) != 3:
            rejects.append(
                RejectRecord(
                    line_number,
                    raw_line,
                    f"currency must be 3 characters: {currency!r}",
                )
            )
            continue

        price_raw = empty_to_none(row["price"])
        if price_raw is None:
            rejects.append(RejectRecord(line_number, raw_line, "missing required price"))
            continue
        try:
            price = parse_decimal(price_raw, "price", Decimal("1000000000000"))
            if price < Decimal("0"):
                raise ValueError(f"negative price is not allowed: {price}")
        except ValueError as exc:
            rejects.append(RejectRecord(line_number, raw_line, str(exc)))
            continue

        usdprice_raw = empty_to_none(row["usdprice"])
        try:
            usdprice = None
            if usdprice_raw is not None:
                usdprice = parse_decimal(usdprice_raw, "usdprice", Decimal("10000000000"))
        except ValueError as exc:
            rejects.append(RejectRecord(line_number, raw_line, str(exc)))
            continue

        natural_key = (obs_date, market_id, commodity_id, unit, priceflag, pricetype, currency)
        if natural_key in seen_keys:
            rejects.append(
                RejectRecord(
                    line_number,
                    raw_line,
                    f"duplicate observation key in file (first seen at line {seen_keys[natural_key]})",
                )
            )
            continue

        seen_keys[natural_key] = line_number
        commodities.setdefault(commodity_id, (commodity_name, category))
        valid_rows.append(
            (
                obs_date,
                market_id,
                commodity_id,
                unit,
                priceflag,
                pricetype,
                currency,
                price,
                usdprice,
            )
        )

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO import_run (source_file, sha256)
            VALUES (%s, %s)
            RETURNING import_run_id
            """,
            (prices_csv.name, sha256),
        )
        run_id = cur.fetchone()[0]

        if commodities:
            cur.execute(
                """
                CREATE TEMP TABLE stage_commodity (
                    commodity_id    integer,
                    commodity_name  text,
                    category        text
                ) ON COMMIT DROP
                """
            )
            with cur.copy(
                "COPY stage_commodity (commodity_id, commodity_name, category) FROM STDIN"
            ) as copy:
                for cid, (cname, ccat) in commodities.items():
                    copy.write_row((cid, cname, ccat))

            cur.execute(
                """
                INSERT INTO commodity (commodity_id, commodity_name, category)
                SELECT commodity_id, commodity_name, category
                FROM stage_commodity
                ON CONFLICT (commodity_id) DO NOTHING
                """
            )

        cur.execute(
            """
            CREATE TEMP TABLE stage_price_observation (
                obs_date      date,
                market_id     integer,
                commodity_id  integer,
                unit          text,
                priceflag     text,
                pricetype     text,
                currency      char(3),
                price         numeric(14,2),
                usdprice      numeric(14,4)
            ) ON COMMIT DROP
            """
        )

        if valid_rows:
            with cur.copy(
                """
                COPY stage_price_observation (
                    obs_date, market_id, commodity_id, unit, priceflag,
                    pricetype, currency, price, usdprice
                ) FROM STDIN
                """
            ) as copy:
                for item in valid_rows:
                    copy.write_row(item)

        cur.execute(
            """
            WITH ins AS (
                INSERT INTO price_observation (
                    obs_date, market_id, commodity_id, unit, priceflag,
                    pricetype, currency, price, usdprice, import_run_id, is_test
                )
                SELECT obs_date, market_id, commodity_id, unit, priceflag,
                       pricetype, currency, price, usdprice, %s, false
                FROM stage_price_observation
                ON CONFLICT (obs_date, market_id, commodity_id, unit, priceflag, pricetype, currency)
                DO NOTHING
                RETURNING observation_id
            )
            SELECT count(*) FROM ins
            """,
            (run_id,),
        )
        rows_loaded = cur.fetchone()[0]
        rows_skipped = len(valid_rows) - rows_loaded
        rows_rejected = len(rejects)

        _insert_rejects(cur, run_id, rejects)

        cur.execute(
            """
            UPDATE import_run
            SET finished_at   = now(),
                rows_read     = %s,
                rows_loaded   = %s,
                rows_skipped  = %s,
                rows_rejected = %s
            WHERE import_run_id = %s
            """,
            (rows_read, rows_loaded, rows_skipped, rows_rejected, run_id),
        )

        _refresh_monthly_summary_if_present(cur)

    conn.commit()
    return ImportSummary(
        import_run_id=run_id,
        source_file=prices_csv.name,
        sha256=sha256,
        checksum_verified=verify_checksum,
        rows_read=rows_read,
        rows_loaded=rows_loaded,
        rows_skipped=rows_skipped,
        rows_rejected=rows_rejected,
        rejects=rejects,
    )


def print_summary(summary: ImportSummary) -> None:
    """Print a concise report of an import run and any rejected rows."""
    status = "VERIFIED" if summary.checksum_verified else "UNVERIFIED (test mode)"
    print(f"\nImport run #{summary.import_run_id}: {summary.source_file}")
    print(f"  SHA-256 : {summary.sha256} [{status}]")
    print(
        f"  Counts  : read={summary.rows_read}, loaded={summary.rows_loaded}, "
        f"skipped={summary.rows_skipped}, rejected={summary.rows_rejected}"
    )
    if summary.rejects:
        print("  Rejected rows:")
        for rej in summary.rejects[:20]:
            print(f"    line {rej.line_number}: {rej.reason}")
        if len(summary.rejects) > 20:
            print(f"    ... and {len(summary.rejects) - 20} more (see import_reject table)")


def run_full_import(
    conn: psycopg.Connection,
    markets_csv: Path = DEFAULT_MARKETS_CSV,
    prices_csv: Path = DEFAULT_PRICES_CSV,
    data_source_path: Path = DEFAULT_DATA_SOURCE,
    verify_checksum: bool = True,
) -> tuple[ImportSummary, ImportSummary]:
    """Verify checksums against Data_Source.txt and import both CSV files."""
    market_summary = import_markets(
        conn,
        markets_csv=markets_csv,
        data_source_path=data_source_path,
        verify_checksum=verify_checksum,
    )
    price_summary = import_prices(
        conn,
        prices_csv=prices_csv,
        data_source_path=data_source_path,
        verify_checksum=verify_checksum,
    )
    return market_summary, price_summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify SHA-256 checksums and import WFP market/price CSV files."
    )
    parser.add_argument("--markets", type=Path, default=DEFAULT_MARKETS_CSV)
    parser.add_argument("--prices", type=Path, default=DEFAULT_PRICES_CSV)
    parser.add_argument("--data-source", type=Path, default=DEFAULT_DATA_SOURCE)
    parser.add_argument(
        "--skip-checksum-verify",
        action="store_true",
        help="Skip SHA-256 verification against Data_Source.txt (for synthetic test CSVs).",
    )
    args = parser.parse_args(argv)

    try:
        with get_connection() as conn:
            m_sum, p_sum = run_full_import(
                conn,
                markets_csv=args.markets,
                prices_csv=args.prices,
                data_source_path=args.data_source,
                verify_checksum=not args.skip_checksum_verify,
            )
    except Exception as exc:
        print(f"Import failed: {exc}", file=sys.stderr)
        return 1

    print_summary(m_sum)
    print_summary(p_sum)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
