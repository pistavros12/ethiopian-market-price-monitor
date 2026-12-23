"""Parameterized database queries and review workflow operations.

Owner: Eba
All SQL statements use bound parameters (%s) and never concatenate user input.
"""

from __future__ import annotations

from datetime import date
import psycopg
from psycopg.rows import dict_row


VALID_PRIORITIES = ("normal", "high")
VALID_DECISIONS = ("Keep", "Follow up", "Insufficient evidence")


def list_markets(conn: psycopg.Connection, search: str = "") -> list[dict]:
    """Return markets matching an optional name or region substring."""
    pattern = f"%{search.strip()}%"
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT market_id, market_name, admin1, admin2, countryiso3
            FROM market
            WHERE market_name ILIKE %s
               OR coalesce(admin1, '') ILIKE %s
               OR coalesce(admin2, '') ILIKE %s
            ORDER BY market_id
            """,
            (pattern, pattern, pattern),
        )
        return cur.fetchall()


def list_commodities(conn: psycopg.Connection, search: str = "") -> list[dict]:
    """Return commodities matching an optional name or category substring."""
    pattern = f"%{search.strip()}%"
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT commodity_id, commodity_name, category
            FROM commodity
            WHERE commodity_name ILIKE %s
               OR coalesce(category, '') ILIKE %s
            ORDER BY commodity_id
            """,
            (pattern, pattern),
        )
        return cur.fetchall()


def list_admin1_areas(conn: psycopg.Connection) -> list[str]:
    """Return distinct non-null admin1 region names."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT DISTINCT admin1
            FROM market
            WHERE admin1 IS NOT NULL
            ORDER BY admin1
            """
        )
        return [row[0] for row in cur.fetchall()]


def list_series(conn: psycopg.Connection, commodity_id: int | None = None) -> list[dict]:
    """Return distinct available price series in price_observation."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT po.commodity_id,
                   c.commodity_name,
                   po.unit,
                   po.pricetype,
                   po.currency,
                   po.priceflag,
                   count(*) AS obs_count
            FROM price_observation po
            JOIN commodity c ON c.commodity_id = po.commodity_id
            WHERE po.is_test = false
              AND (%s::int IS NULL OR po.commodity_id = %s::int)
            GROUP BY po.commodity_id, c.commodity_name, po.unit,
                     po.pricetype, po.currency, po.priceflag
            ORDER BY po.commodity_id, po.unit, po.pricetype, po.priceflag
            """,
            (commodity_id, commodity_id),
        )
        return cur.fetchall()


def get_case_statuses_for_observations(
    conn: psycopg.Connection, observation_ids: list[int]
) -> dict[int, dict]:
    """Return the latest review case summary keyed by observation_id."""
    if not observation_ids:
        return {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT DISTINCT ON (observation_id)
                   observation_id, case_id, status, priority, decision
            FROM review_case
            WHERE observation_id = ANY(%s::bigint[])
            ORDER BY observation_id, (status = 'open') DESC, case_id DESC
            """,
            (observation_ids,),
        )
        return {row["observation_id"]: row for row in cur.fetchall()}


def get_price_history(
    conn: psycopg.Connection,
    commodity_id: int,
    unit: str,
    market_id: int,
    start_month: date,
    end_month: date,
    pricetype: str = "Retail",
    currency: str = "ETB",
    priceflag: str = "actual",
) -> list[dict]:
    """Report 1: recursive-CTE calendar months with missing months preserved."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT month, market_id, market_name, commodity_id, commodity_name,
                   unit, pricetype, currency, priceflag, price, status, observation_ids
            FROM price_history(
                %s::int, %s::text, %s::int, %s::date, %s::date,
                %s::text, %s::text, %s::text
            )
            """,
            (commodity_id, unit, market_id, start_month, end_month, pricetype, currency, priceflag),
        )
        return cur.fetchall()


def get_market_comparison(
    conn: psycopg.Connection,
    commodity_id: int,
    unit: str,
    market_a: int,
    market_b: int,
    start_month: date,
    end_month: date,
) -> tuple[list[dict], list[date]]:
    """Report 2: matched monthly differences (A - B) and EXCEPT excluded months."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT month, price_a, price_b, difference, ids_a, ids_b
            FROM compare_markets(%s::int, %s::text, %s::int, %s::int, %s::date, %s::date)
            """,
            (commodity_id, unit, market_a, market_b, start_month, end_month),
        )
        matched = cur.fetchall()

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT month
            FROM excluded_months(%s::int, %s::text, %s::int, %s::int, %s::date, %s::date)
            """,
            (commodity_id, unit, market_a, market_b, start_month, end_month),
        )
        excluded = [row[0] for row in cur.fetchall()]

    return matched, excluded


