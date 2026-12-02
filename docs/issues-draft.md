# Issue draft

Labels: `infra`, `generator`, `mysql`, `mongo`, `redis`, `neo4j`, `query`, `perf`, `report`, `critical-path`
Milestones: Build (12/1), Perf (12/2), Submission (12/4)
`critical-path`: everything else waits on these. Filter by this label to spot the bottleneck before 12/1.
Assignees: DH = Pigrabbit, RH = ryan-hsu-17
Size: S = under 2h, M = 2–4h, L = over 4h

Every issue body follows:

```
## Goal
## Description
## Done when
- [ ] ...
Depends on: #...
```

---

## Dependencies

An arrow means "must be done before". Red = `critical-path`. Dashed = "follow the pattern of".

```mermaid
flowchart TD
    I1["1 Docker Compose"] --> I2["2 Python skeleton"]
    I1 --> I3["3 MySQL DDL"]
    I1 --> I4["4 Mongo collections"]
    I1 --> I5["5 Redis keys"]
    I1 --> I6["6 Neo4j model"]
    I7["7 Revision log"]

    I3 --> I8a["8a Generator contract"]
    I4 --> I8a
    I8a --> I8b["8b Generator"]
    I8a --> I9["9 Sarah's history"]

    subgraph Loaders
        I10["10 MySQL loader"]
        I11["11 Mongo loader"]
        I12["12 Redis loader"]
        I13["13 Neo4j loader"]
    end
    I2 --> Loaders
    I8a -->|"write code"| Loaders
    I8b -->|"final load"| Loaders
    I9 -->|"final load"| Loaders
    I3 --> I10
    I4 --> I11
    I5 --> I12
    I6 --> I13
    I10 -.-> I11
    I10 -.-> I12
    I10 -.-> I13
    Loaders --> I14["14 Data checks"]

    subgraph MySQLTasks["MySQL tasks"]
        T3["Task 3"]
        T7["Task 7"]
        T8["Task 8"]
        T9["Task 9"]
        T10["Task 10"]
        T11["Task 11"]
        T13["Task 13"]
    end
    subgraph MongoTasks["MongoDB tasks"]
        T1["Task 1"]
        T5["Task 5"]
        T6["Task 6"]
    end
    T4["Task 4 (Mongo + MySQL)"]
    T2["Task 2 (Redis)"]
    T12["Task 12 (Neo4j)"]

    I10 --> MySQLTasks
    I11 --> MongoTasks
    I10 --> T4
    I11 --> T4
    I12 --> T2
    I13 --> T12

    I2 --> I28["28 Perf harness"]
    I28 --> I29["29 Baseline run"]
    I14 --> I29
    MySQLTasks --> I29
    MongoTasks --> I29
    T4 --> I29
    T2 --> I29
    T12 --> I29
    I29 --> I30["30 Optimize MySQL + MongoDB"]
    I29 --> I31["31 Optimize Redis + Neo4j"]

    I3 --> W32["32 write-up: 1.1–1.3, 1.6"]
    I5 --> W33["33 / 36 write-ups: 1.4, 1.8"]
    I30 --> W34["34 write-up: 1.5"]
    W35["35 write-up: 1.7"]
    I4 --> W37["37 write-up: 1.9"]
    I6 --> W38["38 write-up: 1.10"]

    W32 --> I39["39 Report assembly"]
    W33 --> I39
    W34 --> I39
    W35 --> I39
    W37 --> I39
    W38 --> I39
    I30 --> I39
    I31 --> I39
    I28 --> I41["41 README + fresh-clone test"]
    I7 --> I42["42 Contributions + submit"]
    I39 --> I42
    I41 --> I42
    I40["40 Citations"] --> I42

    classDef critical fill:#fde2e2,stroke:#d33,stroke-width:2px
    class I1,I3,I4,I8a,I8b,I9 critical
```

