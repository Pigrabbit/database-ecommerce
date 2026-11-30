import json
from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest
from pymysql.connections import Connection

from db import env, mysql_conn
from loaders.mysql import SCHEMA, TABLES, load, to_mysql

SAMPLES = Path(__file__).resolve().parent.parent / "generator" / "samples"
TEST_DB = "ecommerce_test"


def root_conn(database: str | None) -> Connection:
    return mysql_conn(user="root", password=env("MYSQL_ROOT_PASSWORD", "root"), database=database)


@pytest.fixture(scope="module")
def conn() -> Iterator[Connection]:
    with root_conn(None) as admin, admin.cursor() as cur:
        cur.execute(f"DROP DATABASE IF EXISTS {TEST_DB}")
        cur.execute(f"CREATE DATABASE {TEST_DB}")
    with root_conn(TEST_DB) as test_conn:
        sql = "\n".join(line for line in SCHEMA.read_text().splitlines() if not line.startswith("--"))
        with test_conn.cursor() as cur:
            for statement in filter(str.strip, sql.split(";")):
                cur.execute(statement)
        yield test_conn
    with root_conn(None) as admin, admin.cursor() as cur:
        cur.execute(f"DROP DATABASE {TEST_DB}")


def test_tables_follow_schema_order() -> None:
    assert len(TABLES) == 23
    assert TABLES[0] == "users"
    assert TABLES.index("orders") < TABLES.index("return_request")


def test_to_mysql() -> None:
    assert to_mysql("2026-11-20T19:42:10Z") == "2026-11-20 19:42:10"
    assert to_mysql("2026-11-20") == "2026-11-20"
    assert to_mysql("59.90") == "59.90"
    assert to_mysql(None) is None


@pytest.mark.db
def test_load_samples_twice(conn: Connection) -> None:
    manifest = json.loads((SAMPLES / "manifest.json").read_text())["counts"]
    for _ in range(2):
        counts = load(conn, SAMPLES)
        assert [(t, e, a) for t, e, a in counts if e != a] == []
        assert {f"mysql/{t}": a for t, _, a in counts} == {k: v for k, v in manifest.items() if k.startswith("mysql/")}
    with conn.cursor() as cur:
        cur.execute("SELECT ordered_at, subtotal FROM orders WHERE order_id = 1")
        assert cur.fetchone() == {"ordered_at": datetime(2026, 6, 14, 18, 5), "subtotal": Decimal("258.90")}
