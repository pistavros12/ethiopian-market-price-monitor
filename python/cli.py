"""Interactive CLI for the Ethiopian Market Price Monitor.

Owner: Eba
Uses psycopg with bound parameters only (never string-built SQL).
"""

from __future__ import annotations

from datetime import date
import sys
import psycopg

import coverage
from db import get_connection
from import_data import (
    DEFAULT_DATA_SOURCE,
    DEFAULT_MARKETS_CSV,
    DEFAULT_PRICES_CSV,
    print_summary,
    run_full_import,
)
import queries


DEFAULT_COMMODITY_ID = 767
DEFAULT_UNIT = "100 KG"
DEFAULT_MARKET_A = 475
DEFAULT_MARKET_B = 483
DEFAULT_START_MONTH = "2025-01"
DEFAULT_END_MONTH = "2025-12"
DEFAULT_THRESHOLD = 8.5


def prompt_text(label: str, default: str | None = None) -> str:
    """Prompt for text with an optional default value."""
    suffix = f" [{default}]" if default is not None else ""
    value = input(f"{label}{suffix}: ").strip()
    if value == "" and default is not None:
        return default
    return value


def prompt_int(label: str, default: int | None = None) -> int:
    """Prompt until the user enters a valid integer."""
    while True:
        raw = prompt_text(label, str(default) if default is not None else None)
        try:
            return int(raw)
        except ValueError:
            print("Please enter a valid integer.")


def prompt_float(label: str, default: float | None = None) -> float:
    """Prompt until the user enters a valid number."""
    while True:
        raw = prompt_text(label, str(default) if default is not None else None)
        try:
            return float(raw)
        except ValueError:
            print("Please enter a valid number.")


def parse_month_input(raw: str) -> date:
    """Parse YYYY-MM or YYYY-MM-DD into the first day of that month."""
    cleaned = raw.strip()
    parts = cleaned.split("-")
    if len(parts) == 2:
        year, month = int(parts[0]), int(parts[1])
        return date(year, month, 1)
    if len(parts) == 3:
        parsed = date.fromisoformat(cleaned)
        return date(parsed.year, parsed.month, 1)
    raise ValueError("Expected YYYY-MM or YYYY-MM-DD")


def prompt_month(label: str, default: str) -> date:
    """Prompt until the user enters a valid month."""
    while True:
        raw = prompt_text(label, default)
        try:
            return parse_month_input(raw)
        except ValueError:
            print("Please enter a valid month as YYYY-MM (for example 2025-01).")


def format_case_tag(case_info: dict | None) -> str:
    """Format a compact case status/decision label for display in reports."""
    if not case_info:
        return "-"
    if case_info["status"] == "open":
        return f"case #{case_info['case_id']} [open | {case_info['priority']}]"
    return f"case #{case_info['case_id']} [resolved | {case_info['decision']}]"


def summarize_ids_cases(case_map: dict[int, dict], obs_ids: list[int] | None) -> str:
    """Summarize any review cases linked to a list of observation IDs."""
    if not obs_ids:
        return "-"
    tags = [format_case_tag(case_map.get(oid)) for oid in obs_ids if oid in case_map]
    return "; ".join(tags) if tags else "-"


def offer_trace_and_open_case(
    conn: psycopg.Connection, row_obs_map: dict[int, list[int]]
) -> None:
    """Let the analyst pick a result row to trace its source observations."""
    if not row_obs_map:
        return
    choice = input("\nEnter result # to trace source observations (or Enter to return): ").strip()
    if choice == "":
        return
    try:
        idx = int(choice)
    except ValueError:
        print("Invalid row number.")
        return

    obs_ids = row_obs_map.get(idx)
    if not obs_ids:
        print("No source observations for that row.")
        return

    show_traced_observations(conn, obs_ids)


