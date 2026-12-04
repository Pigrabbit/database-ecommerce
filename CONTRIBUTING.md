# How we work

GitHub Flow: `main` always works, and every change goes in through a pull request.

## Branches

Assign yourself an issue, then branch off the latest `main`:

```bash
git switch main && git pull
git switch -c <area>/<short-description>
```

Branch names: `<area>/<what>`, e.g. `mysql/orders-schema`, `mongo/task-5-view-count`, `docs/report-1-8`.

Commit messages: short and imperative ("Add ...", "Fix ...").

## Pull requests

- Put `Closes #<issue-number>` in the description.
- For queries, include the output or a screenshot.
- CI (the `CI / test` check) must be green before merging.
- One teammate reviews, then the author merges with **Squash and merge** and deletes the branch.
- If the PR changes a design decision (schema, which DB holds what, IDs), add an entry to [`docs/REVISIONS.md`](docs/REVISIONS.md).
- If you used AI or an outside source for the PR, add an entry to [`docs/CITATIONS.md`](docs/CITATIONS.md).

## Catching up with `main`

```bash
git switch main && git pull
git switch <your-branch>
git merge main
```

## Rules

- No direct pushes to `main`.
- Don't commit `.env` or generated data. Commit the generator instead.
- Keep PRs small, ideally one issue each.

## Adding a dependency

`requirements.txt` is exported from `uv.lock`. Whenever you add a dependency, re-export it and commit both files:

```bash
uv add <package>            # or: uv add --dev <package>
uv export --format requirements-txt --no-hashes -o requirements.txt
```

## Code layout and conventions

| Folder | What goes there |
|---|---|
| `schema/` | Schemas per store: init scripts mounted into the containers (`schema/mysql/`, `schema/mongo/`), and the key and graph designs (`schema/redis/`, `schema/neo4j/`) |
| `db/` | Connection helpers: `mysql_conn()`, `mongo_db()`, `redis_client()`, `neo4j_driver()`. They read `.env`, and fall back to the `.env.example` defaults |
| `generator/` | Data generator, writes JSONL to `data/` (gitignored) |
| `loaders/` | One loader per store: `loaders/<store>.py`, run with `python -m loaders.<store>` (`mysql`, `mongo`, `redis`, `neo4j`) |
| `queries/` | One file per task: `queries/taskNN.py` (`task01` to `task13`). `python -m queries` runs them |
| `perf/` | Perf harness |
| `tests/` | pytest |

### Query tasks

Each `queries/taskNN.py` has:

- A module docstring of one or two sentences: which store answers the task and why.
- One or more module-level queries, each an instance of a class from [`queries/base.py`](queries/base.py). Name them in upper case after what they fetch (`SQL`, `ORDERS`, `CO_PURCHASED`).
- Literal values in the query (Sarah's `user_id` and so on), so the query text can be pasted into DataGrip, Neo4j Browser, mongosh, or redis-cli as is. The exception is a query that needs another query's result: build that query object inside `run()` (see Task 3 below).
- Relative time from the store itself (`NOW()`, `datetime()`, `$$NOW`), not a hard-coded date. Redis commands cannot compute a time, so build those strings in Python, e.g. `RedisCommands([f"ZREVRANGEBYSCORE recent:42 +inf {six_months_ago} LIMIT 0 5"])`.
- `run()`, which runs the queries (plus the code that combines results for cross-store tasks) and returns the rows as a list of dicts.

| Class | Store | Built from | `explain()` returns |
|---|---|---|---|
| `Sql` | MySQL | SQL text | `EXPLAIN ANALYZE` tree |
| `Cypher` | Neo4j | Cypher text | `PROFILE` plan table |
| `RedisCommands` | Redis | list of redis-cli commands | each command with its time complexity |
| `MongoFind` | MongoDB | `collection`, `filter`, optional `projection` / `sort` / `limit` | `explain()` JSON |
| `MongoAggregate` | MongoDB | `collection`, `pipeline` | `explain` (`executionStats`) JSON |

Every class has `run()`, `explain()`, and `source()` (the query in the store's own syntax, e.g. `db.products.find({...}).sort({...})` for MongoDB), so task code never touches the drivers directly. The perf harness (#31) calls the task's `run()` for timing and records the query objects it executes, to capture their plans and sources for the report.

A single-store task:

```python
from queries.base import Sql

SQL = Sql("""
SELECT variant_id, sku, stock_qty
FROM product_variant
WHERE stock_qty < 5
""")


def run() -> list[dict]:
    return SQL.run()
```

A cross-store task combines the results in `run()`:

```python
from queries.base import Cypher, Sql

ORDERS = Sql("""SELECT product_id, name FROM ... WHERE user_id = 42""")
CO_PURCHASED = Cypher("""MATCH ... RETURN product_id, times""")


def run() -> list[dict]:
    names = {row["product_id"]: row["name"] for row in ORDERS.run()}
    return [{**row, "name": names.get(row["product_id"])} for row in CO_PURCHASED.run()]
```

When one store's query needs another store's result, build it inside `run()`. From [`queries/task03.py`](queries/task03.py), where MySQL finds the low-stock variants and MongoDB has their size and color:

```python
def run() -> list[dict]:
    rows = LOW_STOCK_SQL.run()
    product_ids = sorted({row["product_id"] for row in rows})
    docs = MongoFind("products", {"_id": {"$in": product_ids}}, {"variants.variant_id": 1, "variants.options": 1}).run()
    options = {v["variant_id"]: v["options"] for doc in docs for v in doc["variants"]}
    return [{**row, "options": options.get(row["variant_id"])} for row in rows]
```

The other stores:

```python
RECENT = RedisCommands(["ZREVRANGE recent:42 0 4 WITHSCORES"])
FASHION = MongoFind("products", {"category": "fashion"}, projection={"name": 1}, sort=[("name", 1)])
VIEWS = MongoAggregate("events", [{"$match": {"type": "view"}}, {"$group": {"_id": "$product_id", "views": {"$sum": 1}}}])
```

## Tests

```bash
uv run pytest               # pip: pytest
```

- `tests/test_conventions.py` checks that every `queries/taskNN.py` has `run()` and at least one query object from `queries/base.py`. It needs no database.
- `tests/test_base.py` runs every query class against the databases.
- Result checks for a task go in `tests/test_taskNN.py`, added in that task's PR. They are recommended, not required. Mark them `@pytest.mark.db` so they are skipped when the databases are not running. Assert properties that hold for any generated data (row limits, sort order, date ranges, value conditions), not exact rows:

```python
import pytest

from queries import task03


@pytest.mark.db
def test_all_variants_low_stock():
    assert all(row["stock_qty"] < 5 for row in task03.run())
```
