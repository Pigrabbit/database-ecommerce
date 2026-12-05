# Performance evaluation

## Method

`python -m perf` runs each task's `run()` once untimed as a warm-up, since the first call in a process opens connections and compiles plans. It then times 3 more runs with garbage collection off, as `timeit` does, and reports the median. For tasks that span several stores, the time covers every query and the application code that combines them. Every query a task runs is recorded with its plan: MySQL `EXPLAIN ANALYZE`, MongoDB `explain` with `executionStats`, Neo4j `PROFILE`, and the documented time complexity of each Redis command.

All four stores ran in Docker on one laptop (Apple silicon, 14 CPUs) with the dataset described in Generated data. "Before" is the baseline schema: primary keys, unique keys, the indexes InnoDB creates for foreign keys, and the indexes MongoDB needs for `_id` and the time-series collection. "After" adds the performance indexes, which are kept outside the init schema in [`schema/mysql/perf-indexes.sql`](../../schema/mysql/perf-indexes.sql) and [`schema/mongo/perf-indexes.json`](../../schema/mongo/perf-indexes.json) so the baseline can be measured again at any time.

## Summary

Every task finished well under the 2-second limit even before optimization. The slowest was Task 12 at 210 ms before and Task 5 at 193 ms after. We still looked at each plan for full scans and wasted work, and kept a change only when it removed real work at an acceptable write cost:

- **Kept, 5 indexes:** MySQL `cart (status)` for Task 7, `cart (created_at, status)` for Task 11, and `orders (user_id, order_type, status, ordered_at)` for Tasks 10 and 13; MongoDB `products {category, _id}` for Tasks 1 and 4 and `events {meta.user_id, meta.type, ts}` for Task 6 (revisions 21, 22, 25).
- **Rewritten query:** Task 12's Cypher counts orders per product before it looks up categories: 2.55M db hits down to 491k, 210 ms down to 65 ms (revisions 23, 26).
- **Tried and removed, 2 indexes:** `product_variant (stock_qty)` for Task 3 and `events {meta.type}` for Task 5. Neither saved measurable time, and the first adds a cost to every stock write (revision 24).
- **Full scans we kept:** Task 3 (a small table that sits in memory, see Task 3 below), Task 5 (an aggregation over every view event, which no index makes cheaper), and Task 13 (it returns every user, so reading every user is the job).

Full plans for every query, before and after, are in [`perf/results.md`](../../perf/results.md). Below are the parts of each plan that the decisions rest on.
