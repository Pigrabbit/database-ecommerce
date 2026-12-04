# E-Commerce Polyglot Database Project

[![CI](https://github.com/Pigrabbit/database-ecommerce/actions/workflows/ci.yml/badge.svg)](https://github.com/Pigrabbit/database-ecommerce/actions/workflows/ci.yml)

MPCS 53001 Databases, final project ([spec](docs/Project.pdf)). The database backend of an e-commerce platform built on four stores that share the same identifiers (`user_id`, `product_id`, `order_id`, ...).

| Store type | Product | Version |
|---|---|---|
| Relational | MySQL | 8.4 |
| Document | MongoDB | 8.0 |
| Key-value | Redis | 8.8 |
| Graph | Neo4j | 2026.10 Community |
| Application code | Python | 3.12 |

## Quick start

Needs Docker with Compose v2 and [uv](https://docs.astral.sh/uv/) (or Python 3.12 with pip, see [Python environment](#python-environment)).

```bash
cp .env.example .env
docker compose up -d --wait            # start the four databases
uv sync                                # install Python dependencies
uv run python -m db.smoke              # OK for all four stores

uv run python -m generator             # generate the dataset into data/
uv run python -m loaders.mysql         # load each store
uv run python -m loaders.mongo
uv run python -m loaders.redis
uv run python -m loaders.neo4j
uv run python -m generator.check       # PASS/FAIL for every data requirement

uv run python -m queries               # run all 13 tasks and print queries and results
```

## Setup

### Start the databases

```bash
cp .env.example .env
docker compose up -d --wait
docker compose ps
```

All five containers (`ecom-mysql`, `ecom-mongo`, `ecom-redis`, `ecom-neo4j`, `ecom-neo4j-test`) should show `healthy`. `ecom-neo4j-test` (Bolt port 7688, no volume) is a throwaway graph used only by `pytest`.

Schemas are created on the first start of an empty volume: MySQL from [`schema/mysql/schema.sql`](schema/mysql/schema.sql), MongoDB collections, validators, and indexes from [`schema/mongo/init.js`](schema/mongo/init.js).

- Stop: `docker compose down` (data is kept in named volumes)
- Reset: `docker compose down -v` wipes all data. Init scripts run only on an empty volume, so reset after changing them.
- Port already in use: stop other database containers, or change `*_PORT` in `.env`.

### Python environment

With uv:

```bash
uv sync
uv run python -m db.smoke
```

With pip (then drop the `uv run` prefix from the commands below):

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m db.smoke
```

The smoke script prints `OK` for each of the four stores.

### Connect with a GUI client (optional)

Values below are the `.env.example` defaults.

| Store | Client | Host / URL | User | Password | Notes |
|---|---|---|---|---|---|
| MySQL | DataGrip | `localhost:3306` | `ecom` (or `root`) | `MYSQL_PASSWORD` (`MYSQL_ROOT_PASSWORD`) | Database `ecommerce` |
| MongoDB | DataGrip | `localhost:27017` | `root` | `MONGO_ROOT_PASSWORD` | Auth database `admin`, database `ecommerce` |
| Redis | [Redis Insight](https://redis.io/insight/) | `localhost:6379` | | | No auth |
| Neo4j | Neo4j Browser (built in) | http://localhost:7474, connect URL `neo4j://localhost:7687` | `neo4j` | `NEO4J_PASSWORD` | |

## Load data

```bash
uv run python -m generator          # writes data/ (seed 53001, timestamps up to now)
uv run python -m loaders.mysql      # about 1M rows, ~15s
uv run python -m loaders.mongo      # about 555k documents, ~15s
uv run python -m loaders.redis      # about 24k keys, ~5s
uv run python -m loaders.neo4j      # about 130k nodes, 365k relationships, ~25s
uv run python -m generator.check    # PASS/FAIL per requirement, non-zero exit on any FAIL
```

The generator is described in [`generator/README.md`](generator/README.md). `--now 2026-12-03T18:23:13Z` reproduces the dataset used in the report; without it, timestamps end at the current time.

Every loader clears its own store first, so a rerun gives the same result, and ends with a row count per table or collection (file vs. database) that exits non-zero on a mismatch.

| Loader | What it writes | Spec |
|---|---|---|
| `loaders.mysql` | All 23 tables in foreign key order, keeping the generator's IDs | [`schema.sql`](schema/mysql/schema.sql), [ERD](docs/report/erd.md) |
| `loaders.mongo` | `products` and the `events` time-series collection | [`schema/mongo/README.md`](schema/mongo/README.md) |
| `loaders.redis` | `recent:{user_id}`, `stock:{variant_id}` (300 s TTL), and Sarah's `session:` keys (30 min TTL) | [`schema/redis/README.md`](schema/redis/README.md) |
| `loaders.neo4j` | `User`, `Order`, `Product`, `Category` nodes and their relationships | [`schema/neo4j/README.md`](schema/neo4j/README.md) |

If MySQL has no tables, or the MongoDB loader stops because a collection was not created by `init.js`, the volume predates the schema: run `docker compose down -v`, start again, and reload every store.

## Run the queries

```bash
uv run python -m queries            # all 13 tasks
uv run python -m queries 3 12       # some tasks only
uv run python -m queries 13 --all   # every result row instead of the first 10
```

For each task this prints which store answers it and why, every query it ran in the store's own syntax (SQL, MongoDB, Redis commands, Cypher), and the result rows. Each task is one file, [`queries/taskNN.py`](queries/); tasks that span several stores combine the results in its `run()` function. The query text can be pasted as is into DataGrip, mongosh, redis-cli, or Neo4j Browser.

## Performance evaluation

`python -m perf` runs each task's `run()` once as a warm-up, then 3 timed times, and records the median and the plan of every query it ran (`EXPLAIN ANALYZE`, MongoDB `explain` with `executionStats`, Neo4j `PROFILE`, Redis command complexity). It writes:

- [`perf/results.md`](perf/results.md): the before/after table and every plan
- [`perf/charts/`](perf/charts/): runtime and work examined, before and after
- [`docs/queries.md`](docs/queries.md): each task's queries and its first 10 result rows
- `perf/runs/<label>/taskNN.json`: the raw measurements

The indexes added for performance are kept outside the init schema, in [`schema/mysql/perf-indexes.sql`](schema/mysql/perf-indexes.sql) and [`schema/mongo/perf-indexes.json`](schema/mongo/perf-indexes.json), so the baseline can be measured again:

```bash
uv run python -m perf.indexes drop      # baseline: keys only
uv run python -m perf --label before
uv run python -m perf.indexes apply     # add the perf indexes
uv run python -m perf --label after
uv run python -m perf.indexes status
```

`--label before` stops if any perf index is applied, and `--label after` stops if one is missing. Loaders keep indexes, so drop them before reloading data. Task 12's optimization is a rewritten query, not an index; its baseline is the original query (see [`perf/notes.md`](perf/notes.md)).

## Where things are

| Deliverable | Location |
|---|---|
| MySQL DDL and ERD | [`schema/mysql/schema.sql`](schema/mysql/schema.sql), [`docs/report/erd.md`](docs/report/erd.md) |
| MongoDB document structures | [`schema/mongo/init.js`](schema/mongo/init.js), [`schema/mongo/README.md`](schema/mongo/README.md) |
| Redis key structures | [`schema/redis/README.md`](schema/redis/README.md) |
| Neo4j graph model | [`schema/neo4j/README.md`](schema/neo4j/README.md), [`schema/neo4j/constraints.cypher`](schema/neo4j/constraints.cypher) |
| Data generator | [`generator/`](generator/) |
| Loaders | [`loaders/`](loaders/) |
| 13 queries and cross-store code | [`queries/`](queries/) |
| Performance harness and results | [`perf/`](perf/) |
| Report sections | [`docs/report/`](docs/report/) |
| Revision log | [`docs/REVISIONS.md`](docs/REVISIONS.md) |
| Citations | [`docs/CITATIONS.md`](docs/CITATIONS.md) |

## Tests

```bash
uv run pytest
```

Tests marked `db` need the databases running and are skipped otherwise. CI runs them all against the Compose databases.

See [CONTRIBUTING.md](CONTRIBUTING.md) for our workflow and code conventions.
