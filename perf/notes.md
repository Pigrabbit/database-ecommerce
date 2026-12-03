# Perf notes

Hand-written notes, inserted under each task in `perf/results.md` by `python -m perf`. Indexes are in `schema/mysql/perf-indexes.sql` and `schema/mongo/perf-indexes.json`; the baseline has only primary keys, unique keys, and the indexes InnoDB creates for foreign keys.

## Task 3

`idx_product_variant_stock (stock_qty)` turns the table scan plus sort into a range scan over the 1,337 low-stock variants, already in `ORDER BY stock_qty, variant_id` order because InnoDB appends the primary key to every secondary index. Runtime does not change: `product_variant` has about 13,000 short rows that sit in the buffer pool, and the range scan pays a primary-key lookup per row instead. The index is kept because it removes the full scan, and the gap grows with the catalog. Most of the task's time is the MongoDB `$in` over about 1,100 product IDs and the transfer of 1,337 rows.

## Task 7

`idx_cart_status (status)` replaces the scan of every cart with a lookup of the `ACTIVE` ones (about 3,000 of 138,000). The rest of the time is the join to `cart_item` and `product_variant` and the `GROUP BY`.

## Task 8

No new index needed: Sarah has 7 orders, and every join is a primary-key, foreign-key, or unique-key lookup. With `idx_orders_user_purchase` applied, the optimizer reads `orders` through that index instead of `fk_orders_user` (both start with `user_id`); the plan stays a lookup and the runtime stays within noise.

## Task 9

No new index needed: 2 returns, reached through `fk_orders_user` → `fk_return_request_order` → unique keys. After `idx_orders_user_purchase` is applied, the `orders` access stays a covering lookup, since the query reads only `order_id`, which every secondary index carries.

## Task 10

Already a lookup on `user_id` (7 orders). `idx_orders_user_purchase` makes it a covering lookup; the runtime was already at the floor of a round trip.

## Task 11

`idx_cart_created_status (created_at, status)` is a covering index: the range scan reads only the carts created in the past 30 days (about 28,000) and never touches the table rows.

## Task 13

The task returns every user, so reading all 11,000 users (the covering scan on the primary key) stays. `idx_orders_user_purchase (user_id, order_type, status, ordered_at)` makes the per-user lookup into `orders` covering: the filter and `MAX(ordered_at)` are answered from the index without reading about 108,000 order rows.