def show_traced_observations(conn: psycopg.Connection, obs_ids: list[int]) -> None:
    """Display full source observation rows and optionally open a review case."""
    rows = queries.trace_observations(conn, obs_ids)
    if not rows:
        print("No matching observations found.")
        return

    print("\n--- Source Observations ---")
    for r in rows:
        case_text = (
            f"case #{r['case_id']} ({r['case_status']}, priority={r['case_priority']}, "
            f"decision={r['case_decision']})"
            if r["case_id"]
            else "no review case"
        )
        usd_text = f"{r['usdprice']}" if r["usdprice"] is not None else "NULL"
        test_tag = " [TEST]" if r["is_test"] else ""
        print(
            f"  obs_id={r['observation_id']}{test_tag} | {r['obs_date']} | "
            f"market={r['market_id']} ({r['market_name']}, {r['admin1'] or 'N/A'}) | "
            f"{r['commodity_name']} ({r['unit']}, {r['pricetype']}, {r['currency']}, "
            f"flag={r['priceflag']}) | price={r['price']} | usd={usd_text} | "
            f"run={r['import_run_id']} | {case_text}"
        )

    ans = input("\nOpen a review case on one of these observation IDs? (y/N): ").strip().lower()
    if ans == "y":
        obs_id = prompt_int("Observation ID", rows[0]["observation_id"])
        handle_open_case(conn, obs_id)


def handle_open_case(conn: psycopg.Connection, default_obs_id: int | None = None) -> None:
    """Prompt for case details and create (or return existing) open review case."""
    obs_id = prompt_int("Observation ID", default_obs_id)
    while True:
        priority = prompt_text("Priority (normal/high)", "normal").lower()
        if priority in queries.VALID_PRIORITIES:
            break
        print("Priority must be 'normal' or 'high'.")

    reason = prompt_text("Reason for review")
    try:
        case_row, created = queries.open_review_case(conn, obs_id, reason, priority)
    except (ValueError, psycopg.Error) as exc:
        conn.rollback()
        print(f"Could not open review case: {exc}")
        return

    if created:
        print(
            f"Opened review case #{case_row['case_id']} on observation {obs_id} "
            f"(priority={case_row['priority']})."
        )
    else:
        print(
            f"Observation {obs_id} already has an open case: "
            f"case #{case_row['case_id']} (priority={case_row['priority']}, "
            f"opened_at={case_row['opened_at']}, reason={case_row['open_reason']!r})."
        )


def run_report1(conn: psycopg.Connection) -> None:
    """Run Report 1: recursive-CTE monthly price history for one market."""
    print("\n=== Report 1: Price History ===")
    commodity_id = prompt_int("Commodity ID (767 = Teff (white))", DEFAULT_COMMODITY_ID)
    unit = prompt_text("Unit", DEFAULT_UNIT)
    market_id = prompt_int("Market ID (475 = Kobo, 483 = Robe)", DEFAULT_MARKET_A)
    start_month = prompt_month("Start month", DEFAULT_START_MONTH)
    end_month = prompt_month("End month", DEFAULT_END_MONTH)
    pricetype = prompt_text("Price type", "Retail")
    currency = prompt_text("Currency", "ETB").upper()
    priceflag = prompt_text("Price flag", "actual")

    rows = queries.get_price_history(
        conn, commodity_id, unit, market_id, start_month, end_month, pricetype, currency, priceflag
    )
    print(f"\nSource price flags included: priceflag = '{priceflag}' ({pricetype}, {currency}, is_test = false)")
    if not rows:
        print("No months in selected range.")
        return

    all_ids = [oid for r in rows if r["observation_ids"] for oid in r["observation_ids"]]
    case_map = queries.get_case_statuses_for_observations(conn, all_ids)

    market_label = rows[0]["market_name"] or f"market {market_id}"
    commodity_label = rows[0]["commodity_name"] or f"commodity {commodity_id}"
    print(f"Series: {commodity_label} ({unit}) at {market_label} [market_id={market_id}]")
    print(f"{'#':>3}  {'Month':<10}  {'Price':>10}  {'Status':<9}  {'Obs IDs':<14}  {'Review Case'}")
    print("-" * 78)

    row_obs_map: dict[int, list[int]] = {}
    for idx, r in enumerate(rows, start=1):
        price_str = f"{r['price']:.2f}" if r["price"] is not None else "MISSING"
        ids = r["observation_ids"] or []
        ids_str = ",".join(str(x) for x in ids) if ids else "-"
        if ids:
            row_obs_map[idx] = ids
        case_str = summarize_ids_cases(case_map, ids)
        print(
            f"{idx:>3}  {r['month'].isoformat():<10}  {price_str:>10}  "
            f"{r['status']:<9}  {ids_str:<14}  {case_str}"
        )

    offer_trace_and_open_case(conn, row_obs_map)


