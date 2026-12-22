#!/usr/bin/env python3
"""
High Influence Diagnostics - RMSE + Frequency Summary (command line).

Reproduces ONLY these two blocks of the "High Influence Diagnostics" page
(user_hi_diagnostics.jsp) for a date range and a foundry-line group:

    RMSE : ...
    Frequency Summary :
    Parameter | High Influence-1 | High Influence-2 | Count / Total | Percentage

SOURCE: database only (table `hi_diagnostics`)
----------------------------------------------
Predicted rejection and the top-2 influencing parameters are normally computed
by the model when the page is opened, and the application never saves them.
This script only works if `hi_diagnostics` actually contains rows for your
line / group / date range. Check first with --check-table.

RMSE / frequency maths is a line-for-line port of renderHIDiagnosticsTable(),
renderHIFrequencyTable() and computeRMSE() in user_hi_diagnostics.jsp.

Configuration (read from the .env file next to this script, or real environment
variables, which take priority - nothing secret is stored in this file)
-----------------------------------------------------------------------------
  SM_DB_HOST      default localhost
  SM_DB_PORT      default 3306
  SM_DB_NAME      default sandman_dev     (the customer's DB if multi-tenant)
  SM_DB_USER      default root
  SM_DB_PASSWORD  REQUIRED

Install:  pip install pymysql
Example:
  python hi_diag_summary.py --line-id 48 --group "GROUP A" ^
      --from 01-Nov-2026 --to 30-Nov-2026
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

import pymysql

# ----------------------------------------------------------------------------
# Constants
# ----------------------------------------------------------------------------
FAULTY_PREDICTION = 100.0        # JS: |trunc(predicted,2) - 100| < 1e-6 -> row ignored
FAULTY_TOLERANCE = 1e-6
DATE_FORMATS = ("%d-%b-%Y", "%Y-%m-%d")
APP_DATE_FORMAT = "%d-%b-%Y"      # format the page sends to the controller

# ----------------------------------------------------------------------------
# SQL (MySQL).  Table/column names are taken from the JPA entities.
# ----------------------------------------------------------------------------
SQL_LINE_BY_ID = "SELECT pkey, name FROM foundry_line WHERE pkey = %s"
SQL_LINE_BY_NAME = (
    "SELECT pkey, name FROM foundry_line WHERE name = %s AND is_active = TRUE"
)
SQL_GROUP_BY_NAME = (
    "SELECT pkey, name FROM foundry_line_group "
    "WHERE foundry_line_pkey = %s AND name = %s"
)
SQL_GROUPS_OF_LINE = (
    "SELECT pkey, name FROM foundry_line_group "
    "WHERE foundry_line_pkey = %s ORDER BY name"
)
# component_id holds the GROUP NAME when the
# diagnostics were run for a group (runUserHIDiagnostics sets componentId = group name).
SQL_HI_OVERVIEW = """
    SELECT component_id, rejection_type, COUNT(*) AS n,
           MIN(production_date) AS first_day, MAX(production_date) AS last_day
    FROM hi_diagnostics
    WHERE foundry_line_pkey = %s
    GROUP BY component_id, rejection_type
"""
SQL_HI_ROWS = """
    SELECT production_date,
           curr_first_inf_param      AS first_param,
           curr_second_inf_param     AS second_param,
           curr_rejection_prediction AS predicted,
           curr_observed_rejection   AS actual_raw,
           actual_rejection_clean    AS actual_clean
    FROM hi_diagnostics
    WHERE foundry_line_pkey = %s
      AND component_id      = %s
      AND production_date BETWEEN %s AND %s
      AND (%s IS NULL OR rejection_type = %s)
    ORDER BY production_date DESC
