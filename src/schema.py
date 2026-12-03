"""Deterministic seeded SQLite database builder for MiniShop-SQL."""

from __future__ import annotations

import random
import sqlite3
from typing import Dict, List, Tuple

SCHEMA_DDL = """
CREATE TABLE customers (
    customer_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT NOT NULL,
    tier TEXT NOT NULL CHECK (tier IN ('bronze', 'silver', 'gold')),
    signup_year INTEGER NOT NULL
);

CREATE TABLE products (
    product_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    unit_price REAL NOT NULL,
    stock_qty INTEGER NOT NULL
);

CREATE TABLE orders (
    order_id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL,
    order_date TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('completed', 'pending', 'cancelled')),
    FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
);

CREATE TABLE order_items (
    item_id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    unit_price REAL NOT NULL,
    FOREIGN KEY (order_id) REFERENCES orders(order_id),
    FOREIGN KEY (product_id) REFERENCES products(product_id)
);
""".strip()

FIRST_NAMES = [
    "An", "Binh", "Chi", "Dung", "Giang", "Ha", "Hung", "Khanh",
    "Lan", "Minh", "Nam", "Ngoc", "Phuc", "Quang", "Thao", "Trang",
]
LAST_NAMES = [
    "Nguyen", "Tran", "Le", "Pham", "Hoang", "Phan", "Vu", "Dang",
]
CITIES = ["Hanoi", "Ho Chi Minh", "Da Nang", "Hai Phong", "Can Tho"]
TIERS = ["bronze", "silver", "gold"]

PRODUCT_CATALOG: List[Tuple[str, str, Tuple[int, int]]] = [
    ("Mechanical Keyboard", "Electronics", (45, 120)),
    ("Wireless Mouse", "Electronics", (20, 65)),
    ("USB-C Hub", "Electronics", (25, 80)),
    ("27-inch Monitor", "Electronics", (180, 360)),
    ("Noise-Canceling Headphones", "Audio", (90, 240)),
    ("Bluetooth Speaker", "Audio", (35, 110)),
    ("Studio Microphone", "Audio", (60, 170)),
    ("Ergonomic Chair", "Furniture", (150, 320)),
    ("Standing Desk", "Furniture", (220, 480)),
    ("Desk Lamp", "Furniture", (25, 70)),
    ("Laptop Backpack", "Accessories", (30, 85)),
    ("Webcam 1080p", "Accessories", (40, 95)),
    ("Mouse Pad XL", "Accessories", (12, 30)),
    ("Laptop Stand", "Accessories", (22, 60)),
]

STATUSES = ["completed", "completed", "completed", "pending", "cancelled"]


def build_database(seed: int) -> sqlite3.Connection:
    """Create a deterministic in-memory SQLite database for a given seed."""
    rng = random.Random(seed)
    conn = sqlite3.connect(":memory:")
    conn.executescript(SCHEMA_DDL)

    # 1. Customers (14 customers; ensure every city & tier appears at least once)
    customers = []
    used_names = set()
    for cid in range(1, 15):
        while True:
            full_name = f"{rng.choice(LAST_NAMES)} {rng.choice(FIRST_NAMES)}"
            if full_name not in used_names:
                used_names.add(full_name)
                break
        city = CITIES[(cid - 1) % len(CITIES)] if cid <= len(CITIES) else rng.choice(CITIES)
        tier = TIERS[(cid - 1) % len(TIERS)] if cid <= len(TIERS) else rng.choice(TIERS)
        signup_year = rng.choice([2022, 2023, 2024, 2025])
        customers.append((cid, full_name, city, tier, signup_year))
    conn.executemany(
        "INSERT INTO customers (customer_id, name, city, tier, signup_year) VALUES (?, ?, ?, ?, ?)",
        customers,
    )

    # 2. Products (12 products sampled deterministically from catalog)
    chosen_products = rng.sample(PRODUCT_CATALOG, 12)
    products = []
    product_price_map: Dict[int, float] = {}
    for pid, (pname, category, (lo, hi)) in enumerate(chosen_products, start=1):
        price = float(rng.randint(lo, hi))
        # Ensure some products have low stock (< 10) and some have high stock
        stock_qty = rng.randint(0, 6) if pid % 4 == 0 else rng.randint(12, 80)
        products.append((pid, pname, category, price, stock_qty))
        product_price_map[pid] = price
    conn.executemany(
        "INSERT INTO products (product_id, name, category, unit_price, stock_qty) VALUES (?, ?, ?, ?, ?)",
        products,
    )

    # 3. Orders (28 orders across 2024-2025; leave 2 customers without orders for LEFT JOIN tasks)
    active_cids = list(range(1, 13))
    orders = []
    for oid in range(1, 29):
        cid = active_cids[(oid - 1) % len(active_cids)] if oid <= len(active_cids) else rng.choice(active_cids)
        year = 2024 if oid <= 12 else 2025
        month = rng.randint(1, 12)
        day = rng.randint(1, 28)
        order_date = f"{year:04d}-{month:02d}-{day:02d}"
        status = STATUSES[oid % len(STATUSES)] if oid <= 5 else rng.choice(STATUSES)
        orders.append((oid, cid, order_date, status))
    conn.executemany(
        "INSERT INTO orders (order_id, customer_id, order_date, status) VALUES (?, ?, ?, ?)",
        orders,
    )

    # 4. Order items (1-3 items per order; leave product 12 unordered for LEFT JOIN tasks)
    active_pids = list(range(1, 12))
    order_items = []
    item_id = 1
    for oid, _, _, _ in orders:
        num_items = rng.randint(1, 3)
        pids = rng.sample(active_pids, num_items)
        for pid in pids:
            qty = rng.randint(1, 5)
            unit_price = product_price_map[pid]
            order_items.append((item_id, oid, pid, qty, unit_price))
            item_id += 1
    conn.executemany(
        "INSERT INTO order_items (item_id, order_id, product_id, quantity, unit_price) VALUES (?, ?, ?, ?, ?)",
        order_items,
    )
    conn.commit()
    return conn


def get_schema_summary(conn: sqlite3.Connection) -> str:
    """Return DDL plus a brief row-count summary for the model prompt."""
    counts = []
    for table in ("customers", "products", "orders", "order_items"):
        cnt = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        counts.append(f"- {table}: {cnt} rows")
    return f"{SCHEMA_DDL}\n\n-- Row counts:\n" + "\n".join(counts)