def run_report2(conn: psycopg.Connection) -> None:
    """Run Report 2: market comparison and EXCEPT excluded months."""
    print("\n=== Report 2: Market Comparison ===")
    commodity_id = prompt_int("Commodity ID (767 = Teff (white))", DEFAULT_COMMODITY_ID)
    unit = prompt_text("Unit", DEFAULT_UNIT)
    market_a = prompt_int("First market ID (475 = Kobo)", DEFAULT_MARKET_A)
    market_b = prompt_int("Second market ID (483 = Robe)", DEFAULT_MARKET_B)
    start_month = prompt_month("Start month", DEFAULT_START_MONTH)
    end_month = prompt_month("End month", DEFAULT_END_MONTH)

    matched, excluded = queries.get_market_comparison(
        conn, commodity_id, unit, market_a, market_b, start_month, end_month
    )
    print("\nSource price flags included: priceflag = 'actual' only (Retail, ETB, is_test = false)")
    print(f"Matched months count: {len(matched)}")

    all_ids = []
    for r in matched:
        all_ids.extend(r["ids_a"] or [])
        all_ids.extend(r["ids_b"] or [])
    case_map = queries.get_case_statuses_for_observations(conn, all_ids)

    row_obs_map: dict[int, list[int]] = {}
    if matched:
        print(
            f"{'#':>3}  {'Month':<10}  {'Market A':>10}  {'Market B':>10}  "
            f"{'Diff (A-B)':>11}  {'Review Case'}"
        )
        print("-" * 74)
        for idx, r in enumerate(matched, start=1):
            combined_ids = (r["ids_a"] or []) + (r["ids_b"] or [])
            row_obs_map[idx] = combined_ids
            case_str = summarize_ids_cases(case_map, combined_ids)
            print(
                f"{idx:>3}  {r['month'].isoformat():<10}  {r['price_a']:>10.2f}  "
                f"{r['price_b']:>10.2f}  {r['difference']:>11.2f}  {case_str}"
            )

    if excluded:
        print("\nExcluded months (from EXCEPT):", ", ".join(m.isoformat() for m in excluded))
    else:
        print("\nExcluded months (from EXCEPT): none")

    offer_trace_and_open_case(conn, row_obs_map)


def run_report3_and_group_rule(conn: psycopg.Connection) -> None:
    """Run Report 3 (large changes) and Group 6 rule (3-month rolling average)."""
    print("\n=== Report 3: Changes to Review & Group 6 Rule ===")
    commodity_id = prompt_int("Commodity ID (767 = Teff (white))", DEFAULT_COMMODITY_ID)
    unit = prompt_text("Unit", DEFAULT_UNIT)
    market_id = prompt_int("Market ID (475 = Kobo, 483 = Robe)", DEFAULT_MARKET_A)
    start_month = prompt_month("Start month", DEFAULT_START_MONTH)
    end_month = prompt_month("End month", DEFAULT_END_MONTH)
    threshold = prompt_float("Large-change threshold (%)", DEFAULT_THRESHOLD)

    changes = queries.get_large_changes(
        conn, commodity_id, unit, market_id, start_month, end_month, threshold
    )
    averages = queries.get_three_month_average(
        conn, commodity_id, unit, market_id, start_month, end_month
    )

    print(
        f"\nSource price flags included: priceflag = 'actual' only "
        f"(Retail, ETB, is_test = false) | Large-change threshold: >= {threshold}%"
    )

    all_ids: list[int] = []
    for r in changes:
        all_ids.extend(r["prev_ids"] or [])
        all_ids.extend(r["ids"] or [])
    for r in averages:
        if r["source_ids"]:
            all_ids.extend(int(x) for x in r["source_ids"].split(",") if x)
    case_map = queries.get_case_statuses_for_observations(conn, list(set(all_ids)))

    row_obs_map: dict[int, list[int]] = {}
    row_counter = 1

    print("\n--- Large Consecutive Monthly Changes ---")
    if not changes:
        print("No consecutive month changes meet the threshold.")
    else:
        print(
            f"{'#':>3}  {'Prev Month':<10}  {'Month':<10}  {'Prev':>9}  "
            f"{'Curr':>9}  {'Change':>9}  {'Pct %':>7}  {'Review Case'}"
        )
        print("-" * 82)
        for r in changes:
            combined = (r["prev_ids"] or []) + (r["ids"] or [])
            row_obs_map[row_counter] = combined
            case_str = summarize_ids_cases(case_map, combined)
            print(
                f"{row_counter:>3}  {r['prev_month'].isoformat():<10}  {r['month'].isoformat():<10}  "
                f"{r['prev_price']:>9.2f}  {r['price']:>9.2f}  {r['change']:>9.2f}  "
                f"{r['change_percent']:>7.2f}  {case_str}"
            )
            row_counter += 1

    print("\n--- Group 6 Rule: Rolling 3-Month Average (all 3 consecutive months required) ---")
    if not averages:
        print("No months have all 3 consecutive calendar months available.")
    else:
        print(
            f"{'#':>3}  {'Month':<10}  {'Curr Price':>10}  {'3-Mo Avg':>10}  "
            f"{'Source Obs IDs':<22}  {'Review Case'}"
        )
        print("-" * 82)
        for r in averages:
            ids = [int(x) for x in r["source_ids"].split(",") if x] if r["source_ids"] else []
            row_obs_map[row_counter] = ids
            case_str = summarize_ids_cases(case_map, ids)
            print(
                f"{row_counter:>3}  {r['month'].isoformat():<10}  {r['price']:>10.2f}  "
                f"{r['average']:>10.2f}  {r['source_ids']:<22}  {case_str}"
            )
            row_counter += 1

    offer_trace_and_open_case(conn, row_obs_map)