def get_large_changes(
    conn: psycopg.Connection,
    commodity_id: int,
    unit: str,
    market_id: int,
    start_month: date,
    end_month: date,
    threshold_pct: float = 8.5,
) -> list[dict]:
    """Report 3: consecutive month changes exceeding threshold_pct."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT prev_month, month, prev_price, price,
                   change, change_percent, prev_ids, ids
            FROM large_changes(%s::int, %s::text, %s::int, %s::date, %s::date, %s::numeric)
            """,
            (commodity_id, unit, market_id, start_month, end_month, threshold_pct),
        )
        return cur.fetchall()


def get_three_month_average(
    conn: psycopg.Connection,
    commodity_id: int,
    unit: str,
    market_id: int,
    start_month: date,
    end_month: date,
) -> list[dict]:
    """Group 6 rule: rolling 3-month average when all 3 calendar months exist."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT month, price, average, source_ids
            FROM three_month_average(%s::int, %s::text, %s::int, %s::date, %s::date)
            """,
            (commodity_id, unit, market_id, start_month, end_month),
        )
        return cur.fetchall()


def get_coverage_report(
    conn: psycopg.Connection,
    commodity_id: int,
    unit: str,
    start_month: date,
    end_month: date,
    admin1: str | None = None,
    pricetype: str = "Retail",
    currency: str = "ETB",
    priceflags: list[str] | None = None,
) -> tuple[list[dict], dict[int, dict[str, int]]]:
    """Report 4: distinct qualifying months per market, including 0-month markets."""
    flags = priceflags or ["actual"]
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT m.market_id,
                   m.market_name,
                   m.admin1,
                   count(DISTINCT date_trunc('month', po.obs_date)::date) AS qualifying_months
            FROM market m
            LEFT JOIN price_observation po
              ON po.market_id = m.market_id
             AND po.commodity_id = %s
             AND po.unit = %s
             AND po.pricetype = %s
             AND po.currency::text = %s
             AND po.priceflag = ANY(%s)
             AND po.is_test = false
             AND po.obs_date >= date_trunc('month', %s::date)::date
             AND po.obs_date < (date_trunc('month', %s::date)::date + interval '1 month')::date
            WHERE (%s::text IS NULL OR m.admin1 = %s::text)
            GROUP BY m.market_id, m.market_name, m.admin1
            ORDER BY qualifying_months DESC, m.market_id
            """,
            (
                commodity_id,
                unit,
                pricetype,
                currency,
                flags,
                start_month,
                end_month,
                admin1,
                admin1,
            ),
        )
        rows = cur.fetchall()

    flag_breakdown: dict[int, dict[str, int]] = {}
    if len(flags) > 1:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT m.market_id,
                       po.priceflag,
                       count(DISTINCT date_trunc('month', po.obs_date)::date) AS month_count
                FROM market m
                JOIN price_observation po
                  ON po.market_id = m.market_id
                 AND po.commodity_id = %s
                 AND po.unit = %s
                 AND po.pricetype = %s
                 AND po.currency::text = %s
                 AND po.priceflag = ANY(%s)
                 AND po.is_test = false
                 AND po.obs_date >= date_trunc('month', %s::date)::date
                 AND po.obs_date < (date_trunc('month', %s::date)::date + interval '1 month')::date
                WHERE (%s::text IS NULL OR m.admin1 = %s::text)
                GROUP BY m.market_id, po.priceflag
                ORDER BY m.market_id, po.priceflag
                """,
                (
                    commodity_id,
                    unit,
                    pricetype,
                    currency,
                    flags,
                    start_month,
                    end_month,
                    admin1,
                    admin1,
                ),
            )
            for item in cur.fetchall():
                flag_breakdown.setdefault(item["market_id"], {})[item["priceflag"]] = item[
                    "month_count"
                ]

    return rows, flag_breakdown


