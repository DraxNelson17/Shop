"""Stock and order rules. All money is stored as whole cents."""
import sqlite3
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id            INTEGER PRIMARY KEY,
    sku           TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name          TEXT NOT NULL,
    cost_cents    INTEGER NOT NULL CHECK (cost_cents >= 0),
    price_cents   INTEGER NOT NULL CHECK (price_cents >= 0),
    stock         INTEGER NOT NULL DEFAULT 0 CHECK (stock >= 0),
    reorder_level INTEGER NOT NULL DEFAULT 0 CHECK (reorder_level >= 0)
);
CREATE TABLE IF NOT EXISTS orders (
    id           INTEGER PRIMARY KEY,
    kind         TEXT NOT NULL CHECK (kind IN ('sale', 'purchase')),
    party        TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'pending'
                 CHECK (status IN ('pending', 'completed', 'cancelled')),
    created_at   TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS order_items (
    order_id        INTEGER NOT NULL REFERENCES orders(id),
    product_id      INTEGER NOT NULL REFERENCES products(id),
    quantity        INTEGER NOT NULL CHECK (quantity > 0),
    unit_cents      INTEGER NOT NULL CHECK (unit_cents >= 0),
    unit_cost_cents INTEGER NOT NULL,
    PRIMARY KEY (order_id, product_id)
);
CREATE TABLE IF NOT EXISTS stock_movements (
    id         INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id),
    change     INTEGER NOT NULL,
    reason     TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE VIEW IF NOT EXISTS low_stock AS
    SELECT sku, name, stock, reorder_level FROM products
    WHERE stock <= reorder_level;
"""


def connect(path="shop.db"):
    db = sqlite3.connect(path, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA)
    return db


@contextmanager
def transaction(db):
    """Either everything inside is saved, or none of it."""
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise


def query(db, sql, params=()):
    return [dict(row) for row in db.execute(sql, params)]


def add_product(db, sku, name, cost_cents, price_cents, reorder_level=0):
    if not sku.strip() or not name.strip():
        raise ValueError("SKU and name are required.")
    try:
        return db.execute(
            "INSERT INTO products (sku, name, cost_cents, price_cents, reorder_level) "
            "VALUES (?, ?, ?, ?, ?)",
            (sku.strip(), name.strip(), cost_cents, price_cents, reorder_level),
        ).lastrowid
    except sqlite3.IntegrityError:
        raise ValueError("That SKU already exists, or a value is negative.")


def update_product(db, product_id, cost_cents, price_cents, reorder_level):
    db.execute(
        "UPDATE products SET cost_cents = ?, price_cents = ?, reorder_level = ? WHERE id = ?",
        (cost_cents, price_cents, reorder_level, product_id),
    )


def _move_stock(db, product_id, change, reason):
    # The WHERE clause stops stock going negative, even with two tills open.
    cur = db.execute(
        "UPDATE products SET stock = stock + ? WHERE id = ? AND stock + ? >= 0",
        (change, product_id, change),
    )
    if cur.rowcount == 0:
        row = db.execute("SELECT name, stock FROM products WHERE id = ?", (product_id,)).fetchone()
        if row is None:
            raise ValueError("Unknown product.")
        raise ValueError(f"Not enough stock of {row['name']} (only {row['stock']} left).")
    db.execute(
        "INSERT INTO stock_movements (product_id, change, reason) VALUES (?, ?, ?)",
        (product_id, change, reason),
    )


def adjust_stock(db, product_id, change, reason):
    """For stock counts, breakages and opening balances."""
    if change == 0 or not reason.strip():
        raise ValueError("Enter a non-zero change and a reason.")
    with transaction(db):
        _move_stock(db, product_id, change, reason.strip())


def create_order(db, kind, party, items):
    """items is a list of (product_id, quantity, unit_cents or None)."""
    if not party.strip() or not items:
        raise ValueError("An order needs a name and at least one item.")
    if len({item[0] for item in items}) != len(items):
        raise ValueError("Each product should appear on one line only.")
    with transaction(db):
        order_id = db.execute(
            "INSERT INTO orders (kind, party) VALUES (?, ?)", (kind, party.strip())
        ).lastrowid
        for product_id, quantity, unit_cents in items:
            product = db.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
            if product is None or quantity <= 0:
                raise ValueError("Every line needs a product and a quantity above zero.")
            if unit_cents is None:
                unit_cents = product["price_cents" if kind == "sale" else "cost_cents"]
            db.execute(
                "INSERT INTO order_items VALUES (?, ?, ?, ?, ?)",
                (order_id, product_id, quantity, unit_cents, product["cost_cents"]),
            )
    return order_id


def complete_order(db, order_id):
    """Fulfil a sale or receive a purchase. This is when stock changes."""
    with transaction(db):
        order = db.execute(
            "SELECT * FROM orders WHERE id = ? AND status = 'pending'", (order_id,)
        ).fetchone()
        if order is None:
            raise ValueError("Only pending orders can be completed.")
        sign = -1 if order["kind"] == "sale" else 1
        for item in query(db, "SELECT * FROM order_items WHERE order_id = ?", (order_id,)):
            _move_stock(db, item["product_id"], sign * item["quantity"],
                        f"{order['kind']} #{order_id}")
            # Record what the goods cost on the day they were sold.
            if order["kind"] == "sale":
                db.execute(
                    "UPDATE order_items SET unit_cost_cents = "
                    "(SELECT cost_cents FROM products WHERE id = ?) "
                    "WHERE order_id = ? AND product_id = ?",
                    (item["product_id"], order_id, item["product_id"]),
                )
        db.execute(
            "UPDATE orders SET status = 'completed', "
            "completed_at = datetime('now', 'localtime') WHERE id = ?",
            (order_id,),
        )


def cancel_order(db, order_id):
    cur = db.execute(
        "UPDATE orders SET status = 'cancelled' WHERE id = ? AND status = 'pending'", (order_id,)
    )
    if cur.rowcount == 0:
        raise ValueError("Only pending orders can be cancelled.")


def list_orders(db):
    return query(db, """
        SELECT o.id, o.kind, o.party, o.status, o.created_at,
               SUM(i.quantity * i.unit_cents) / 100.0 AS total
        FROM orders o JOIN order_items i ON i.order_id = o.id
        GROUP BY o.id ORDER BY o.id DESC""")


def sales_by_product(db, start, end):
    return query(db, """
        SELECT p.sku, p.name, SUM(i.quantity) AS units,
               SUM(i.quantity * i.unit_cents) / 100.0 AS revenue,
               SUM(i.quantity * (i.unit_cents - i.unit_cost_cents)) / 100.0 AS profit
        FROM orders o
        JOIN order_items i ON i.order_id = o.id
        JOIN products p ON p.id = i.product_id
        WHERE o.kind = 'sale' AND o.status = 'completed'
          AND date(o.completed_at) BETWEEN ? AND ?
        GROUP BY p.id ORDER BY revenue DESC""", (str(start), str(end)))
