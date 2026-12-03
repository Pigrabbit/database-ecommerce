import pytest

from db import mysql_conn
from queries import task08


def sarah_orders() -> list[dict]:
    rows = task08.run()
    if not rows:
        pytest.skip("no data loaded")
    return rows


@pytest.mark.db
def test_one_row_per_order() -> None:
    assert [row["order_id"] for row in sarah_orders()] == [1, 2, 3, 4, 5, 6, 7]


@pytest.mark.db
def test_sarah_orders() -> None:
    rows = {row["order_id"]: row for row in sarah_orders()}
    assert [rows[i]["shipping_option"] for i in range(1, 8)] == [
        "Economy", "Standard", "Standard", "Overnight", "Expedited", "Standard", "Standard",
    ]
    assert (rows[6]["status"], rows[7]["order_type"]) == ("SHIPPED", "EXCHANGE")
    assert (rows[1]["payment_type"], rows[1]["payment_brand"], rows[1]["payment_last4"]) == ("CARD", "VISA", "4242")
    assert (rows[3]["payment_type"], rows[3]["payment_brand"]) == ("BANK_ACCOUNT", "Chase")
    # The exchange order is a free replacement, so it has no payment.
    assert (rows[7]["payment_type"], rows[7]["payment_brand"], rows[7]["payment_last4"]) == (None, None, None)


@pytest.mark.db
def test_items_match_order_lines() -> None:
    rows = sarah_orders()
    with mysql_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT order_id, subtotal FROM orders WHERE user_id = 1")
        subtotals = {row["order_id"]: row["subtotal"] for row in cur.fetchall()}
    assert [len(row["items"]) for row in rows] == [2, 1, 1, 1, 3, 1, 1]
    for row in rows:
        ids = [item["order_item_id"] for item in row["items"]]
        assert ids == sorted(ids)
        assert sum(item["quantity"] * item["unit_price"] for item in row["items"]) == subtotals[row["order_id"]]
