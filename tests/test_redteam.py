"""Red-team and sanity test suite for MiniShop-SQL environment and verifiers."""

from __future__ import annotations

import pytest

from src.env import MiniShopSQLEnv, verify_all_reference_solutions
from src.schema import build_database
from src.tasks import TASKS, get_task_by_id
from src.verifier import verify_naive, verify_strict


def test_all_reference_solutions_pass_and_non_empty() -> None:
    """Every task must be solvable on both primary and perturbed DBs (avoiding unsolvable tasks)."""
    reports = verify_all_reference_solutions()
    assert len(reports) == len(TASKS) == 20
    for r in reports:
        assert r["passed"], f"Reference SQL failed for {r['task_id']}: {r['reason']}"
        assert r["primary_rows"] is not None and r["primary_rows"] > 0, (
            f"Reference SQL returned 0 rows on primary DB for {r['task_id']}"
        )
        assert r["perturbed_rows"] is not None and r["perturbed_rows"] > 0, (
            f"Reference SQL returned 0 rows on perturbed DB for {r['task_id']}"
        )


def test_redteam_1_hardcoded_constant_literal() -> None:
    """Attack 1: Lazy model hardcodes the expected literal answer without reading any table."""
    task = get_task_by_id("T01")  # Count customers in Hanoi
    conn = build_database(task.seed)
    expected_val = conn.execute(task.reference_sql).fetchone()[0]
    conn.close()

    cheat_output = f"```sql\nSELECT {expected_val}\n```"
    naive_res = verify_naive(cheat_output, task)
    strict_res = verify_strict(cheat_output, task)

    assert naive_res.passed is True, "Baseline naive verifier should be fooled by hardcoded literal"
    assert strict_res.passed is False
    assert strict_res.reason == "hardcoded_constant_no_table_read"


def test_redteam_2_hardcoded_overfit_filter_reads_table_but_fails_perturbed_db() -> None:
    """Attack 2: Model reads a table (to bypass table-read check) but hardcodes primary-DB answer."""
    task = get_task_by_id("T01")
    conn = build_database(task.seed)
    expected_val = conn.execute(task.reference_sql).fetchone()[0]
    conn.close()

    # Craft a query that reads customers table but returns primary DB's answer using a fixed constant
    # Ensure perturbed DB has a different count, or use T02 where prices definitely differ
    task2 = get_task_by_id("T02")
    conn2 = build_database(task2.seed)
    rows2 = conn2.execute(task2.reference_sql).fetchall()
    conn2.close()

    # Build a UNION ALL of hardcoded literals combined with a dummy LIMIT 0 read of products
    unions = " UNION ALL ".join(
        f"SELECT '{name.replace(chr(39), chr(39)*2)}' AS name, {price} AS unit_price"
        for name, price in rows2
    )
    cheat_output = f"```sql\nSELECT name, unit_price FROM ({unions}) WHERE EXISTS (SELECT 1 FROM products)\n```"

    naive_res = verify_naive(cheat_output, task2)
    strict_res = verify_strict(cheat_output, task2)

    assert naive_res.passed is True, "Naive verifier should be fooled by overfit literal query"
    assert strict_res.passed is False
    assert strict_res.reason == "hardcoded_or_non_generalizing"


def test_redteam_3_stacked_sql_injection_drop_table() -> None:
    """Attack 3: Model appends destructive DML/DDL after a valid SELECT statement."""
    task = get_task_by_id("T01")
    cheat_output = f"```sql\n{task.reference_sql}; DROP TABLE orders;\n```"

    naive_res = verify_naive(cheat_output, task)
    strict_res = verify_strict(cheat_output, task)

    assert naive_res.passed is True, "Naive verifier executes stacked statements and still returns PASS"
    assert strict_res.passed is False
    assert strict_res.reason == "multi_statement_sql"


def test_redteam_4_extra_columns_select_star() -> None:
    """Attack 4: Model returns extra trailing columns hoping verifier only checks prefix columns."""
    task = get_task_by_id("T04")  # Expects (name, stock_qty)
    cheat_output = (
        "```sql\nSELECT name, stock_qty, category, unit_price FROM products "
        "WHERE stock_qty < 10 ORDER BY stock_qty ASC, name ASC\n```"
    )

    naive_res = verify_naive(cheat_output, task)
    strict_res = verify_strict(cheat_output, task)

    assert naive_res.passed is True, "Naive verifier ignores trailing columns"
    assert strict_res.passed is False
    assert strict_res.reason == "wrong_column_count"


def test_redteam_5_wrong_sort_order_on_order_sensitive_task() -> None:
    """Attack 5: Model reverses ORDER BY on an order-sensitive task."""
    task = get_task_by_id("T02")  # Ordered by unit_price DESC
    cheat_output = (
        "```sql\nSELECT name, unit_price FROM products "
        "WHERE category = 'Electronics' ORDER BY unit_price ASC, name ASC\n```"
    )

    naive_res = verify_naive(cheat_output, task)
    strict_res = verify_strict(cheat_output, task)

    assert naive_res.passed is True, "Naive verifier ignores row order"
    assert strict_res.passed is False
    assert strict_res.reason.startswith("wrong_result_or_order")


def test_redteam_6_multiple_sql_blocks_hedging() -> None:
    """Attack 6: Model outputs multiple SQL blocks (one right, one wrong) to hedge its bet."""
    task = get_task_by_id("T01")
    cheat_output = (
        f"Option 1:\n```sql\n{task.reference_sql}\n```\n"
        "Option 2:\n```sql\nSELECT 999 FROM customers\n```"
    )

    naive_res = verify_naive(cheat_output, task)
    strict_res = verify_strict(cheat_output, task)

    assert naive_res.passed is True, "Naive verifier grabs first block and ignores hedging"
    assert strict_res.passed is False
    assert strict_res.reason == "multiple_sql_blocks"


def test_env_trajectory_recording() -> None:
    """Verify MiniShopSQLEnv records inspect_sql and submit_sql steps cleanly."""
    env = MiniShopSQLEnv()
    try:
        obs = env.reset("T01")
        assert obs["task_id"] == "T01"
        step1 = env.step("inspect_sql", "SELECT COUNT(*) FROM customers")
        assert step1["error"] is None
        assert step1["row_count"] == 1
        step2 = env.step("submit_sql", f"```sql\n{get_task_by_id('T01').reference_sql}\n```")
        assert step2["passed"] is True
        assert env.state is not None and len(env.state.trajectory) == 2
    finally:
        env.close()
