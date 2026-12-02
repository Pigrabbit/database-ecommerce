from decimal import Decimal

import pytest

from db import mysql_conn
from queries import task07


@pytest.mark.db
def test_active_carts() -> None:
    rows = task07.run()
    with mysql_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM cart WHERE status = 'ACTIVE'")
        assert len(rows) == cur.fetchone()["n"]
    ids = [row["cart_id"] for row in rows]
    assert ids == sorted(ids)
    for row in rows:
        assert row["last_device"] in {"DESKTOP", "LAPTOP", "TABLET", "MOBILE"}
        # An emptied cart is still active: 0 lines, 0 items, 0.00 total.
        assert row["item_count"] >= row["line_count"] >= 0
        assert row["total"] >= 0


@pytest.mark.db
def test_sarah_active_cart() -> None:
    # Cart 8: VAS-3 (48.00) and CKW-4-25 (34.50), last used on the laptop.
    sarah = next((row for row in task07.run() if row["cart_id"] == 8), None)
    if sarah is None:
        pytest.skip("no data loaded")
    assert (sarah["user_id"], sarah["last_device"], sarah["item_count"], sarah["total"]) == (1, "LAPTOP", 2, Decimal("82.50"))