def trace_observations(conn: psycopg.Connection, observation_ids: list[int]) -> list[dict]:
    """Fetch full market, commodity, date, price, and review case details by IDs."""
    if not observation_ids:
        return []
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT po.observation_id,
                   po.obs_date,
                   date_trunc('month', po.obs_date)::date AS month,
                   po.market_id,
                   m.market_name,
                   m.admin1,
                   po.commodity_id,
                   c.commodity_name,
                   po.unit,
                   po.pricetype,
                   po.currency,
                   po.priceflag,
                   po.price,
                   po.usdprice,
                   po.is_test,
                   po.import_run_id,
                   rc.case_id,
                   rc.status AS case_status,
                   rc.priority AS case_priority,
                   rc.decision AS case_decision,
                   rc.open_reason,
                   rc.resolution_reason
            FROM price_observation po
            JOIN market m ON m.market_id = po.market_id
            JOIN commodity c ON c.commodity_id = po.commodity_id
            LEFT JOIN LATERAL (
                SELECT case_id, status, priority, decision, open_reason, resolution_reason
                FROM review_case
                WHERE observation_id = po.observation_id
                ORDER BY (status = 'open') DESC, case_id DESC
                LIMIT 1
            ) rc ON true
            WHERE po.observation_id = ANY(%s::bigint[])
            ORDER BY po.market_id, po.obs_date, po.observation_id
            """,
            (observation_ids,),
        )
        return cur.fetchall()


def get_review_queue(conn: psycopg.Connection) -> list[dict]:
    """Return open review cases ordered high priority first, then oldest first."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT rc.case_id,
                   rc.observation_id,
                   rc.status,
                   rc.priority,
                   rc.open_reason,
                   rc.opened_by,
                   rc.opened_at,
                   po.obs_date,
                   m.market_id,
                   m.market_name,
                   c.commodity_id,
                   c.commodity_name,
                   po.unit,
                   po.priceflag,
                   po.price
            FROM review_case rc
            JOIN price_observation po ON po.observation_id = rc.observation_id
            JOIN market m ON m.market_id = po.market_id
            JOIN commodity c ON c.commodity_id = po.commodity_id
            WHERE rc.status = 'open'
            ORDER BY CASE WHEN rc.priority = 'high' THEN 0 ELSE 1 END,
                     rc.opened_at ASC,
                     rc.case_id ASC
            """
        )
        return cur.fetchall()


def list_all_cases(conn: psycopg.Connection, limit: int = 50) -> list[dict]:
    """Return recent review cases (both open and resolved) with decisions."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT rc.case_id,
                   rc.observation_id,
                   rc.status,
                   rc.priority,
                   rc.open_reason,
                   rc.opened_by,
                   rc.opened_at,
                   rc.decision,
                   rc.resolution_reason,
                   rc.resolved_by,
                   rc.resolved_at,
                   po.obs_date,
                   m.market_id,
                   m.market_name,
                   c.commodity_name,
                   po.price
            FROM review_case rc
            JOIN price_observation po ON po.observation_id = rc.observation_id
            JOIN market m ON m.market_id = po.market_id
            JOIN commodity c ON c.commodity_id = po.commodity_id
            ORDER BY rc.case_id DESC
            LIMIT %s
            """,
            (limit,),
        )
        return cur.fetchall()


def open_review_case(
    conn: psycopg.Connection,
    observation_id: int,
    reason: str,
    priority: str = "normal",
) -> tuple[dict, bool]:
    """Open a review case or return the existing open case for observation_id.

    Returns (case_row, created_new).
    """
    clean_reason = reason.strip()
    if not clean_reason:
        raise ValueError("open_reason must not be empty")
    if priority not in VALID_PRIORITIES:
        raise ValueError(f"priority must be one of {VALID_PRIORITIES}")

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT observation_id FROM price_observation WHERE observation_id = %s",
            (observation_id,),
        )
        if cur.fetchone() is None:
            raise ValueError(f"observation_id {observation_id} does not exist")

        cur.execute(
            """
            SELECT case_id, observation_id, status, priority, open_reason, opened_by, opened_at
            FROM review_case
            WHERE observation_id = %s AND status = 'open'
            """,
            (observation_id,),
        )
        existing = cur.fetchone()
        if existing is not None:
            conn.rollback()
            return existing, False

        try:
            cur.execute(
                """
                INSERT INTO review_case (observation_id, priority, open_reason)
                VALUES (%s, %s, %s)
                RETURNING case_id, observation_id, status, priority,
                          open_reason, opened_by, opened_at
                """,
                (observation_id, priority, clean_reason),
            )
            created = cur.fetchone()
            conn.commit()
            return created, True
        except psycopg.errors.UniqueViolation:
            conn.rollback()
            cur.execute(
                """
                SELECT case_id, observation_id, status, priority,
                       open_reason, opened_by, opened_at
                FROM review_case
                WHERE observation_id = %s AND status = 'open'
                """,
                (observation_id,),
            )
            existing_after = cur.fetchone()
            if existing_after is not None:
                return existing_after, False
            raise


def resolve_review_case(
    conn: psycopg.Connection,
    case_id: int,
    decision: str,
    resolution_reason: str,
) -> dict:
    """Resolve an open review case inside a transaction using FOR UPDATE."""
    clean_reason = resolution_reason.strip()
    if decision not in VALID_DECISIONS:
        raise ValueError(f"decision must be one of {VALID_DECISIONS}")
    if not clean_reason:
        raise ValueError("resolution_reason must not be empty")

    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT case_id, status
                FROM review_case
                WHERE case_id = %s
                FOR UPDATE
                """,
                (case_id,),
            )
            row = cur.fetchone()
            if row is None:
                raise ValueError(f"case_id {case_id} does not exist")
            if row["status"] != "open":
                raise ValueError(f"case_id {case_id} is already {row['status']}")

            cur.execute(
                """
                UPDATE review_case
                SET status = 'resolved',
                    decision = %s,
                    resolution_reason = %s,
                    resolved_by = current_user,
                    resolved_at = now()
                WHERE case_id = %s
                RETURNING case_id, observation_id, status, priority,
                          decision, resolution_reason, resolved_by, resolved_at
                """,
                (decision, clean_reason, case_id),
            )
            updated = cur.fetchone()
        conn.commit()
        return updated
    except Exception:
        conn.rollback()
        raise


def get_recent_imports(conn: psycopg.Connection, limit: int = 10) -> list[dict]:
    """Return recent import_run records."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT import_run_id, source_file, sha256, started_at, finished_at,
                   rows_read, rows_loaded, rows_skipped, rows_rejected
            FROM import_run
            ORDER BY import_run_id DESC
            LIMIT %s
            """,
            (limit,),
        )
        return cur.fetchall()


def get_import_rejects(conn: psycopg.Connection, import_run_id: int, limit: int = 20) -> list[dict]:
    """Return rejected rows for a given import_run_id."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT reject_id, line_number, raw_row, reason
            FROM import_reject
            WHERE import_run_id = %s
            ORDER BY line_number
            LIMIT %s
            """,
            (import_run_id, limit),
        )
        return cur.fetchall()