def run_report4(conn: psycopg.Connection) -> None:
    """Run Report 4: qualifying-month coverage by market in an area."""
    print("\n=== Report 4: Coverage by Area ===")
    areas = queries.list_admin1_areas(conn)
    if areas:
        print("Available regions (admin1):", ", ".join(areas))
    admin1_raw = prompt_text("Region (admin1, or 'ALL' for every region)", "Amhara")
    admin1 = None if admin1_raw.upper() == "ALL" else admin1_raw

    commodity_id = prompt_int("Commodity ID (767 = Teff (white))", DEFAULT_COMMODITY_ID)
    unit = prompt_text("Unit", DEFAULT_UNIT)
    start_month = prompt_month("Start month", DEFAULT_START_MONTH)
    end_month = prompt_month("End month", DEFAULT_END_MONTH)
    pricetype = prompt_text("Price type", "Retail")
    currency = prompt_text("Currency", "ETB").upper()
    flags_raw = prompt_text("Price flag(s), comma-separated", "actual")
    flags = [f.strip() for f in flags_raw.split(",") if f.strip()]
    if not flags:
        flags = ["actual"]

    if admin1 is not None:
        if end_month.month == 12:
            exclusive_end = date(end_month.year + 1, 1, 1)
        else:
            exclusive_end = date(end_month.year, end_month.month + 1, 1)

        cov_rows = coverage.coverage_report(
            conn,
            area=admin1,
            commodity_id=commodity_id,
            unit=unit,
            pricetype=pricetype,
            currency=currency,
            flags=tuple(flags),
            start=start_month.isoformat(),
            end=exclusive_end.isoformat(),
        )
        print(f"\nArea: {admin1} ({pricetype}, {currency}, is_test = false)")
        if not cov_rows:
            print("No markets matched that region.")
            return
        coverage.print_coverage(cov_rows, flags=tuple(flags))
        return

    rows, breakdown = queries.get_coverage_report(
        conn, commodity_id, unit, start_month, end_month, admin1, pricetype, currency, flags
    )
    print(f"\nSource price flags included: {', '.join(flags)} ({pricetype}, {currency}, is_test = false)")
    if not rows:
        print("No markets matched that region.")
        return

    print(f"{'Market ID':>9}  {'Market Name':<24}  {'Region':<16}  {'Months':>6}  {'Per-Flag Breakdown'}")
    print("-" * 80)
    for r in rows:
        flag_counts = breakdown.get(r["market_id"], {})
        flag_text = (
            ", ".join(f"{flag}={cnt}" for flag, cnt in sorted(flag_counts.items()))
            if len(flags) > 1
            else "-"
        )
        print(
            f"{r['market_id']:>9}  {r['market_name']:<24}  "
            f"{(r['admin1'] or 'N/A'):<16}  {r['qualifying_months']:>6}  {flag_text}"
        )


def run_trace_menu(conn: psycopg.Connection) -> None:
    """Trace arbitrary observation IDs entered by the analyst."""
    print("\n=== Trace Source Observations ===")
    raw = prompt_text("Observation IDs (comma-separated, e.g. 47292,48107,48883)")
    try:
        obs_ids = [int(part.strip()) for part in raw.split(",") if part.strip()]
    except ValueError:
        print("Invalid observation ID list.")
        return
    if not obs_ids:
        print("No observation IDs provided.")
        return
    show_traced_observations(conn, obs_ids)


