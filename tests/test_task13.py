import pytest

from db import mysql_conn
from queries import task13


def scalar(sql: str):
    with mysql_conn() as conn, conn.cursor() as cur:
        cur.execute(sql)
        return cur.fetchone()["n"]


@pytest.fixture
def rows() -> list[dict]:
    rows = task13.run()
    if not rows:
        pytest.skip("no data loaded")
    return rows


@pytest.mark.db
def test_one_row_per_user(rows: list[dict]) -> None:
    assert len(rows) == scalar("SELECT COUNT(*) AS n FROM users")
    ids = [row["user_id"] for row in rows]
    assert ids == sorted(ids)


@pytest.mark.db
def test_users_without_purchases(rows: list[dict]) -> None:
    empty = [row for row in rows if row["purchase_count"] == 0]
    assert all(row["last_purchase_at"] is None and row["days_since_last_purchase"] is None for row in empty)
    # Users with only cancelled or exchange orders must stay in the result too.
    assert len(empty) == scalar(
        "SELECT COUNT(*) AS n FROM users u WHERE NOT EXISTS (SELECT 1 FROM orders o WHERE o.user_id = u.user_id"
        " AND o.order_type = 'PURCHASE' AND o.status <> 'CANCELLED')"
    )


@pytest.mark.db
def test_purchase_count_matches_purchases(rows: list[dict]) -> None:
    assert sum(row["purchase_count"] for row in rows) == scalar(
        "SELECT COUNT(*) AS n FROM orders WHERE order_type = 'PURCHASE' AND status <> 'CANCELLED'"
    )


@pytest.mark.db
def test_sarah(rows: list[dict]) -> None:
    sarah = rows[0]
    # Orders 1-6; the exchange order 7 is left out.
    assert (sarah["user_id"], sarah["purchase_count"]) == (1, 6)
    assert sarah["last_purchase_at"] == scalar("SELECT ordered_at AS n FROM orders WHERE order_id = 6")
    now = scalar("SELECT NOW() AS n")
    assert sarah["days_since_last_purchase"] == (now - sarah["last_purchase_at"]).days
