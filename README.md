# E-Commerce Polyglot Database Project

[![CI](https://github.com/Pigrabbit/database-ecommerce/actions/workflows/ci.yml/badge.svg)](https://github.com/Pigrabbit/database-ecommerce/actions/workflows/ci.yml)

MPCS 53001 Databases — Final Project (due **2026-12-04**).
Spec: [docs/Project.pdf](docs/Project.pdf)

We design and build the database backend of an e-commerce platform using four stores, sharing identifiers (`user_id`, `product_id`, ...) across all of them.

| Store type | Product | Version |
|---|---|---|
| Relational | MySQL | 8.4 |
| Document | MongoDB | 8.0 |
| Key-value | Redis | 8.8 |
| Graph | Neo4j | 2026.10 Community |

## Deliverables

- [ ] Part 1 — Database design (report)
- [ ] Part 2 — 13 queries + cross-store application code
- [ ] Part 3 — Data generator and performance evaluation
- [ ] Revision log (5+ major revisions)
- [ ] Report (PDF/Word)
- [ ] README with setup, load, and run instructions

## Setup

### Prerequisites

- Docker with Compose v2 (`docker compose version`)

### Start the databases

```bash
cp .env.example .env
docker compose up -d --wait
docker compose ps
```

All five containers (`ecom-mysql`, `ecom-mongo`, `ecom-redis`, `ecom-neo4j`, and `ecom-neo4j-test`) should show `healthy`. `ecom-neo4j-test` (Bolt port 7688, no volume) is a throwaway graph for `pytest`.

- Stop: `docker compose down` (data is kept in named volumes)
- Reset: `docker compose down -v` wipes all data. Init scripts (schemas) run only on an empty volume, so reset after changing them.
- MySQL tables are created on first start from [`schema/mysql/schema.sql`](schema/mysql/schema.sql). ERD: [`docs/report/erd.md`](docs/report/erd.md).
- MongoDB collections and indexes are created on first start from [`schema/mongo/init.js`](schema/mongo/init.js). Document shapes: [`schema/mongo/README.md`](schema/mongo/README.md).
- Port already in use: stop other database containers, or change `*_PORT` in `.env`.

### Connect with a GUI client

Values below are the `.env.example` defaults.

| Store | Client | Host / URL | User | Password | Notes |
|---|---|---|---|---|---|
| MySQL | DataGrip | `localhost:3306` | `ecom` (or `root`) | `MYSQL_PASSWORD` (`MYSQL_ROOT_PASSWORD`) | Database `ecommerce` |
| MongoDB | DataGrip | `localhost:27017` | `root` | `MONGO_ROOT_PASSWORD` | Auth database `admin`, database `ecommerce` |
| Redis | [Redis Insight](https://redis.io/insight/) | `localhost:6379` | | | No auth. "Add Redis database", then use the Browser and Workbench tabs |
| Neo4j | Neo4j Browser (built in) | http://localhost:7474, connect URL `neo4j://localhost:7687` | `neo4j` | `NEO4J_PASSWORD` | |

### Quick check from the CLI

```bash
docker exec ecom-mysql mysql -uecom -pecom ecommerce -e "SELECT VERSION();"
docker exec ecom-mongo mongosh -u root -p root --authenticationDatabase admin --quiet --eval "db.getSiblingDB('ecommerce').runCommand({ping: 1})"
docker exec ecom-redis redis-cli ping
docker exec ecom-neo4j cypher-shell -u neo4j -p password "RETURN 1;"
```

## Python environment

Python 3.12+. Start the databases first (see Setup), then pick one of the two paths. Both end with the smoke script, which should print `OK` for all four stores.

### With uv (recommended)

```bash
uv sync
uv run python -m db.smoke
```

Commands in the issues are written as `python -m ...`. With uv, run them as `uv run python -m ...`.

### With pip

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m db.smoke
```

### Adding a dependency

`requirements.txt` is exported from `uv.lock`. Whenever you add a dependency, re-export it and commit both files:

```bash
uv add <package>            # or: uv add --dev <package>
uv export --format requirements-txt --no-hashes -o requirements.txt
```

## Load data

Generate the data, then load each store. Every loader clears its store first, so rerunning gives the same result, and ends with a row count per table or collection (file vs. database) that exits non-zero on a mismatch.

```bash
uv run python -m generator                          # writes data/
uv run python -m loaders.mysql                      # about 1M rows, ~15s
uv run python -m loaders.mongo                      # about 555k documents, ~15s
uv run python -m loaders.redis                      # about 24k keys, ~5s
uv run python -m loaders.neo4j                      # about 130k nodes, 365k relationships, ~25s
uv run python -m loaders.mysql --data generator/samples   # small hand-written dataset
```

After loading all four stores, `uv run python -m generator.check` prints PASS or FAIL for each spec requirement (volumes, time window, Sarah's history, IDs across stores) and each rule the generator promises (the "Rules across files" in [`generator/README.md`](generator/README.md#rules-across-files), event values and shapes) and exits non-zero if any fail. It reads `NOW` from `data/manifest.json` (`--data` for another folder).

The MySQL loader inserts tables in `CREATE TABLE` order of `schema.sql` (FK order) with foreign key checks on, keeping the generator's IDs. If MySQL has no tables, the volume predates the schema: run `docker compose down -v` (see Setup).

The MongoDB loader empties `products` and `events` with `delete_many({})`, which keeps the validator, indexes, and time-series options, then inserts the documents with the types in [`schema/mongo/README.md`](schema/mongo/README.md#types). It stops before changing anything if a collection was not created by `init.js`. If the volume predates the current `init.js`, run `docker compose down -v` and reload every store.

The Redis loader deletes the `recent:`, `stock:`, and `session:` keys (`SCAN` + `UNLINK`, other keys are left alone), then writes them as specified in [`schema/redis/README.md`](schema/redis/README.md): `recent:{user_id}` from view events in the 180 days before the Redis server's current time (each key expires 180 days after its newest view), `stock:{variant_id}` with a 300 s TTL, and Sarah's latest session per device with a 30 min TTL. `stock:` and `session:` keys expire after loading by design, so their counts are only meaningful right after a load.

The Neo4j loader deletes every node (`CALL { DETACH DELETE } IN TRANSACTIONS`), runs [`schema/neo4j/constraints.cypher`](schema/neo4j/constraints.cypher), then `MERGE`s categories, products, users, orders, and one `CONTAINS` per order item in batches, as specified in [`schema/neo4j/README.md`](schema/neo4j/README.md). Neo4j community has a single database, so `pytest` loads the samples into the separate `ecom-neo4j-test` container and never clears the loaded graph.

## Performance

`python -m perf` runs each task's `run()` once untimed as a warm-up (the first call in a process opens connections and compiles plans), then 3 timed times on the loaded stores (garbage collection off while timing, as `timeit` does), records the median and the plan of every query it ran (`EXPLAIN ANALYZE`, MongoDB `explain` with `executionStats`, Neo4j `PROFILE`, Redis command complexity), and writes:

- `perf/runs/<label>/taskNN.json`: one file per task and label (`before` or `after`)
- `perf/results.md`: the before/after table and every plan, with the hand-written notes from `perf/notes.md` (`## Task N` sections) under each task
- `perf/charts/runtime.png` and `perf/charts/examined.png`: runtime and the work each plan reports (rows read, documents examined, db hits), before and after
- `docs/queries.md`: each task's queries and its first 10 result rows

The query indexes added for performance live outside the init schema, in [`schema/mysql/perf-indexes.sql`](schema/mysql/perf-indexes.sql) and [`schema/mongo/perf-indexes.json`](schema/mongo/perf-indexes.json), so "before" can be measured again at any time (except Task 12, whose query was rewritten; its baseline is the original query, see `perf/notes.md`). Loaders keep indexes, so drop them before reloading data.

```bash
uv run python -m perf.indexes drop                  # baseline: keys only
uv run python -m perf --label before
uv run python -m perf.indexes apply                 # add the perf indexes
uv run python -m perf --label after
uv run python -m perf --label after --tasks 2,12    # rerun some tasks only
uv run python -m perf.indexes status
```

`--label before` stops if any perf index is applied, and `--label after` stops if one is missing.

## Code layout and conventions

| Folder | What goes there |
|---|---|
| `schema/` | Schemas and init scripts per store, mounted into the containers: `schema/mysql/`, `schema/mongo/` |
| `db/` | Connection helpers: `mysql_conn()`, `mongo_db()`, `redis_client()`, `neo4j_driver()`. They read `.env`, and fall back to the `.env.example` defaults |
| `generator/` | Data generator, writes JSONL to `data/` (gitignored) |
| `loaders/` | One loader per store: `loaders/<store>.py`, run with `python -m loaders.<store>` (`mysql`, `mongo`, `redis`, `neo4j`) |
| `queries/` | One file per task: `queries/taskNN.py` (`task01` to `task13`) |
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

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for our branch and pull request workflow.