def run_review_queue_menu(conn: psycopg.Connection) -> None:
    """View the review queue, open a case, resolve a case, or view all cases."""
    while True:
        print("\n=== Review Queue & Cases ===")
        print("  1. View open review queue (high priority first, oldest first)")
        print("  2. Open a review case on an observation")
        print("  3. Resolve an open review case")
        print("  4. View recent cases (open and resolved with decisions)")
        print("  0. Back to main menu")
        choice = input("Choose action: ").strip()

        if choice == "0":
            return
        if choice == "1":
            queue = queries.get_review_queue(conn)
            if not queue:
                print("\nReview queue is empty.")
            else:
                print(
                    f"\n{'Case':>5}  {'Priority':<8}  {'Obs ID':>8}  {'Date':<10}  "
                    f"{'Market':<18}  {'Price':>9}  {'Opened At':<19}  {'Reason'}"
                )
                print("-" * 96)
                for q in queue:
                    opened = q["opened_at"].strftime("%Y-%m-%d %H:%M:%S")
                    print(
                        f"{q['case_id']:>5}  {q['priority']:<8}  {q['observation_id']:>8}  "
                        f"{q['obs_date'].isoformat():<10}  {q['market_name']:<18}  "
                        f"{q['price']:>9.2f}  {opened:<19}  {q['open_reason']}"
                    )
        elif choice == "2":
            handle_open_case(conn)
        elif choice == "3":
            case_id = prompt_int("Case ID to resolve")
            print("Decisions: 1=Keep, 2=Follow up, 3=Insufficient evidence")
            dec_map = {"1": "Keep", "2": "Follow up", "3": "Insufficient evidence"}
            while True:
                dec_choice = input("Decision (1/2/3 or exact text): ").strip()
                decision = dec_map.get(dec_choice, dec_choice)
                if decision in queries.VALID_DECISIONS:
                    break
                print("Invalid decision. Choose Keep, Follow up, or Insufficient evidence.")
            reason = prompt_text("Resolution reason")
            try:
                resolved = queries.resolve_review_case(conn, case_id, decision, reason)
                print(
                    f"Resolved case #{resolved['case_id']}: decision={resolved['decision']}, "
                    f"resolved_by={resolved['resolved_by']}, resolved_at={resolved['resolved_at']}"
                )
            except (ValueError, psycopg.Error) as exc:
                conn.rollback()
                print(f"Could not resolve case: {exc}")
        elif choice == "4":
            cases = queries.list_all_cases(conn)
            if not cases:
                print("\nNo review cases recorded yet.")
            else:
                print(
                    f"\n{'Case':>5}  {'Status':<8}  {'Priority':<8}  {'Obs ID':>8}  "
                    f"{'Market':<16}  {'Date':<10}  {'Decision':<22}  {'Open Reason'}"
                )
                print("-" * 100)
                for c in cases:
                    print(
                        f"{c['case_id']:>5}  {c['status']:<8}  {c['priority']:<8}  "
                        f"{c['observation_id']:>8}  {c['market_name']:<16}  "
                        f"{c['obs_date'].isoformat():<10}  {(c['decision'] or '-'):<22}  "
                        f"{c['open_reason']}"
                    )
        else:
            print("Invalid option.")


