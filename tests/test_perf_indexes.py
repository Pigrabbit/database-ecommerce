import json
from pathlib import Path

import pytest

from perf import indexes


def test_parse_sql() -> None:
    text = "-- header\n\nCREATE INDEX idx_a ON t1 (a);\ncreate index idx_b on t2 (b, c);\n"
    assert indexes.parse_sql(text) == [("idx_a", "t1"), ("idx_b", "t2")]


@pytest.mark.db
def test_status_reports_each_index(tmp_path: Path) -> None:
    sql_file = tmp_path / "perf-indexes.sql"
    sql_file.write_text("CREATE INDEX idx_perf_test ON tax_rate (rate);\n")
    mongo_file = tmp_path / "perf-indexes.json"
    mongo_file.write_text(json.dumps([{"collection": "products", "name": "products_perf_test", "keys": [["subcategory", 1]]}]))
    files = {"sql_file": sql_file, "mongo_file": mongo_file}
    try:
        indexes.apply(**files)
        assert indexes.status(**files) == {"idx_perf_test": True, "products_perf_test": True}
        indexes.apply(**files)
        indexes.drop(**files)
        assert indexes.status(**files) == {"idx_perf_test": False, "products_perf_test": False}
        indexes.drop(**files)
    finally:
        indexes.drop(**files)


def mysql_indexes(table: str) -> set[str]:
    from db import mysql_conn

    with mysql_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT DISTINCT index_name FROM information_schema.statistics WHERE table_schema = DATABASE() AND table_name = %s", (table,))
        return {row["INDEX_NAME"] for row in cur.fetchall()}


@pytest.mark.db
def test_drop_restores_foreign_key_index(tmp_path: Path) -> None:
    sql_file = tmp_path / "perf-indexes.sql"
    sql_file.write_text("CREATE INDEX idx_perf_fk_test ON address (user_id, recipient_name);\n")
    mongo_file = tmp_path / "perf-indexes.json"
    mongo_file.write_text("[]")
    files = {"sql_file": sql_file, "mongo_file": mongo_file}
    try:
        indexes.apply(**files)
    finally:
        indexes.drop(**files)
    assert {"fk_address_user"} <= mysql_indexes("address") and "idx_perf_fk_test" not in mysql_indexes("address")


@pytest.mark.db
def test_apply_after_drop_leaves_no_duplicate_fk_index(tmp_path: Path) -> None:
    sql_file = tmp_path / "perf-indexes.sql"
    sql_file.write_text("CREATE INDEX idx_perf_fk_test ON address (user_id, recipient_name);\n")
    mongo_file = tmp_path / "perf-indexes.json"
    mongo_file.write_text("[]")
    files = {"sql_file": sql_file, "mongo_file": mongo_file}
    try:
        indexes.apply(**files)
        indexes.drop(**files)
        indexes.apply(**files)
        present = mysql_indexes("address")
        assert "idx_perf_fk_test" in present and "fk_address_user" not in present
    finally:
        indexes.drop(**files)
    assert "fk_address_user" in mysql_indexes("address")


def test_cli_uses_index_status() -> None:
    import perf.__main__ as cli

    assert cli.index_status is indexes.status
