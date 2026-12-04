# Perf notes

Hand-written notes, inserted under each task in `perf/results.md` by `python -m perf`. Indexes are in `schema/mysql/perf-indexes.sql` and `schema/mongo/perf-indexes.json`; the baseline has only primary keys, unique keys, and the indexes InnoDB creates for foreign keys.

## Workload classification

A plain OLTP/OLAP split leaves four or five tasks on the boundary, so the tasks are sorted on two axes: does the query touch one entity (Sarah, one product) or scan a whole table, and is the result for an end user's screen or for internal use (operations, analytics, recommendations)?

| Class | Tasks | In a real application |
|---|---|---|
| OLTP: one entity, on a user's screen, in real time | 1 (fashion category page), 2 (recently viewed widget), 4 (filtered search), 8 (order history), 9 (return history) | Served from indexes on the primary database. Task 1 would be paginated; Task 4 is often served by a search engine. |
| Operational: current state over the whole table, back office | 3 (variants with fewer than 5 in stock), 7 (active carts with devices, quantities, and totals) | Not OLAP (no history is aggregated) and not OLTP (not one user). Runs on a read replica: inventory alerts, merchandising dashboards, cart monitoring and abandoned-cart campaigns. |
| OLAP: aggregate the full history | 5 (views per product), 11 (abandoned-cart rate over 30 days), 13 (days since each user's last purchase and order count) | Popularity reports, funnel KPIs, RFM segments and CRM batches. Belongs in a warehouse, a batch job, or a rollup table refreshed on a schedule. |
| Per-user analytics, or computed offline and served online | 6 (Sarah's searches by frequency and time of day), 10 (Sarah's average days between purchases), 12 (top 3 products bought with headphones) | Aggregation like OLAP, but scoped to one user so the cost is OLTP-sized; used for repurchase reminders and personalization. Task 12 is a recommendation: compute it in a batch, then serve the result on the product page ("frequently bought together"). |

How this guided the indexes:

- OLTP tasks get indexes, because they run on every page view and the index pays for itself.
- Operational tasks do not get an index on a hot write column. If low stock had to be fast on Task 3, a counter or rollup kept by the stock writes would be the alternative.
- OLAP tasks are better to be answered with rollups or precomputation rather than more indexes. In production, a Redis counter per product, synced to the database periodically, or a scheduled rollup would serve it. (Task 5)

## Task 1

`products_category {category: 1, _id: 1}` lets the find read only the fashion products (1,680 index keys and documents instead of all 5,500), already in `_id` order for the sort. Before, the planner walked the whole `_id_` index for the sort and filtered every document.

## Task 2

Redis: `ZRANGE recent:1 +inf (… BYSCORE REV LIMIT 0 5` is O(log N + M) with M = 5 and N at most 100 (the trim in revision 14), then a MongoDB find by `_id` for the five names. Nothing to optimize; at about 1 ms the median moves by a millisecond between runs.

## Task 3

`idx_product_variant_stock (stock_qty)` was added and then removed; the plan is back to the table scan plus sort. The index turned the scan into a range scan over the 1,337 low-stock variants, but the gain was small and the cost is on a hot write: `stock_qty` changes on every order and every restock, so each of those writes would also update a secondary index, to speed up a back-office query. `product_variant` has about 13,000 short rows that sit in the buffer pool, and at about 10% selectivity the range scan pays a primary-key lookup per row, so it is not much cheaper than the scan. Measured alternately 41 times, the MySQL query took a median of 8.4 ms with the index and 11.7 ms with `IGNORE INDEX`, and `EXPLAIN ANALYZE` showed 1.2 ms against 2.5 ms on the server; the whole task took 17.5 ms with the index and 20.5 ms without it. Most of the task's time is the MongoDB `$in` over about 1,100 product IDs and the transfer of 1,337 rows. A full scan of a small table is fine for a back-office report; in production it would run on a read replica, away from checkout. The 3-run task medians also move between batches on the same machine by more than this difference, so the before/after numbers in the table do not show it.

## Task 4

Same index as Task 1: 1,680 fashion documents examined instead of 5,500; the `$or` on `variants.color_family` and `variants.options.size` is checked on those documents only.

## Task 5

`events_type {"meta.type": 1}` was added and then removed. It let the `$match` read only the `view` buckets (65,630 of 168,295), but the runtime stayed about 195 ms: the cost is unpacking and grouping all 314,000 view events, which the task needs, plus the `$unionWith` that reads all 5,500 products so products with no views are listed (the `COLLSCAN` on `products`). An index cannot make an aggregation over every view event cheaper. Its write cost is small, since a `meta` index on a time-series collection changes only when a new bucket opens (revision 25), but an index that saves no time is not worth keeping. This is an analytics query, and it stays under 2 s without help. Two ways to make it fast, neither implemented: (a) a counter, Redis `ZINCRBY product_views 1 <product_id>` on each view event; the sorted set gives the ordered result directly, and the counts are synced to MongoDB or MySQL periodically; (b) a rollup, a daily `product_daily_views(date, product_id, views)` table or collection, updated incrementally because past days never change, and summed at read time. Both store derived data, a denormalization the team decided against for now (rev 8 stays the 1.5 example).

## Task 6

`events_user_type_ts {"meta.user_id": 1, "meta.type": 1, ts: 1}` goes straight to Sarah's search buckets in the 30-day window (6 buckets instead of 50,226 checked by time only). The time-series collection's default index is on the whole `meta` object, which a filter on `meta.user_id` and `meta.type` cannot use.

## Task 7

`idx_cart_status (status)` replaces the scan of every cart with a lookup of the `ACTIVE` ones (about 3,000 of 138,000). The rest of the time is the join to `cart_item` and `product_variant` and the `GROUP BY`.

## Task 8

No new index needed: Sarah has 7 orders, and every join is a primary-key, foreign-key, or unique-key lookup. `idx_orders_user_purchase` also starts with `user_id`, so the optimizer may read `orders` through it instead of `fk_orders_user`; either way the plan stays a lookup and the runtime stays within noise.

## Task 9

No new index needed: 2 returns, reached through `fk_orders_user` → `fk_return_request_order` → unique keys. After `idx_orders_user_purchase` is applied, the `orders` access stays a covering lookup, since the query reads only `order_id`, which every secondary index carries.

## Task 10

Already a lookup on `user_id` (7 orders). `idx_orders_user_purchase` makes it a covering lookup; the runtime was already at the floor of a round trip.

## Task 11

`idx_cart_created_status (created_at, status)` is a covering index: the range scan reads only the carts created in the past 30 days (about 28,000) and never touches the table rows.

## Task 12

Rewritten, no index: the original query expanded `(p)-[:IN_CATEGORY]->(c)` for each of the 143,955 order-product rows before counting, which was 1.6M of its 2.55M db hits. The new query keeps each headphones order once (`WITH DISTINCT o`), counts orders per product first (5,403 products), and the planner sorts those counts before it follows `IN_CATEGORY`, from the top down, stopping once 3 products outside headphones pass the filter: 3 expansions and 12 db hits instead of 1.6M. 491,205 db hits in total, same three rows. The plan already started from a unique-index seek on `Category(name)`, so there was no scan to remove. The `before` numbers come from the original query (commit `81b315a^`, also kept as `ORIGINAL` in `tests/test_task12.py`); rerunning `--label before` now measures the rewritten query.

## Task 13

The task returns every user, so reading all 11,000 users (the covering scan on the primary key) stays. `idx_orders_user_purchase (user_id, order_type, status, ordered_at)` makes the per-user lookup into `orders` covering: the filter and `MAX(ordered_at)` are answered from the index without reading about 108,000 order rows.