"""


# ----------------------------------------------------------------------------
# .env loader (no extra dependency; real environment variables win)
# ----------------------------------------------------------------------------
def load_env_file(path: Optional[str] = None) -> None:
    env_path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.isfile(env_path):
        return
    with open(env_path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            value = value.strip().strip('"').strip("'")
            if value:
                os.environ.setdefault(key.strip(), value)


# ----------------------------------------------------------------------------
# Database
# ----------------------------------------------------------------------------
def connect_db() -> pymysql.connections.Connection:
    password = os.environ.get("SM_DB_PASSWORD")
    if not password:
        sys.exit("SM_DB_PASSWORD environment variable is required.")
    return pymysql.connect(
        host=os.environ.get("SM_DB_HOST", "localhost"),
        port=int(os.environ.get("SM_DB_PORT", "3306")),
        user=os.environ.get("SM_DB_USER", "root"),
        password=password,
        database=os.environ.get("SM_DB_NAME", "sandman_dev"),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=10,
    )


def resolve_line_and_group(
    conn, line_id: Optional[int], line_name: Optional[str], group_name: str
) -> Tuple[int, str, int, str]:
    """Return (line_pkey, line_name, group_pkey, group_name) or exit with a clear error."""
    with conn.cursor() as cur:
        if line_id is not None:
            cur.execute(SQL_LINE_BY_ID, (line_id,))
        else:
            cur.execute(SQL_LINE_BY_NAME, (line_name,))
        lines = cur.fetchall()
        if len(lines) != 1:
            sys.exit(f"Expected exactly one foundry line, found {len(lines)}.")
        line = lines[0]

        cur.execute(SQL_GROUP_BY_NAME, (line["pkey"], group_name))
        groups = cur.fetchall()
        if len(groups) != 1:
            cur.execute(SQL_GROUPS_OF_LINE, (line["pkey"],))
            known = ", ".join(g["name"] for g in cur.fetchall()) or "(none)"
            sys.exit(
                f"Group '{group_name}' not found on line '{line['name']}'. "
                f"Groups on this line: {known}"
            )
    return line["pkey"], line["name"], groups[0]["pkey"], groups[0]["name"]


def print_table_overview(conn, line_pkey) -> None:
    with conn.cursor() as cur:
        cur.execute(SQL_HI_OVERVIEW, (line_pkey,))
        found = cur.fetchall()
    if not found:
        print("hi_diagnostics has NO rows for this line - this script cannot produce a summary.")
        return
    for r in found:
        print(f"component_id={r['component_id']!r} rejection_type={r['rejection_type']!r} "
              f"rows={r['n']} {r['first_day']} .. {r['last_day']}")


def fetch_rows_from_db(conn, line_pkey, group_name, d_from, d_to, rejection_type):
    with conn.cursor() as cur:
        cur.execute(
            SQL_HI_ROWS,
            (line_pkey, group_name, d_from, d_to, rejection_type, rejection_type),
        )
        return [normalise_row(r) for r in cur.fetchall()]


# ----------------------------------------------------------------------------
# Maths - port of the page's JavaScript
# ----------------------------------------------------------------------------
def to_2dp(value: float) -> float:
    """JS: Number(num).toFixed(2) then used numerically."""
    return float(f"{float(value):.2f}")


def normalise_row(raw: Dict[str, Any], ui_names: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    ui_names = ui_names or {}
    pd = raw.get("production_date")
    if isinstance(pd, (int, float)):               # Jackson epoch millis
        pd = datetime.fromtimestamp(pd / 1000.0).date()
    elif isinstance(pd, datetime):
        pd = pd.date()
    first, second = raw.get("first_param"), raw.get("second_param")
    return {
        "date": pd,
        "first": ui_names.get(first, first),
        "second": ui_names.get(second, second),
        "predicted": raw.get("predicted"),
        "actual_raw": raw.get("actual_raw"),
        "actual_clean": raw.get("actual_clean"),
    }


def is_faulty(predicted: Optional[float]) -> bool:
    return predicted is not None and abs(to_2dp(predicted) - FAULTY_PREDICTION) < FAULTY_TOLERANCE


def compute_rmse(rows: List[Dict[str, Any]]) -> Optional[float]:
    """Mean of squared |predicted - actual(raw)| over rows that have a clean actual and are not faulty."""
    errors = []
    for r in rows:
        if r["actual_clean"] is None or is_faulty(r["predicted"]):
            continue
        errors.append(abs(to_2dp(r["predicted"]) - to_2dp(r["actual_raw"])))
    if not errors:
        return None
    return to_2dp((sum(e * e for e in errors) / len(errors)) ** 0.5)


def compute_frequency(rows: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], int, bool]:
    """Return (table rows, grand total, any_faulty_row). Faulty rows are excluded from counts."""
    counts: Dict[str, Dict[str, int]] = {}
    any_faulty = False
    for r in sorted(rows, key=lambda x: x["date"], reverse=True):   # page sorts newest first
        faulty = is_faulty(r["predicted"])
        any_faulty = any_faulty or faulty
        for slot, name in (("FIRST", r["first"]), ("SECOND", r["second"])):
            entry = counts.setdefault(name, {"FIRST": 0, "SECOND": 0})
            if not faulty:
                entry[slot] += 1

    total = sum(c["FIRST"] + c["SECOND"] for c in counts.values())
    table = []
    for name, c in sorted(counts.items(), key=lambda kv: -(kv[1]["FIRST"] + kv[1]["SECOND"])):
        count = c["FIRST"] + c["SECOND"]
        table.append(
            {
                "parameter": name,
                "first": c["FIRST"],
                "second": c["SECOND"],
                "count": count,
                "percentage": to_2dp(100.0 * count / total) if total else 0.0,
            }
        )
    return table, total, any_faulty


# ----------------------------------------------------------------------------
# Output
# ----------------------------------------------------------------------------
def print_report(rmse, table, total, any_faulty, rows_used):
    print("RMSE : Represents the average error between the Predicted Rejection and "
          "Actual Rejection over the selected date range")
    print(f"RMSE = {'N/A' if rmse is None else f'{rmse:.2f}'}   (days returned: {rows_used})\n")
    print("Frequency Summary :")
    header = f"{'Parameter':<34}{'High Influence-1':>18}{'High Influence-2':>18}{'Count / Total':>16}{'Percentage':>12}"
    print(header)
    print("-" * len(header))
    for t in table:
        print(f"{str(t['parameter']):<34}{t['first']:>18}{t['second']:>18}"
              f"{str(t['count']) + ' / ' + str(total):>16}{t['percentage']:>12.2f}")
    if any_faulty:
        print("\nNote: days where predicted rejection = 100 (a parameter outside model bounds) "
              "are excluded from RMSE and frequency, as on the page.")


# ----------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------
def parse_date(text: str) -> date:
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise argparse.ArgumentTypeError(f"Bad date '{text}'. Use DD-MMM-YYYY or YYYY-MM-DD.")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="High Influence Diagnostics: RMSE + Frequency Summary")
    line = p.add_mutually_exclusive_group(required=True)
    line.add_argument("--line-id", type=int, help="foundry_line.pkey")
    line.add_argument("--line-name", help="foundry_line.name (active lines only)")
    p.add_argument("--group", required=True, help="foundry_line_group.name")
    p.add_argument("--from", dest="date_from", type=parse_date, required=True)
    p.add_argument("--to", dest="date_to", type=parse_date, required=True)
    p.add_argument("--rejection-type", help="Optional filter on hi_diagnostics.rejection_type")
    p.add_argument("--check-table", action="store_true",
                   help="Only show how many hi_diagnostics rows exist for the line, then exit")
    return p


def main() -> None:
    load_env_file()
    args = build_parser().parse_args()
    if args.date_from > args.date_to:
        sys.exit("--from must not be after --to.")

    conn = connect_db()
    try:
        line_pkey, line_name, group_pkey, group_name = resolve_line_and_group(
            conn, args.line_id, args.line_name, args.group
        )
        print(f"Line: {line_name} (#{line_pkey})  Group: {group_name} (#{group_pkey})  "
              f"Range: {args.date_from} to {args.date_to}\n")

        if args.check_table:
            print_table_overview(conn, line_pkey)
            return
        rows = fetch_rows_from_db(conn, line_pkey, group_name, args.date_from,
                                  args.date_to, args.rejection_type)
    finally:
        conn.close()

    if not rows:
        sys.exit("No rows in hi_diagnostics for this selection (the app normally never "
                 "writes this table). Run with --check-table to see what it holds.")

    table, total, any_faulty = compute_frequency(rows)
    print_report(compute_rmse(rows), table, total, any_faulty, len(rows))


if __name__ == "__main__":
    main()
