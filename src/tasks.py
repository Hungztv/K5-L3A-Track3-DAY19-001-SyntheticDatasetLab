"""Task suite for MiniShop-SQL across easy, medium, and hard tiers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List


@dataclass(frozen=True)
class SQLTask:
    task_id: str
    seed: int
    difficulty: str  # "easy" | "medium" | "hard"
    question: str
    expected_columns: List[str]
    order_sensitive: bool
    reference_sql: str


TASKS: List[SQLTask] = [
    # --- EASY (6 tasks): single-table filters, counts, aggregates ---
    SQLTask(
        task_id="T01",
        seed=101,
        difficulty="easy",
        question="Count how many customers live in 'Hanoi'. Return a single column.",
        expected_columns=["customer_count"],
        order_sensitive=False,
        reference_sql="SELECT COUNT(*) AS customer_count FROM customers WHERE city = 'Hanoi'",
    ),
    SQLTask(
        task_id="T02",
        seed=102,
        difficulty="easy",
        question="List the name and unit_price of all products in the 'Electronics' category, ordered by unit_price descending.",
        expected_columns=["name", "unit_price"],
        order_sensitive=True,
        reference_sql=(
            "SELECT name, unit_price FROM products "
            "WHERE category = 'Electronics' ORDER BY unit_price DESC, name ASC"
        ),
    ),
    SQLTask(
        task_id="T03",
        seed=103,
        difficulty="easy",
        question="Count how many orders have status = 'completed' in the year 2025 (order_date >= '2025-01-01' and order_date < '2026-01-01'). Return a single column.",
        expected_columns=["completed_2025"],
        order_sensitive=False,
        reference_sql=(
            "SELECT COUNT(*) AS completed_2025 FROM orders "
            "WHERE status = 'completed' AND order_date >= '2025-01-01' AND order_date < '2026-01-01'"
        ),
    ),
    SQLTask(
        task_id="T04",
        seed=104,
        difficulty="easy",
        question="Find the product name and stock_qty for all products with stock_qty < 10, ordered by stock_qty ascending, then name ascending.",
        expected_columns=["name", "stock_qty"],
        order_sensitive=True,
        reference_sql=(
            "SELECT name, stock_qty FROM products "
            "WHERE stock_qty < 10 ORDER BY stock_qty ASC, name ASC"
        ),
    ),
    SQLTask(
        task_id="T05",
        seed=105,
        difficulty="easy",
        question="Return each product category and the average unit_price in that category, rounded to 2 decimal places.",
        expected_columns=["category", "avg_price"],
        order_sensitive=False,
        reference_sql=(
            "SELECT category, ROUND(AVG(unit_price), 2) AS avg_price "
            "FROM products GROUP BY category"
        ),
    ),
    SQLTask(
        task_id="T06",
        seed=106,
        difficulty="easy",
        question="Return each customer tier and the number of customers in that tier.",
        expected_columns=["tier", "customer_count"],
        order_sensitive=False,
        reference_sql="SELECT tier, COUNT(*) AS customer_count FROM customers GROUP BY tier",
    ),
    # --- MEDIUM (8 tasks): JOINs, GROUP BY, HAVING, ORDER BY + LIMIT ---
    SQLTask(
        task_id="T07",
        seed=201,
        difficulty="medium",
        question="Calculate total revenue (SUM(quantity * unit_price)) for each order status by joining orders and order_items. Return status and total_revenue.",
        expected_columns=["status", "total_revenue"],
        order_sensitive=False,
        reference_sql=(
            "SELECT o.status, ROUND(SUM(oi.quantity * oi.unit_price), 2) AS total_revenue "
            "FROM orders o JOIN order_items oi ON o.order_id = oi.order_id "
            "GROUP BY o.status"
        ),
    ),
    SQLTask(
        task_id="T08",
        seed=202,
        difficulty="medium",
        question="Find the top 3 customers by total spending on 'completed' orders. Return customer name and total_spent, ordered by total_spent descending.",
        expected_columns=["name", "total_spent"],
        order_sensitive=True,
        reference_sql=(
            "SELECT c.name, ROUND(SUM(oi.quantity * oi.unit_price), 2) AS total_spent "
            "FROM customers c "
            "JOIN orders o ON c.customer_id = o.customer_id "
            "JOIN order_items oi ON o.order_id = oi.order_id "
            "WHERE o.status = 'completed' "
            "GROUP BY c.customer_id, c.name "
            "ORDER BY total_spent DESC, c.name ASC LIMIT 3"
        ),
    ),
    SQLTask(
        task_id="T09",
        seed=203,
        difficulty="medium",
        question="For each product category, compute the total quantity sold across 'completed' orders. Return category and total_qty.",
        expected_columns=["category", "total_qty"],
        order_sensitive=False,
        reference_sql=(
            "SELECT p.category, SUM(oi.quantity) AS total_qty "
            "FROM products p "
            "JOIN order_items oi ON p.product_id = oi.product_id "
            "JOIN orders o ON oi.order_id = o.order_id "
            "WHERE o.status = 'completed' "
            "GROUP BY p.category"
        ),
    ),
    SQLTask(
        task_id="T10",
        seed=204,
        difficulty="medium",
        question="List the city and number of 'completed' orders placed by customers from each city.",
        expected_columns=["city", "completed_orders"],
        order_sensitive=False,
        reference_sql=(
            "SELECT c.city, COUNT(o.order_id) AS completed_orders "
            "FROM customers c JOIN orders o ON c.customer_id = o.customer_id "
            "WHERE o.status = 'completed' "
            "GROUP BY c.city"
        ),
    ),
    SQLTask(
        task_id="T11",
        seed=205,
        difficulty="medium",
        question="Find customers who have placed at least 3 orders (of any status). Return customer name and order_count.",
        expected_columns=["name", "order_count"],
        order_sensitive=False,
        reference_sql=(
            "SELECT c.name, COUNT(o.order_id) AS order_count "
            "FROM customers c JOIN orders o ON c.customer_id = o.customer_id "
            "GROUP BY c.customer_id, c.name HAVING COUNT(o.order_id) >= 3"
        ),
    ),
    SQLTask(
        task_id="T12",
        seed=206,
        difficulty="medium",
        question="Find the top 5 products by total revenue (SUM(oi.quantity * oi.unit_price)) across all orders. Return product name and revenue, ordered by revenue descending.",
        expected_columns=["name", "revenue"],
        order_sensitive=True,
        reference_sql=(
            "SELECT p.name, ROUND(SUM(oi.quantity * oi.unit_price), 2) AS revenue "
            "FROM products p JOIN order_items oi ON p.product_id = oi.product_id "
            "GROUP BY p.product_id, p.name "
            "ORDER BY revenue DESC, p.name ASC LIMIT 5"
        ),
    ),
    SQLTask(
        task_id="T13",
        seed=207,
        difficulty="medium",
        question="For each customer tier, calculate the total revenue from 'completed' orders. Return tier and total_revenue.",
        expected_columns=["tier", "total_revenue"],
        order_sensitive=False,
        reference_sql=(
            "SELECT c.tier, ROUND(SUM(oi.quantity * oi.unit_price), 2) AS total_revenue "
            "FROM customers c "
            "JOIN orders o ON c.customer_id = o.customer_id "
            "JOIN order_items oi ON o.order_id = oi.order_id "
            "WHERE o.status = 'completed' "
            "GROUP BY c.tier"
        ),
    ),
    SQLTask(
        task_id="T14",
        seed=208,
        difficulty="medium",
        question="Compute the total order value (SUM(quantity * unit_price)) for each 'completed' order and return the order_id and order_total for the top 3 largest completed orders, ordered by order_total descending.",
        expected_columns=["order_id", "order_total"],
        order_sensitive=True,
        reference_sql=(
            "SELECT o.order_id, ROUND(SUM(oi.quantity * oi.unit_price), 2) AS order_total "
            "FROM orders o JOIN order_items oi ON o.order_id = oi.order_id "
            "WHERE o.status = 'completed' "
            "GROUP BY o.order_id "
            "ORDER BY order_total DESC, o.order_id ASC LIMIT 3"
        ),
    ),
    # --- HARD (6 tasks): LEFT JOIN IS NULL, subqueries, multi-level aggregations ---
    SQLTask(
        task_id="T15",
        seed=301,
        difficulty="hard",
        question="Find the customer_id and name of all customers who have NEVER placed any order.",
        expected_columns=["customer_id", "name"],
        order_sensitive=False,
        reference_sql=(
            "SELECT c.customer_id, c.name "
            "FROM customers c LEFT JOIN orders o ON c.customer_id = o.customer_id "
            "WHERE o.order_id IS NULL"
        ),
    ),
    SQLTask(
        task_id="T16",
        seed=302,
        difficulty="hard",
        question="Find the product_id and name of all products that have NEVER appeared in order_items.",
        expected_columns=["product_id", "name"],
        order_sensitive=False,
        reference_sql=(
            "SELECT p.product_id, p.name "
            "FROM products p LEFT JOIN order_items oi ON p.product_id = oi.product_id "
            "WHERE oi.item_id IS NULL"
        ),
    ),
    SQLTask(
        task_id="T17",
        seed=303,
        difficulty="hard",
        question="Find all products whose unit_price is strictly greater than the average unit_price of their own category. Return product name, category, and unit_price.",
        expected_columns=["name", "category", "unit_price"],
        order_sensitive=False,
        reference_sql=(
            "SELECT p.name, p.category, p.unit_price "
            "FROM products p "
            "WHERE p.unit_price > (SELECT AVG(p2.unit_price) FROM products p2 WHERE p2.category = p.category)"
        ),
    ),
    SQLTask(
        task_id="T18",
        seed=304,
        difficulty="hard",
        question="Calculate the average order value (average of per-order SUM(quantity * unit_price)) across all 'completed' orders, rounded to 2 decimal places. Return a single column.",
        expected_columns=["avg_order_value"],
        order_sensitive=False,
        reference_sql=(
            "SELECT ROUND(AVG(order_total), 2) AS avg_order_value FROM ("
            "SELECT o.order_id, SUM(oi.quantity * oi.unit_price) AS order_total "
            "FROM orders o JOIN order_items oi ON o.order_id = oi.order_id "
            "WHERE o.status = 'completed' GROUP BY o.order_id)"
        ),
    ),
    SQLTask(
        task_id="T19",
        seed=305,
        difficulty="hard",
        question="For each city, return the city and the number of DISTINCT customers from that city who have at least one 'completed' order.",
        expected_columns=["city", "active_customers"],
        order_sensitive=False,
        reference_sql=(
            "SELECT c.city, COUNT(DISTINCT c.customer_id) AS active_customers "
            "FROM customers c JOIN orders o ON c.customer_id = o.customer_id "
            "WHERE o.status = 'completed' GROUP BY c.city"
        ),
    ),
    SQLTask(
        task_id="T20",
        seed=306,
        difficulty="hard",
        question="Find customers whose total spending on 'completed' orders exceeds 500. Return customer name and total_spent, ordered by total_spent descending.",
        expected_columns=["name", "total_spent"],
        order_sensitive=True,
        reference_sql=(
            "SELECT c.name, ROUND(SUM(oi.quantity * oi.unit_price), 2) AS total_spent "
            "FROM customers c "
            "JOIN orders o ON c.customer_id = o.customer_id "
            "JOIN order_items oi ON o.order_id = oi.order_id "
            "WHERE o.status = 'completed' "
            "GROUP BY c.customer_id, c.name "
            "HAVING SUM(oi.quantity * oi.unit_price) > 500 "
            "ORDER BY total_spent DESC, c.name ASC"
        ),
    ),
]


def get_task_by_id(task_id: str) -> SQLTask:
    for t in TASKS:
        if t.task_id == task_id:
            return t
    raise KeyError(f"Unknown task_id: {task_id}")
