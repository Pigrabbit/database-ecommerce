import re
import sys
import time
from itertools import batched, chain
from pathlib import Path

from pymysql.connections import Connection

from db import mysql_conn
from loaders.common import BATCH_SIZE, parse_args, read_jsonl, report

SCHEMA = Path(__file__).resolve().parent.parent / "schema" / "mysql" / "schema.sql"
TABLES = re.findall(r"CREATE TABLE (\w+)", SCHEMA.read_text())
DATETIME = re.compile(r"(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}:\d{2})Z")


def to_mysql(value: object) -> object:
    if isinstance(value, str) and (m := DATETIME.fullmatch(value)):
        return f"{m[1]} {m[2]}"
    return value


def truncate_all(conn: Connection) -> None:
    with conn.cursor() as cur:
        cur.execute("SET FOREIGN_KEY_CHECKS = 0")
        for table in reversed(TABLES):
            cur.execute(f"TRUNCATE TABLE {table}")
        cur.execute("SET FOREIGN_KEY_CHECKS = 1")


def load_table(conn: Connection, table: str, path: Path) -> int:
    rows = read_jsonl(path)
    first = next(rows, None)
    if first is None:
        return 0
    columns = list(first)
    sql = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join(['%s'] * len(columns))})"
    count = 0
    with conn.cursor() as cur:
        for batch in batched(chain([first], rows), BATCH_SIZE):
            cur.executemany(sql, [tuple(to_mysql(row[c]) for c in columns) for row in batch])
            count += len(batch)
    conn.commit()
    return count


def count_rows(conn: Connection, table: str) -> int:
    with conn.cursor() as cur:
        cur.execute(f"SELECT COUNT(*) AS n FROM {table}")
        return cur.fetchone()["n"]


def load(conn: Connection, root: Path) -> list[tuple[str, int, int]]:
    truncate_all(conn)
    loaded = [(table, load_table(conn, table, root / "mysql" / f"{table}.jsonl")) for table in TABLES]
    return [(table, expected, count_rows(conn, table)) for table, expected in loaded]


def main() -> int:
    args = parse_args("mysql")
    started = time.perf_counter()
    with mysql_conn() as conn:
        counts = load(conn, args.data)
    return report(counts, time.perf_counter() - started)


if __name__ == "__main__":
    sys.exit(main())