The longest chain is 1 → 3/4 → 8a → 8b → loaders → tasks → 29 → 30 → 34 → 39 → 42. Everything from #8b to #42 has to fit between 11/29 and 12/4, so a slip in #8a or #8b pushes everything after it. #8a is what unblocks parallel work: once it lands, loaders and queries can be written against the sample files without waiting for the full dataset.

---

## Build (12/1)

### Foundation

### 1. Docker Compose for all four databases
- Labels: infra, critical-path · Assignee: DH · Size: S
- Goal: Everyone can start MySQL, MongoDB, Redis, and Neo4j with one command.
- Description: `docker-compose.yml` with pinned versions, named volumes, ports, and credentials from `.env`. Add `.env.example` and a Setup section in README.
- Done when:
  - [ ] `docker compose up -d` starts all four, and each one accepts a connection
  - [ ] Versions are listed in the README table
  - [ ] `.env.example` is committed, `.env` is not

### 2. Python project skeleton
- Labels: infra · Assignee: DH · Size: M
- Goal: Shared code layout so loaders, queries, and perf scripts don't each reinvent connections, and the perf harness can run every query the same way.
- Description: A uv project (`pyproject.toml` + `uv.lock`, `requires-python = ">=3.12"`), a `db/` module with one connection helper per store (reads `.env`), and folders `generator/`, `loaders/`, `queries/`, `perf/`. `requirements.txt` is exported from the lock file (`uv export --format requirements-txt --no-hashes -o requirements.txt`) so pip users can install without uv. Commands in these issues are written as `python -m ...`; with uv, run them as `uv run python -m ...`. Conventions:
  - Loaders: `loaders/<store>.py`, run with `python -m loaders.<store>`
  - Queries: the raw query in `queries/taskNN.<sql|js|redis|cypher>`, and `queries/taskNN.py` exposing `run()` that executes it and returns the rows. Cross-store tasks put the combining code in `run()`.
- Done when:
  - [ ] `uv sync` installs everything on Python 3.12+
  - [ ] `pip install -r requirements.txt` also works, and README says to re-export it whenever a dependency is added
  - [ ] A smoke script connects to all four stores and prints OK
  - [ ] Both setup paths and the conventions above are in README
- Depends on: #1

