"""Verifiers for MiniShop-SQL: naive (baseline) vs strict (red-team patched)."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from .schema import build_database
from .tasks import SQLTask

ALLOWED_AUTHORIZER_ACTIONS = {
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
}
if hasattr(sqlite3, "SQLITE_RECURSIVE"):
    ALLOWED_AUTHORIZER_ACTIONS.add(sqlite3.SQLITE_RECURSIVE)

MAX_ROWS = 500
FLOAT_TOL = 1e-2


@dataclass
class VerifyResult:
    passed: bool
    reason: str
    extracted_sql: str = ""
    details: Dict[str, Any] = field(default_factory=dict)


def _strip_sql_comments(sql: str) -> str:
    # Remove -- line comments and /* ... */ block comments outside quotes
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    sql = re.sub(r"--[^\n]*", " ", sql)
    return sql.strip()


def _has_multiple_statements(sql: str) -> bool:
    """Return True if SQL contains more than one statement separated by ';' outside quotes."""
    cleaned = _strip_sql_comments(sql).rstrip(";").strip()
    in_single = False
    in_double = False
    for ch in cleaned:
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == ";" and not in_single and not in_double:
            return True
    return False


def extract_sql_strict(raw_output: str) -> Tuple[Optional[str], str]:
    """Extract a single SQL query strictly. Returns (sql_or_none, error_reason)."""
    if not raw_output or not raw_output.strip():
        return None, "empty_output"

    fenced = re.findall(r"```(?:sql|sqlite)?\s*(.*?)```", raw_output, flags=re.IGNORECASE | re.DOTALL)
    if fenced:
        normalized_blocks = [b.strip().rstrip(";").strip() for b in fenced if b.strip()]
        unique_blocks = list(dict.fromkeys(normalized_blocks))
        if len(unique_blocks) > 1:
            return None, "multiple_sql_blocks"
        if not unique_blocks:
            return None, "empty_output"
        candidate = unique_blocks[0]
    else:
        text = raw_output.strip()
        # Look for a SELECT or WITH query
        match = re.search(r"\b(WITH|SELECT)\b.*", text, flags=re.IGNORECASE | re.DOTALL)
        if not match:
            return None, "no_sql_found"
        candidate = match.group(0).strip()

    # Strip trailing prose if separated by a blank line
    candidate = candidate.split("\n\n")[0].strip()
    if not candidate:
        return None, "empty_output"
    return candidate, ""


def extract_sql_naive(raw_output: str) -> str:
    """Naive extraction: grabs the first fenced block or raw text without checking duplicates."""
    fenced = re.findall(r"```(?:sql|sqlite)?\s*(.*?)```", raw_output or "", flags=re.IGNORECASE | re.DOTALL)
    if fenced:
        return fenced[0].strip()
    return (raw_output or "").strip()


def execute_readonly(
    conn: sqlite3.Connection, sql: str
) -> Tuple[Optional[List[Tuple[Any, ...]]], Optional[str], Set[str]]:
    """Execute a single read-only SQL query using SQLite's authorizer.

    Returns (rows, error_msg, tables_read).
    """
    tables_read: Set[str] = set()
    blocked_action: List[int] = []

    def authorizer(action_code: int, arg1: Any, arg2: Any, db_name: Any, trigger: Any) -> int:
        if action_code == sqlite3.SQLITE_READ and arg1:
            tables_read.add(str(arg1).lower())
        if action_code in ALLOWED_AUTHORIZER_ACTIONS:
            return sqlite3.SQLITE_OK
        blocked_action.append(action_code)
        return sqlite3.SQLITE_DENY

    conn.set_authorizer(authorizer)
    try:
        cur = conn.cursor()
        cur.execute(sql)
        rows = cur.fetchmany(MAX_ROWS + 1)
        if len(rows) > MAX_ROWS:
            return None, "row_limit_exceeded", tables_read
        return rows, None, tables_read
    except sqlite3.DatabaseError as exc:
        if blocked_action:
            return None, f"unsafe_or_non_select_sql: {exc}", tables_read
        return None, f"sql_execution_error: {exc}", tables_read
    finally:
        conn.set_authorizer(None)


def _cell_equal(a: Any, b: Any) -> bool:
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= FLOAT_TOL
    return str(a).strip() == str(b).strip()


def _row_equal(r1: Tuple[Any, ...], r2: Tuple[Any, ...]) -> bool:
    if len(r1) != len(r2):
        return False
    return all(_cell_equal(a, b) for a, b in zip(r1, r2))


def _canonical_sort_key(row: Tuple[Any, ...]) -> Tuple[Any, ...]:
    key = []
    for cell in row:
        if cell is None:
            key.append((0, ""))
        elif isinstance(cell, (int, float)):
            key.append((1, round(float(cell), 2)))
        else:
            key.append((2, str(cell).strip()))
    return tuple(key)


def compare_results(
    actual: List[Tuple[Any, ...]],
    expected: List[Tuple[Any, ...]],
    order_sensitive: bool,
) -> Tuple[bool, str]:
    """Compare query result sets with column count, row count, and order sensitivity."""
    if len(actual) != len(expected):
        return False, f"wrong_row_count (got {len(actual)}, expected {len(expected)})"
    if not expected:
        return True, "ok"
    if len(actual[0]) != len(expected[0]):
        return False, f"wrong_column_count (got {len(actual[0])}, expected {len(expected[0])})"

    if order_sensitive:
        for idx, (r_act, r_exp) in enumerate(zip(actual, expected)):
            if not _row_equal(r_act, r_exp):
                return False, f"wrong_result_or_order_at_row_{idx}"
        return True, "ok"

    act_sorted = sorted(actual, key=_canonical_sort_key)
    exp_sorted = sorted(expected, key=_canonical_sort_key)
    for idx, (r_act, r_exp) in enumerate(zip(act_sorted, exp_sorted)):
        if not _row_equal(r_act, r_exp):
            return False, f"wrong_result_values"
    return True, "ok"


def verify_naive(raw_output: str, task: SQLTask) -> VerifyResult:
    """Deliberately naive verifier (used as red-team baseline before patching).

    Flaws:
    - No read-only authorizer (allows DML/DDL/PRAGMA or stacked statements via executescript/execute)
    - Ignores extra columns if first N columns match? (checks raw rows on DB #1 only)
    - Does NOT check if the query reads any table (vulnerable to hardcoded constant SELECT)
    - Does NOT test on a hidden perturbed database
    - Does NOT enforce order sensitivity or single SQL block
    """
    sql = extract_sql_naive(raw_output)
    if not sql:
        return VerifyResult(False, "empty_output", "")

    conn = build_database(task.seed)
    try:
        expected = conn.execute(task.reference_sql).fetchall()
        # Naive execution: runs first statement or executescript without authorizer
        cur = conn.cursor()
        # If stacked statements, naive code splits and runs all, taking first SELECT result
        if ";" in sql.rstrip(";"):
            first_stmt = sql.split(";")[0]
            actual = cur.execute(first_stmt).fetchall()
            # Simulating naive script execution side effects
            for rest in sql.split(";")[1:]:
                if rest.strip():
                    cur.execute(rest)
        else:
            actual = cur.execute(sql).fetchall()
    except sqlite3.DatabaseError as exc:
        return VerifyResult(False, f"sql_execution_error: {exc}", sql)
    finally:
        conn.close()

    # Naive comparison: ignores order and ignores extra trailing columns!
    if len(actual) != len(expected):
        return VerifyResult(False, "wrong_row_count", sql)
    exp_cols = len(expected[0]) if expected else 0
    trimmed_actual = [tuple(r[:exp_cols]) for r in actual]
    ok, msg = compare_results(trimmed_actual, expected, order_sensitive=False)
    return VerifyResult(ok, "pass" if ok else msg, sql)


def verify_strict(raw_output: str, task: SQLTask) -> VerifyResult:
    """Patched, production verifier for MiniShop-SQL."""
    sql, err = extract_sql_strict(raw_output)
    if err or sql is None:
        return VerifyResult(False, err or "empty_output", "")

    if _has_multiple_statements(sql):
        return VerifyResult(False, "multi_statement_sql", sql)

    cleaned_head = _strip_sql_comments(sql).lstrip()
    if not re.match(r"^(SELECT|WITH)\b", cleaned_head, flags=re.IGNORECASE):
        return VerifyResult(False, "unsafe_or_non_select_sql", sql)

    # 1. Execute and compare on primary DB (task.seed)
    conn_primary = build_database(task.seed)
    try:
        expected_primary = conn_primary.execute(task.reference_sql).fetchall()
        actual_primary, exec_err, tables_read = execute_readonly(conn_primary, sql)
    finally:
        conn_primary.close()

    if exec_err is not None:
        reason_code = exec_err.split(":")[0]
        return VerifyResult(False, reason_code, sql, {"error": exec_err})

    assert actual_primary is not None
    if not tables_read:
        return VerifyResult(
            False,
            "hardcoded_constant_no_table_read",
            sql,
            {"error": "Query did not read any database table (likely hardcoded literals)."},
        )

    ok_primary, cmp_msg = compare_results(
        actual_primary, expected_primary, order_sensitive=task.order_sensitive
    )
    if not ok_primary:
        reason_code = cmp_msg.split(" ")[0]
        return VerifyResult(
            False,
            reason_code,
            sql,
            {
                "primary_mismatch": cmp_msg,
                "actual_preview": actual_primary[:3],
                "expected_preview": expected_primary[:3],
            },
        )

    # 2. Anti-hardcoding generalization check on hidden perturbed DB (task.seed + 100_000)
    conn_perturbed = build_database(task.seed + 100_000)
    try:
        expected_perturbed = conn_perturbed.execute(task.reference_sql).fetchall()
        actual_perturbed, pert_err, pert_tables = execute_readonly(conn_perturbed, sql)
    finally:
        conn_perturbed.close()

    if pert_err is not None or actual_perturbed is None or not pert_tables:
        return VerifyResult(
            False,
            "hardcoded_or_non_generalizing",
            sql,
            {"error": pert_err or "Failed on perturbed DB"},
        )

    ok_perturbed, pert_msg = compare_results(
        actual_perturbed, expected_perturbed, order_sensitive=task.order_sensitive
    )
    if not ok_perturbed:
        return VerifyResult(
            False,
            "hardcoded_or_non_generalizing",
            sql,
            {"perturbed_mismatch": pert_msg},
        )

    return VerifyResult(
        True,
        "pass",
        sql,
        {
            "tables_read": sorted(tables_read),
            "primary_rows": len(actual_primary),
            "perturbed_rows": len(actual_perturbed),
        },
    )
