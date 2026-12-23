"""Verification tests for Eba's data import, Report 1, and CLI queries.

Owner: Eba
Runs against an isolated temporary PostgreSQL schema so existing data is untouched.
Run from project root:
    python3 -m unittest tests/test_import_and_cli.py -v
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "python"))

import cli  # noqa: E402
from db import get_connection  # noqa: E402
import import_data  # noqa: E402
import queries  # noqa: E402


TEST_SCHEMA = f"eba_test_{os.getpid()}"


class ImportAndCliTests(unittest.TestCase):
    """End-to-end database tests for checksums, import, Report 1, and CLI."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.conn = get_connection()
        with cls.conn.cursor() as cur:
            cur.execute(f"DROP SCHEMA IF EXISTS {TEST_SCHEMA} CASCADE")
            cur.execute(f"CREATE SCHEMA {TEST_SCHEMA}")
            cur.execute(f"SET search_path TO {TEST_SCHEMA}")
            for sql_file in (
                PROJECT_ROOT / "sql" / "schema.sql",
                PROJECT_ROOT / "sql" / "report1_price_history.sql",
                PROJECT_ROOT / "sql" / "reports.sql",
            ):
                cur.execute(sql_file.read_text(encoding="utf-8"))
        cls.conn.commit()

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            cls.conn.rollback()
            with cls.conn.cursor() as cur:
                cur.execute(f"DROP SCHEMA IF EXISTS {TEST_SCHEMA} CASCADE")
            cls.conn.commit()
        finally:
            cls.conn.close()

    def setUp(self) -> None:
        self.conn.rollback()
        with self.conn.cursor() as cur:
            cur.execute(f"SET search_path TO {TEST_SCHEMA}")
            cur.execute(
                """
                TRUNCATE TABLE review_audit, review_case, price_observation,
                               import_reject, import_run, commodity, market
                RESTART IDENTITY CASCADE
                """
            )
        self.conn.commit()

    def test_course_csv_checksums_match_data_source(self) -> None:
        """Both course CSV files match the SHA-256 values in Data_Source.txt."""
        data_source = import_data.DEFAULT_DATA_SOURCE
        markets_csv = import_data.DEFAULT_MARKETS_CSV
        prices_csv = import_data.DEFAULT_PRICES_CSV

        if not (data_source.is_file() and markets_csv.is_file() and prices_csv.is_file()):
            self.skipTest("Course CSV files not present in data/")

        expected = import_data.parse_expected_checksums(data_source)
        m_hash, m_ok = import_data.verify_file_checksum(markets_csv, expected)
        p_hash, p_ok = import_data.verify_file_checksum(prices_csv, expected)
        self.assertTrue(m_ok, f"Markets SHA-256 mismatch: {m_hash}")
        self.assertTrue(p_ok, f"Prices SHA-256 mismatch: {p_hash}")

        with tempfile.TemporaryDirectory() as tmpdir:
            bad_csv = Path(tmpdir) / "wfp_markets_eth.csv"
            bad_csv.write_text("market_id,market,countryiso3,admin1,admin2,latitude,longitude\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                import_data.import_markets(
                    self.conn,
                    markets_csv=bad_csv,
                    data_source_path=data_source,
                    verify_checksum=True,
                )

    def test_import_rejects_duplicate_and_invalid_and_stores_nulls(self) -> None:
        """Import stores empty optional fields as NULL and logs duplicate/invalid rows."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            markets_csv = tmp / "markets.csv"
            prices_csv = tmp / "prices.csv"

            markets_csv.write_text(
                "\n".join(
                    [
                        "market_id,market,countryiso3,admin1,admin2,latitude,longitude",
                        "475,Kobo,ETH,Amhara,N. WELLO,12.15,39.63",
                        "483,Robe,ETH,Oromia,BALE,7.13,40",
                        "3060,Bichena,ETH,,,,",
                        "bad_id,Broken,ETH,Amhara,Zone,10,40",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            prices_csv.write_text(
                "\n".join(
                    [
                        "date,admin1,admin2,market,market_id,latitude,longitude,category,commodity,commodity_id,unit,priceflag,pricetype,currency,price,usdprice",
                        "2025-01-15,Amhara,N. WELLO,Kobo,475,12.15,39.63,cereals and tubers,Teff (white),767,100 KG,actual,Retail,ETB,9768,",
                        "2025-03-15,Amhara,N. WELLO,Kobo,475,12.15,39.63,cereals and tubers,Teff (white),767,100 KG,actual,Retail,ETB,10864,83.67",
                        # duplicate row (same natural key as line 2)
                        "2025-01-15,Amhara,N. WELLO,Kobo,475,12.15,39.63,cereals and tubers,Teff (white),767,100 KG,actual,Retail,ETB,9999,80.00",
                        # invalid negative price
                        "2025-04-15,Amhara,N. WELLO,Kobo,475,12.15,39.63,cereals and tubers,Teff (white),767,100 KG,actual,Retail,ETB,-25.00,10.00",
                        # invalid unknown market_id
                        "2025-05-15,Amhara,N. WELLO,Ghost,99999,12.15,39.63,cereals and tubers,Teff (white),767,100 KG,actual,Retail,ETB,10000,75.00",
                        # invalid date
                        "2025-13-40,Amhara,N. WELLO,Kobo,475,12.15,39.63,cereals and tubers,Teff (white),767,100 KG,actual,Retail,ETB,10000,75.00",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            m_sum, p_sum = import_data.run_full_import(
                self.conn,
                markets_csv=markets_csv,
                prices_csv=prices_csv,
                data_source_path=None,
                verify_checksum=False,
            )

            self.assertEqual((m_sum.rows_read, m_sum.rows_loaded, m_sum.rows_rejected), (4, 3, 1))
            self.assertEqual((p_sum.rows_read, p_sum.rows_loaded, p_sum.rows_rejected), (6, 2, 4))

            # Verify blank optional market and usdprice fields became SQL NULL
            with self.conn.cursor() as cur:
                cur.execute(
                    "SELECT admin1, admin2, latitude, longitude FROM market WHERE market_id = 3060"
                )
                self.assertEqual(cur.fetchone(), (None, None, None, None))

                cur.execute(
                    "SELECT usdprice FROM price_observation WHERE obs_date = DATE '2025-01-15'"
                )
                self.assertIsNone(cur.fetchone()[0])

                cur.execute(
                    "SELECT line_number, reason FROM import_reject WHERE import_run_id = %s ORDER BY line_number",
                    (p_sum.import_run_id,),
                )
                reject_rows = cur.fetchall()

            self.assertEqual(len(reject_rows), 4)
            self.assertIn("duplicate", reject_rows[0][1].lower())
            self.assertIn("negative price", reject_rows[1][1].lower())
            self.assertIn("unknown market_id", reject_rows[2][1].lower())
            self.assertIn("invalid date", reject_rows[3][1].lower())

    def test_second_import_preserves_observations_and_review_history(self) -> None:
        """Re-importing the same snapshot skips existing rows and keeps review history."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            markets_csv = tmp / "markets.csv"
            prices_csv = tmp / "prices.csv"

            markets_csv.write_text(
                "\n".join(
                    [
                        "market_id,market,countryiso3,admin1,admin2,latitude,longitude",
                        "475,Kobo,ETH,Amhara,N. WELLO,12.15,39.63",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            prices_csv.write_text(
                "\n".join(
                    [
                        "date,admin1,admin2,market,market_id,latitude,longitude,category,commodity,commodity_id,unit,priceflag,pricetype,currency,price,usdprice",
                        "2025-01-15,Amhara,N. WELLO,Kobo,475,12.15,39.63,cereals and tubers,Teff (white),767,100 KG,actual,Retail,ETB,9768,77.59",
                        "2025-02-15,Amhara,N. WELLO,Kobo,475,12.15,39.63,cereals and tubers,Teff (white),767,100 KG,actual,Retail,ETB,10682,84.25",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            _, first_prices = import_data.run_full_import(
                self.conn, markets_csv, prices_csv, data_source_path=None, verify_checksum=False
            )
            self.assertEqual(first_prices.rows_loaded, 2)

            with self.conn.cursor() as cur:
                cur.execute(
                    "SELECT observation_id FROM price_observation ORDER BY obs_date"
                )
                obs_ids_before = [r[0] for r in cur.fetchall()]

            case_row, created = queries.open_review_case(
                self.conn, obs_ids_before[0], "Check Jan jump", "high"
            )
            self.assertTrue(created)
            queries.resolve_review_case(self.conn, case_row["case_id"], "Keep", "Verified source")

            with self.conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO review_audit (case_id, action, old_status, new_status, decision)
                    VALUES (%s, 'resolved', 'open', 'resolved', 'Keep')
                    """,
                    (case_row["case_id"],),
                )
            self.conn.commit()

            # Second import of the exact same files
            second_markets, second_prices = import_data.run_full_import(
                self.conn, markets_csv, prices_csv, data_source_path=None, verify_checksum=False
            )
            self.assertEqual((second_markets.rows_loaded, second_markets.rows_skipped), (0, 1))
            self.assertEqual((second_prices.rows_loaded, second_prices.rows_skipped), (0, 2))

            with self.conn.cursor() as cur:
                cur.execute(
                    "SELECT observation_id FROM price_observation ORDER BY obs_date"
                )
                obs_ids_after = [r[0] for r in cur.fetchall()]
                cur.execute(
                    "SELECT status, decision, resolution_reason FROM review_case WHERE case_id = %s",
                    (case_row["case_id"],),
                )
                case_after = cur.fetchone()
                cur.execute(
                    "SELECT count(*) FROM review_audit WHERE case_id = %s",
                    (case_row["case_id"],),
                )
                audit_count = cur.fetchone()[0]

            self.assertEqual(obs_ids_after, obs_ids_before)
            self.assertEqual(case_after, ("resolved", "Keep", "Verified source"))
            self.assertEqual(audit_count, 1)

    def test_report1_queue_tracing_and_sql_injection_safety(self) -> None:
        """Verify Report 1 missing months, review queue ordering, tracing, and bound params."""
        with self.conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO market (market_id, market_name, countryiso3, admin1)
                VALUES (475, 'Kobo', 'ETH', 'Amhara'),
                       (483, 'Robe', 'ETH', 'Oromia')
                """
            )
            cur.execute(
                """
                INSERT INTO commodity (commodity_id, commodity_name, category)
                VALUES (767, 'Teff (white)', 'cereals and tubers')
                """
            )
            cur.execute(
                """
                INSERT INTO price_observation
                    (obs_date, market_id, commodity_id, unit, priceflag, pricetype, currency, price)
                VALUES
                    ('2025-01-15', 475, 767, '100 KG', 'actual', 'Retail', 'ETB', 9768.00),
                    ('2025-03-15', 475, 767, '100 KG', 'actual', 'Retail', 'ETB', 10864.00)
                RETURNING observation_id
                """
            )
            obs_ids = [r[0] for r in cur.fetchall()]
        self.conn.commit()

        history = queries.get_price_history(
            self.conn, 767, "100 KG", 475, date(2025, 1, 1), date(2025, 3, 1)
        )
        self.assertEqual(len(history), 3)
        self.assertEqual(history[0]["price"], Decimal("9768.00"))
        self.assertIsNone(history[1]["price"])
        self.assertEqual(history[1]["status"], "missing")
        self.assertEqual(history[2]["price"], Decimal("10864.00"))

        # Normal case opened first, high case opened second -> high must come first in queue
        c1, created1 = queries.open_review_case(self.conn, obs_ids[0], "Normal case", "normal")
        c2, created2 = queries.open_review_case(self.conn, obs_ids[1], "Urgent case", "high")
        dup, created_dup = queries.open_review_case(self.conn, obs_ids[1], "Duplicate attempt", "normal")
        self.assertTrue(created1 and created2)
        self.assertFalse(created_dup)
        self.assertEqual(dup["case_id"], c2["case_id"])

        queue = queries.get_review_queue(self.conn)
        self.assertEqual([q["case_id"] for q in queue], [c2["case_id"], c1["case_id"]])

        # Coverage includes Robe (0 months)
        cov, _ = queries.get_coverage_report(
            self.conn, 767, "100 KG", date(2025, 1, 1), date(2025, 3, 1)
        )
        self.assertEqual({r["market_id"]: r["qualifying_months"] for r in cov}, {475: 2, 483: 0})

        # SQL injection payloads are safely treated as literal bound values
        payload = "Kobo' OR '1'='1'; DROP TABLE market; --"
        self.assertEqual(queries.list_markets(self.conn, payload), [])
        self.assertEqual(len(queries.list_markets(self.conn, "Kobo")), 1)

        # Interactive CLI smoke check across Reports 1-4, Group Rule, Trace, and Review Queue
        with self.conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO price_observation
                    (obs_date, market_id, commodity_id, unit, priceflag, pricetype, currency, price)
                VALUES
                    ('2025-01-15', 483, 767, '100 KG', 'actual', 'Retail', 'ETB', 10500.00),
                    ('2025-03-15', 483, 767, '100 KG', 'actual', 'Retail', 'ETB', 11200.00)
                """
            )
        self.conn.commit()

        phase1_answers = iter(
            [
                # Report 1 (Feb is missing)
                "767", "100 KG", "475", "2025-01", "2025-03", "Retail", "ETB", "actual", "",
                # Report 2 (Jan & Mar match, Feb excluded)
                "767", "100 KG", "475", "483", "2025-01", "2025-03", "",
            ]
        )
        out1 = io.StringIO()
        with patch("builtins.input", lambda _prompt="": next(phase1_answers)), patch("sys.stdout", out1):
            cli.run_report1(self.conn)
            cli.run_report2(self.conn)
        text1 = out1.getvalue()
        self.assertIn("2025-02-01", text1)
        self.assertIn("MISSING", text1)
        self.assertIn("Matched months count: 2", text1)
        self.assertIn("Excluded months (from EXCEPT): 2025-02-01", text1)

        # Insert Feb for Kobo so Report 3 and 3-month average both trigger
        with self.conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO price_observation
                    (obs_date, market_id, commodity_id, unit, priceflag, pricetype, currency, price)
                VALUES
                    ('2025-02-15', 475, 767, '100 KG', 'actual', 'Retail', 'ETB', 10682.00)
                """
            )
        self.conn.commit()

        phase2_answers = iter(
            [
                # Report 3 + Group Rule, then trace result #1, decline opening a case
                "767", "100 KG", "475", "2025-01", "2025-03", "8.5", "1", "",
                # Report 4 (selected region via Fenet's coverage.py + ALL regions)
                "Amhara", "767", "100 KG", "2025-01", "2025-03", "Retail", "ETB", "actual",
                "ALL", "767", "100 KG", "2025-01", "2025-03", "Retail", "ETB", "actual,aggregate",
                # Review Queue menu: view queue, view all cases, exit
                "1", "4", "0",
            ]
        )
        out2 = io.StringIO()
        with patch("builtins.input", lambda _prompt="": next(phase2_answers)), patch("sys.stdout", out2):
            cli.run_report3_and_group_rule(self.conn)
            cli.run_report4(self.conn)
            cli.run_report4(self.conn)
            cli.run_review_queue_menu(self.conn)
        text2 = out2.getvalue()
        self.assertIn("10438.00", text2)
        self.assertIn("--- Source Observations ---", text2)
        self.assertIn("priceflag = 'actual'", text2)
        self.assertIn("Per-Flag Breakdown", text2)
        self.assertIn("Urgent case", text2)


if __name__ == "__main__":
    unittest.main()
