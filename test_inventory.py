from datetime import date

import pytest

import inventory as inv


@pytest.fixture
def db():
    return inv.connect(":memory:")


@pytest.fixture
def tea(db):
    return inv.add_product(db, "TEA-1", "Rooibos", 2000, 3500, 5)


def stock(db):
    return db.execute("SELECT stock FROM products").fetchone()[0]


def test_purchase_then_sale(db, tea):
    inv.complete_order(db, inv.create_order(db, "purchase", "Supplier", [(tea, 10, None)]))
    inv.complete_order(db, inv.create_order(db, "sale", "Thandi", [(tea, 6, None)]))
    assert stock(db) == 4
    assert inv.query(db, "SELECT * FROM low_stock")
    [row] = inv.sales_by_product(db, date.today(), date.today())
    assert (row["revenue"], row["profit"]) == (210.0, 90.0)


def test_cannot_oversell_and_nothing_changes(db, tea):
    coffee = inv.add_product(db, "COF-1", "Coffee", 100, 200)
    inv.adjust_stock(db, tea, 5, "opening")
    order = inv.create_order(db, "sale", "Sam", [(tea, 2, None), (coffee, 1, None)])
    with pytest.raises(ValueError):
        inv.complete_order(db, order)
    assert stock(db) == 5
    assert inv.list_orders(db)[0]["status"] == "pending"


def test_order_cannot_complete_twice(db, tea):
    order = inv.create_order(db, "purchase", "Supplier", [(tea, 3, None)])
    inv.complete_order(db, order)
    with pytest.raises(ValueError):
        inv.complete_order(db, order)
    assert stock(db) == 3
