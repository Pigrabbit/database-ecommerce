import json
import re
import sys
from pathlib import Path

from db import mongo_db, mysql_conn

ROOT = Path(__file__).resolve().parent.parent
SQL_FILE = ROOT / "schema" / "mysql" / "perf-indexes.sql"
MONGO_FILE = ROOT / "schema" / "mongo" / "perf-indexes.json"

_CREATE = re.compile(r"^\s*CREATE INDEX (\w+) ON (\w+)", re.IGNORECASE)


def parse_sql(text: str) -> list[tuple[str, str]]:
    return [(match.group(1), match.group(2)) for line in text.splitlines() if (match := _CREATE.match(line))]


def _statements(sql_file: Path) -> list[tuple[str, str, str]]:
    return [
        (match.group(1), match.group(2), line.strip().rstrip(";"))
        for line in sql_file.read_text().splitlines()
        if (match := _CREATE.match(line))
    ]


def _mongo_specs(mongo_file: Path) -> list[dict]:
    return json.loads(mongo_file.read_text())


def _mysql_present(cur, name: str, table: str) -> bool:
    cur.execute(
        "SELECT 1 FROM information_schema.statistics WHERE table_schema = DATABASE() AND table_name = %s AND index_name = %s LIMIT 1",
        (table, name),
    )
    return cur.fetchone() is not None


def _foreign_keys(cur, table: str) -> list[dict]:
    cur.execute(
        "SELECT constraint_name AS name, GROUP_CONCAT(column_name ORDER BY ordinal_position) AS cols FROM information_schema.key_column_usage "
        "WHERE table_schema = DATABASE() AND table_name = %s AND referenced_table_name IS NOT NULL GROUP BY constraint_name",
        (table,),
    )
    return list(cur.fetchall())


def _index_columns(cur, table: str) -> dict[str, str]:
    cur.execute(
        "SELECT index_name AS name, GROUP_CONCAT(column_name ORDER BY seq_in_index) AS cols FROM information_schema.statistics "
        "WHERE table_schema = DATABASE() AND table_name = %s GROUP BY index_name",
        (table,),
    )
    return {row["name"]: row["cols"] for row in cur.fetchall()}


def _covers(cols: str, fk_cols: str) -> bool:
    return cols == fk_cols or cols.startswith(fk_cols + ",")


def _restore_foreign_key_indexes(cur, table: str, without: str) -> None:
    """InnoDB drops the index it made for a foreign key once another index starts with the same columns, so put it back first."""
    others: list[str] = [cols for name, cols in _index_columns(cur, table).items() if name != without]
    for fk in _foreign_keys(cur, table):
        if not any(_covers(cols, fk["cols"]) for cols in others):
            cur.execute(f"CREATE INDEX {fk['name']} ON {table} ({fk['cols']})")


def _drop_redundant_foreign_key_indexes(cur, table: str) -> None:
    """An index restored by drop() is explicit, so InnoDB keeps it when a perf index on the same leading columns comes back: drop it here."""
    index_cols: dict[str, str] = _index_columns(cur, table)
    for fk in _foreign_keys(cur, table):
        if index_cols.get(fk["name"]) != fk["cols"]:
            continue
        if any(_covers(cols, fk["cols"]) for name, cols in index_cols.items() if name != fk["name"]):
            cur.execute(f"DROP INDEX {fk['name']} ON {table}")


def apply(sql_file: Path = SQL_FILE, mongo_file: Path = MONGO_FILE) -> None:
    with mysql_conn() as conn, conn.cursor() as cur:
        for name, table, statement in _statements(sql_file):
            if not _mysql_present(cur, name, table):
                cur.execute(statement)
            _drop_redundant_foreign_key_indexes(cur, table)
    for spec in _mongo_specs(mongo_file):
        collection = mongo_db()[spec["collection"]]
        if spec["name"] not in collection.index_information():
            collection.create_index([tuple(key) for key in spec["keys"]], name=spec["name"])


def drop(sql_file: Path = SQL_FILE, mongo_file: Path = MONGO_FILE) -> None:
    with mysql_conn() as conn, conn.cursor() as cur:
        for name, table, _ in _statements(sql_file):
            if _mysql_present(cur, name, table):
                _restore_foreign_key_indexes(cur, table, without=name)
                cur.execute(f"DROP INDEX {name} ON {table}")
    for spec in _mongo_specs(mongo_file):
        collection = mongo_db()[spec["collection"]]
        if spec["name"] in collection.index_information():
            collection.drop_index(spec["name"])


def status(sql_file: Path = SQL_FILE, mongo_file: Path = MONGO_FILE) -> dict[str, bool]:
    state: dict[str, bool] = {}
    with mysql_conn() as conn, conn.cursor() as cur:
        for name, table, _ in _statements(sql_file):
            state[name] = _mysql_present(cur, name, table)
    for spec in _mongo_specs(mongo_file):
        state[spec["name"]] = spec["name"] in mongo_db()[spec["collection"]].index_information()
    return state


def main(argv: list[str]) -> None:
    command: str = argv[0] if argv else "status"
    if command == "apply":
        apply()
    elif command == "drop":
        drop()
    elif command != "status":
        sys.exit("usage: python -m perf.indexes apply|drop|status")
    for name, present in status().items():
        print(f"{'applied' if present else 'dropped'}  {name}")


if __name__ == "__main__":
    main(sys.argv[1:])