### 3. MySQL DDL
- Labels: mysql, critical-path · Assignee: DH · Size: M
- Goal: Final MySQL schema, created from a script.
- Description: Turn the ERD in the design draft (`docs/design/dh.md`) into `schema/mysql/schema.sql` with data types, PK/FK, and unique keys. Only keys at this stage: query-specific indexes are added in #30, so every task has a baseline to compare against. The design draft stays as is; the final ERD goes to `docs/report/erd.md`. Mount `schema/mysql/` into the MySQL container's `/docker-entrypoint-initdb.d` so the schema is created on first start. Init scripts run only when the data volume is empty, so re-applying the schema means `docker compose down -v` (README should say so). The SQL can be written before #1 lands; wiring it into compose needs #1.
- Done when:
  - [ ] Running the script on an empty DB creates every table without errors
  - [ ] `docker compose down -v && docker compose up -d` starts MySQL with every table already created
  - [ ] Columns that Tasks 7–9 read exist: `cart_item.quantity`, `order_item.quantity`, shipping option name and fee, payment method type / brand / last 4, order subtotal / tax / shipping fee, `payment.amount`, `return_item.quantity`
  - [ ] Status and type columns (cart, order, return) use ENUM or CHECK. #8a copies these value lists.
  - [ ] `docs/report/erd.md` matches the DDL (crow's foot, every column with its type, keys, cardinality)
  - [ ] Revision log entries for changes from the design draft
- Depends on: #1

### 4. MongoDB collections and indexes
- Labels: mongo, critical-path · Assignee: DH · Size: M
- Goal: Final document shapes for `products` and `events`.
- Description: `schema/mongo/` with example documents and an init script (`init.js`) that creates the `products` and `events` collections and their indexes. `products` follows 1.3 in the design draft (`_id` = `product_id` as Int64, category attributes, `variants[]` with options). `events` holds views, searches, clicks, and cart actions with `user_id`, `session_id`, `type`, `ts`, and type-specific fields. Decide Open Questions 2 and 4 in the design draft (copy `category_id`, name, price into `products`?). Only `_id` and the products text index here; query indexes such as `{user_id, type, ts}` on events come in #30. Mount `schema/mongo/init.js` into the MongoDB container's `/docker-entrypoint-initdb.d`; the image runs it with `mongosh` on first start. Use `db.getSiblingDB("<db name>")` in the script so it targets our database rather than the default one. As with MySQL, it runs only when the data volume is empty.
- Done when:
  - [ ] `docker compose down -v && docker compose up -d` starts MongoDB with both collections and their indexes (`db.products.getIndexes()` shows the text index)
  - [ ] One example document per category and per event type
  - [ ] A field table per event type (field, type, example)
  - [ ] Decisions on Open Questions 2 and 4 are in the revision log
- Depends on: #1

### 5. Redis key design
- Labels: redis · Assignee: RH · Size: S
- Goal: Decide and document every Redis key.
- Description: `session:{session_id}`, `stock:{variant_id}`, and `recent:{user_id}` (sorted set, score = view timestamp) from the 1.6 data flow in the design draft. For each: type, value format, TTL, who writes it, and how it is rebuilt.
- Done when:
  - [ ] `schema/redis/README.md` lists each key with the fields above
  - [ ] It covers how Task 2 (last 5 viewed in 6 months) is answered, with the exact commands
- Depends on: #1

### 6. Neo4j graph model
- Labels: neo4j · Assignee: RH · Size: S
- Goal: Graph model for Part 1.10 and Task 12.
- Description: Nodes (`User`, `Product`, `Category`, `Order`), relationships (`PLACED`, `CONTAINS`, `IN_CATEGORY`), properties, and uniqueness constraints on IDs. Use the same IDs as MySQL. This settles Open Question 3 in the design draft. Task 12 has to find orders that contain headphones, so the category must be reachable from `Product`, either as a node or a property.
- Done when:
  - [ ] `schema/neo4j/constraints.cypher` runs
  - [ ] A diagram (Mermaid or image) of nodes and relationships is in `schema/neo4j/README.md`
  - [ ] The decision on Open Question 3 is in the revision log
- Depends on: #1

### 7. Revision log
- Labels: report · Assignee: DH · Size: S
- Goal: Start the revision log the spec requires (5+ entries: component, change, rationale, date).
- Description: Create `docs/REVISIONS.md` and record the design changes so far (e.g. the 1.1 rows added after reading the story again, cart history kept in MySQL, variants split between MySQL and MongoDB). #3, #4, #6, #8a, and #30 each add an entry when they change the design draft.
- Done when:
  - [ ] File exists with at least 2 real entries
  - [ ] CONTRIBUTING mentions adding an entry when a PR changes the design
  - [ ] At least 5 entries before #42

### Data

### 8a. Generator contract
- Labels: generator, critical-path · Assignee: DH · Size: M
- Target: 11/28
- Goal: Pin down every field and value the loaders and queries read, so #10–#13 and the queries can be written before the generator runs.
- Description: `generator/README.md` with:
  - One table per JSONL file: field, type, example
  - ID rule: the generator assigns every bigint ID, and loaders insert them as-is (no AUTO_INCREMENT on load), so IDs match across stores
  - Value lists: category names (exact spelling), cart / order / return status and type (from #3), event `type`, device
  - Time: how `NOW` is set (generation time by default, `--now` to override), the timezone timestamps are stored in, and the timezone Task 6 uses for its time-of-day buckets
  - Sarah's fixed `user_id`
  - `--scale` flag (e.g. `--scale 0.01` for a small dataset to develop against)
  - A few hand-written lines per file in `generator/samples/`
- Done when:
  - [ ] README covers every item above
  - [ ] Sample files exist for every JSONL file
  - [ ] RH confirms in review that #12 and #13 can be written from it
  - [ ] Revision log entry for changes from the design draft (e.g. the ID rule)
- Depends on: #3, #4

### 8b. Data generator
- Labels: generator, critical-path · Assignee: DH · Size: L
- Target: 11/29
- Goal: One generator produces every entity with consistent IDs, so all loaders read the same data.
- Description: Python + Faker, fixed seed, a single `NOW` anchor. Writes JSONL to `data/` (gitignored) exactly as #8a describes. Timestamps spread over the 12 months before `NOW`. Volumes about 10% above the minimums (10k users, 5k products across fashion / headphones / home décor plus others, 100k orders, 500k events) so no check lands on the edge. Tables that no task reads (`shipment`, the status history tables, `notification`, `tax_rate`) get a small number of rows.
- Done when:
  - [ ] `python -m generator` writes every file in a few minutes, and `--scale 0.01` finishes in seconds
  - [ ] Output matches #8a field for field
  - [ ] Volumes meet the minimums
  - [ ] A short data summary for the report (volumes, date range, categories)
- Depends on: #8a

### 9. Sarah's history
- Labels: generator, critical-path · Assignee: DH · Size: M
- Target: 11/29
- Goal: Sarah has everything the tasks need, defined by hand instead of left to chance.
- Description: Fixed user "Sarah" (the `user_id` from #8a), written by the same `python -m generator` run, with: 5+ orders in the past 12 months (at least one with headphones), at least one return (one refund and one exchange if possible), product views in the past 6 months, searches in the past 30 days across all four time-of-day buckets, and carts on at least two devices.
- Done when:
  - [ ] Every item in the spec's Sarah list is in the generated files (#14 checks it)
- Depends on: #8a

### 10. MySQL loader
- Labels: mysql, generator · Assignee: DH · Size: M
- Goal: Load generator output into MySQL quickly.
- Description: Bulk insert (`LOAD DATA` or batched `executemany`) in FK order with the generator's IDs. Idempotent (truncate and reload). This is the first loader and sets the pattern for #11–#13: file layout, reading JSONL from `data/`, batching, reload, and a count report at the end.
- Done when:
  - [ ] Full load finishes and row counts match the JSONL files
- Depends on: #2, #3, #8a (write code), #8b, #9 (final load)

### 11. MongoDB loader
- Labels: mongo, generator · Assignee: DH · Size: S
- Goal: Load products and events into MongoDB.
- Description: `insert_many` in batches, IDs stored as Int64 (not ObjectId). pymongo writes Python ints that fit in 32 bits as int32, so wrap IDs with `bson.Int64`. Collections and indexes already exist from the #4 init script, so the loader only clears and inserts documents.
- Done when:
  - [ ] Document counts match the JSONL files
  - [ ] `products._id` values match MySQL `product_id`s
- Depends on: #2, #4, #8a (write code), #8b, #9 (final load)

### 12. Redis loader
- Labels: redis, generator · Assignee: RH · Size: M
- Goal: Fill Redis from the generated data.
- Description: Follow the pattern in #10. Build:
  - `recent:{user_id}` from view events: `ZADD` with score = view time (epoch seconds), member = `product_id`, keeping only the past 6 months
  - `stock:{variant_id}` from variant stock, with the TTL from #5
  - A few `session:{session_id}` keys

  Use a pipeline (`r.pipeline(transaction=False)`) and execute every ~10k commands. Delete the three key prefixes before loading so a rerun gives the same result. Develop against `generator/samples/` and `--scale 0.01` first.
- Done when:
  - [ ] `python -m loaders.redis` prints the key count per prefix
  - [ ] `ZREVRANGE recent:<sarah_id> 0 4 WITHSCORES` returns 5 products viewed in the past 6 months
  - [ ] Running it twice gives the same counts
- Depends on: #2, #5, #8a (write code), #8b, #9 (final load)

### 13. Neo4j loader
- Labels: neo4j, generator · Assignee: RH · Size: M
- Goal: Build the co-purchase graph from orders.
- Description: Follow the pattern in #10. Run `constraints.cypher` (#6) before loading: `MERGE` without a uniqueness constraint scans every node and gets very slow at 100k orders. Load nodes first, then relationships, with `UNWIND $rows AS row ... MERGE` in batches of 1k–5k rows. Clear the graph before loading so a rerun gives the same result. Develop against `generator/samples/` and `--scale 0.01` first.
- Done when:
  - [ ] Node and relationship counts are reported
  - [ ] `Order` count matches MySQL `orders`, and `CONTAINS` count matches `order_item`
  - [ ] Running it twice gives the same counts
- Depends on: #2, #6, #8a (write code), #8b, #9 (final load)

### 14. Data checks
- Labels: generator · Assignee: RH · Size: M
- Goal: One script confirms the dataset meets the spec.
- Description: Checks, each printed as PASS/FAIL:
  - Volumes: users ≥ 10k, products ≥ 5k, orders ≥ 100k, events ≥ 500k
  - Every timestamp falls between `NOW` − 12 months and `NOW`
  - Sarah: 5+ orders in the past 12 months, one with headphones, at least one return, views in the past 6 months, searches in the past 30 days in all four time-of-day buckets, carts on 2+ devices
  - ID consistency: a sample of `product_id`s exists in MySQL, MongoDB, and Neo4j; every `variant_id` in MongoDB `variants[]` exists in MySQL; every member of Sarah's `recent:` set exists in MySQL
- Done when:
  - [ ] `python -m generator.check` prints PASS/FAIL per check, and everything passes on the full dataset
- Depends on: #10–#13

### Queries

One issue per task. Each one:
- Goal: Task N from Part 2, run against the full dataset.
- Description: Query in the store's own language, saved per the #2 convention (`queries/taskNN.<ext>` + `queries/taskNN.py`), plus a short note on why this store. #17 (Task 3) is the first query PR and sets the pattern. Use the current time (`NOW()`, `$$NOW`, etc.) instead of a hard-coded date. Sarah = the `user_id` in #8a.
- Done when:
  - [ ] Query runs and the output (or a screenshot) is in the PR
  - [ ] Result makes sense for Sarah / the dataset

| # | Task | Store | Labels | Assignee | Depends on |
|---|---|---|---|---|---|
| 15 | 1. Fashion products with attributes | MongoDB | query, mongo | RH | #11 |
| 16 | 2. Sarah's last 5 viewed, past 6 months | Redis | query, redis | RH | #12 |
| 17 | 3. Variants with stock < 5 | MySQL | query, mysql | DH | #10 |
| 18 | 4. Fashion in blue or size large | MongoDB (+ MySQL if "available" = in stock) | query, mongo | DH | #10, #11 |
| 19 | 5. View count per product | MongoDB | query, mongo | RH | #11 |
| 20 | 6. Sarah's searches, past 30 days, by frequency and time of day | MongoDB | query, mongo | DH | #11 |
| 21 | 7. Active carts: last device, item count, total | MySQL | query, mysql | RH | #10 |
| 22 | 8. Sarah's orders with items, payment, shipping, status | MySQL | query, mysql | DH | #10 |
| 23 | 9. Sarah's returns with refund/exchange status and fees | MySQL | query, mysql | DH | #10 |
| 24 | 10. Average days between Sarah's purchases | MySQL | query, mysql | RH | #10 |
| 25 | 11. % of carts in past 30 days never converted | MySQL | query, mysql | RH | #10 |
| 26 | 12. Top 3 co-purchased with headphones | Neo4j | query, neo4j | RH | #13 |
| 27 | 13. Days since last purchase and order count per user | MySQL | query, mysql | RH | #10 |

#18 also decides Open Question 1 in the design draft (does "available" mean in stock?) and needs app code in `run()` that combines the results.

---

## Perf (12/2)

Baseline approach: #3 and #4 create only keys and the products text index. #29 measures that baseline, and #30 / #31 add query-specific indexes, denormalization, or caching, so every optimized task has a before/after pair.

### 28. Perf harness
- Labels: perf · Assignee: DH · Size: M
- Goal: One command measures all 13 tasks the way the spec asks.
- Description: Import each `queries/taskNN.py` and call `run()` 3 times, record the median (including app code for cross-store tasks), capture `EXPLAIN ANALYZE` / `explain("executionStats")` / `PROFILE` output (Redis: note the commands and their complexity), and write a markdown table to `perf/results.md`. `--label before|after` keeps both runs. Built early against stub tasks using the #2 convention.
- Done when:
  - [ ] `python -m perf` produces the table for every task that exists
- Depends on: #2

### 29. Baseline run
- Labels: perf · Assignee: RH · Size: S
- Goal: "Before" numbers for all 13 tasks on the full dataset.
- Description: Run `python -m perf --label before` on the full load with the #3 / #4 schema. Mark every task over 2 s, and every plan with a full table scan or `COLLSCAN`.
- Done when:
  - [ ] `perf/results.md` has the before table and plans for all 13 tasks, committed
  - [ ] Slow or full-scan tasks are listed in the PR
- Depends on: #14, #15–#27, #28

### 30. Optimize MySQL + MongoDB tasks
### 31. Optimize Redis + Neo4j tasks
- Labels: perf + store · Assignee: #30 DH, #31 RH · Size: M (#30), S (#31)
- Goal: Every task under 2 seconds, with before and after numbers.
- Description: For any task over 2 s or with a full scan, find the bottleneck from the plan, apply an index, denormalization, or cache, and run `python -m perf --label after`. For tasks already fast (likely Task 2 and Task 12), keep the plan and a short note on why they are fast.
- Done when:
  - [ ] Before/after runtimes and plans are in `perf/results.md`
  - [ ] Design changes are added to the revision log
- Depends on: #29

---

## Submission (12/4)

### 32–38. Part 1 write-ups
One issue each. Goal: a report-ready section that matches what we actually built.

| # | Section | Assignee | Depends on |
|---|---|---|---|
| 32 | 1.1 DB choice, 1.2 ERD, 1.3 Varying attributes, 1.6 Data flow (from the design draft, updated to match the build) | DH | #3, #4 |
| 33 | 1.4 Session management | RH | #5 |
| 34 | 1.5 Denormalization (read/write, consistency, storage trade-offs) | DH | #30 |
| 35 | 1.7 Challenges + payment data security (tokens only, PCI DSS) | DH | |
| 36 | 1.8 In-memory storage and sync strategy | RH | #5 |
| 37 | 1.9 Behavior tracking | DH | #4 |
| 38 | 1.10 Graph model and why a graph beats joins | RH | #6 |

Done when: the section is in `docs/report/` and reviewed by the other teammate.

### 39. Report assembly
- Labels: report · Assignee: DH · Size: L
- Goal: One PDF with every section, diagram, query, result, and perf number in place.
- Description: Pick the export path early: Mermaid diagrams do not render in a plain Markdown-to-PDF export.
- Done when:
  - [ ] Every rubric item has a section
  - [ ] Exported to PDF
- Depends on: #30, #31, #32–#38

### 40. Citations and AI use
- Labels: report · Assignee: DH, RH · Size: S
- Goal: Every external source and AI interaction is cited, with what we learned and whether we agreed.
- Done when:
  - [ ] Each member adds their own entries to `docs/CITATIONS.md`

### 41. README final + fresh-clone test
- Labels: infra · Assignee: RH · Size: M
- Goal: A grader can set up, load, and run everything from the README alone.
- Description: RH writes the README. DH runs the fresh-clone test, since it has to be someone other than the author.
- Done when:
  - [ ] DH clones fresh, follows only the README, and runs all 13 queries
- Depends on: #1, #8b, #28

### 42. Contributions and submission
- Labels: report · Assignee: DH · Size: S
- Goal: Submit on time.
- Done when:
  - [ ] Contributions section lists what each member did
  - [ ] Report PDF, revision log, and repo link (or zip) are submitted on Canvas
- Depends on: #7, #39, #40, #41
