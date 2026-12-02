import pytest

from db import mysql_conn
from queries import task11
from queries.base import Sql


def window_row() -> dict:
    rows = task11.run()
    if not rows or rows[0]["carts_created"] == 0:
        pytest.skip("no carts in the past 30 days")
    return rows[0]


@pytest.mark.db
def test_counts_add_up() -> None:
    row = window_row()
    assert row["converted"] + row["abandoned"] + row["active"] == row["carts_created"]
    assert row["never_converted"] == row["abandoned"] + row["active"]


@pytest.mark.db
def test_percentage() -> None:
    row = window_row()
    expected = 100 * row["never_converted"] / row["carts_created"]
    assert float(row["pct_never_converted"]) == pytest.approx(expected, abs=0.01)


@pytest.mark.db
def test_window_is_past_30_days_by_created_at() -> None:
    row = window_row()
    with mysql_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM cart WHERE TIMESTAMPDIFF(SECOND, created_at, NOW()) <= 30 * 86400")
        assert row["carts_created"] == cur.fetchone()["n"]


@pytest.mark.db
def test_empty_window_gives_zero_counts() -> None:
    empty = Sql(task11.UNCONVERTED_CARTS.text.replace("NOW() - INTERVAL 30 DAY", "NOW() + INTERVAL 1 DAY")).run()
    assert empty == [{"carts_created": 0, "converted": 0, "abandoned": 0, "active": 0, "never_converted": 0, "pct_never_converted": None}]