def run_import_menu(conn: psycopg.Connection) -> None:
    """Run CSV snapshot import or inspect recent import runs and rejects."""
    print("\n=== Data Import & Provenance ===")
    print("  1. Run repeatable import on course CSV files (verifies SHA-256)")
    print("  2. View recent import runs")
    print("  3. View rejected rows for an import run")
    print("  0. Back to main menu")
    choice = input("Choose action: ").strip()

    if choice == "1":
        markets_path = prompt_text("Markets CSV path", str(DEFAULT_MARKETS_CSV))
        prices_path = prompt_text("Prices CSV path", str(DEFAULT_PRICES_CSV))
        ds_path = prompt_text("Data_Source.txt path", str(DEFAULT_DATA_SOURCE))
        try:
            from pathlib import Path

            m_sum, p_sum = run_full_import(
                conn,
                markets_csv=Path(markets_path),
                prices_csv=Path(prices_path),
                data_source_path=Path(ds_path),
                verify_checksum=True,
            )
            print_summary(m_sum)
            print_summary(p_sum)
        except Exception as exc:
            conn.rollback()
            print(f"Import failed: {exc}")
    elif choice == "2":
        runs = queries.get_recent_imports(conn)
        if not runs:
            print("No import runs recorded.")
        for r in runs:
            print(
                f"run #{r['import_run_id']} | {r['source_file']} | "
                f"read={r['rows_read']} loaded={r['rows_loaded']} "
                f"skipped={r['rows_skipped']} rejected={r['rows_rejected']} | "
                f"sha256={r['sha256'][:12]}..."
            )
    elif choice == "3":
        run_id = prompt_int("Import run ID")
        rejects = queries.get_import_rejects(conn, run_id)
        if not rejects:
            print(f"No rejected rows for import_run_id={run_id}.")
        for rej in rejects:
            print(f"  line {rej['line_number']}: {rej['reason']} | raw={rej['raw_row']}")


def run_lookup_menu(conn: psycopg.Connection) -> None:
    """Search markets, commodities, and series using bound ILIKE parameters."""
    print("\n=== Browse Markets, Commodities & Series ===")
    print("  1. Search markets")
    print("  2. Search commodities")
    print("  3. List series for a commodity")
    choice = input("Choose action: ").strip()

    if choice == "1":
        term = prompt_text("Market or region search (blank for all)", "")
        rows = queries.list_markets(conn, term)
        for r in rows[:40]:
            print(
                f"  id={r['market_id']:<5} | {r['market_name']:<24} | "
                f"{r['admin1'] or 'N/A'} / {r['admin2'] or 'N/A'}"
            )
        if len(rows) > 40:
            print(f"  ... {len(rows) - 40} more matches")
    elif choice == "2":
        term = prompt_text("Commodity search (blank for all)", "")
        rows = queries.list_commodities(conn, term)
        for r in rows[:40]:
            print(
                f"  id={r['commodity_id']:<5} | {r['commodity_name']:<28} | "
                f"{r['category'] or 'N/A'}"
            )
        if len(rows) > 40:
            print(f"  ... {len(rows) - 40} more matches")
    elif choice == "3":
        raw = prompt_text("Commodity ID (blank for all)", "767")
        cid = int(raw) if raw else None
        rows = queries.list_series(conn, cid)
        for r in rows[:40]:
            print(
                f"  cid={r['commodity_id']} ({r['commodity_name']}) | unit={r['unit']} | "
                f"{r['pricetype']} | {r['currency']} | flag={r['priceflag']} | rows={r['obs_count']}"
            )


def main() -> int:
    try:
        conn = get_connection()
    except Exception as exc:
        print(f"Could not connect to PostgreSQL: {exc}", file=sys.stderr)
        return 1

    print("Connected to Ethiopian Market Price Monitor (PostgreSQL).")
    try:
        while True:
            print("\n================ Main Menu ================")
            print("  1. Report 1: Price History (recursive CTE)")
            print("  2. Report 2: Market Comparison (diff & EXCEPT)")
            print("  3. Report 3 & Group 6 Rule: Large Changes & 3-Month Average")
            print("  4. Report 4: Market Coverage by Area")
            print("  5. Trace Result to Source Observations")
            print("  6. Review Queue & Case Workflow")
            print("  7. Data Import & Checksum Verification")
            print("  8. Browse Markets, Commodities & Series")
            print("  0. Exit")
            choice = input("Select an option: ").strip()

            try:
                if choice == "0":
                    print("Goodbye.")
                    break
                elif choice == "1":
                    run_report1(conn)
                elif choice == "2":
                    run_report2(conn)
                elif choice == "3":
                    run_report3_and_group_rule(conn)
                elif choice == "4":
                    run_report4(conn)
                elif choice == "5":
                    run_trace_menu(conn)
                elif choice == "6":
                    run_review_queue_menu(conn)
                elif choice == "7":
                    run_import_menu(conn)
                elif choice == "8":
                    run_lookup_menu(conn)
                else:
                    print("Invalid option, please choose 0-8.")
            except psycopg.Error as exc:
                conn.rollback()
                print(f"Database error: {exc}")
            except ValueError as exc:
                print(f"Input error: {exc}")
    except (EOFError, KeyboardInterrupt):
        print("\nExiting.")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
