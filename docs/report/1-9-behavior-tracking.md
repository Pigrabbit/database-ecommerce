# 1.9 Behavior tracking

Behavior data looks nothing like order data. It is written far more often than it is read, never updated, always queried by time range, and each event type carries different fields. Losing a few events is acceptable; slowing down a page to record one is not. We keep it out of MySQL and store it in a **MongoDB time-series collection**, with a small Redis copy for the one view that pages show (recently viewed). Full spec: [`schema/mongo/README.md`](../../schema/mongo/README.md).

## What we capture

Every event has `ts` (UTC), `meta = {user_id, type, device}`, and the `session_id` of the Redis session, which groups the events of one visit.

| `meta.type` | Extra fields | Captures | Count |
|---|---|---|---:|
| `view` | `product_id`, `duration_sec` | Product page views and **time spent on the page**, sent when the shopper leaves the page | 314,067 |
| `click` | `product_id`, `source` (`search`, `category`, `recently_viewed`, `recommendation`), `position` | Clicks on product links, and where the link was | 101,506 |
| `cart_add`, `cart_update`, `cart_remove` | `cart_id`, `product_id`, `variant_id`, `quantity` | Cart actions, including ones later undone, which MySQL `cart_item` does not keep | 71,997 / 8,425 / 2,078 |
| `search` | `term`, `results_count` | Search queries, including those with no results | 51,928 |

Counts are from the loaded dataset: 550,001 events from 11,000 users over one year.

## How it is stored

```js
db.createCollection("events", {
  timeseries: { timeField: "ts", metaField: "meta", granularity: "hours" }
})
```

```js
{ ts: ISODate("2026-12-03T18:23:09Z"),
  meta: { user_id: 3477, type: "cart_add", device: "MOBILE" },
  session_id: "ad9c07ee-…", cart_id: 127899, product_id: 345, variant_id: 885, quantity: 1 }
```

- **Buckets.** MongoDB groups events with the same `meta` into bucket documents by time and stores each field column-wise, compressed. The 550,001 events are 108 MB as separate documents (`$bsonSize`) but take **23.7 MB on disk** in 168,295 buckets (`collStats`), about 4.6× smaller.
- **What goes in `meta`.** `user_id`, `type`, and `device` are what queries filter on and they repeat for a user. `session_id` is a regular field: in `meta` it would open a new bucket for every visit.
- **Flexible fields.** Each type has its own fields, with no migration to add a type. Time-series collections allow no schema validator, so our data checks verify event shapes and that every `user_id`, `product_id`, `cart_id`, and `variant_id` exists in MySQL.
- **Indexes.** MongoDB creates `{meta: 1, ts: 1}`. We added one, `{meta.user_id: 1, meta.type: 1, ts: 1}`, for per-user questions such as Task 6 (Sarah's searches by time of day: 50,226 buckets examined → 6, 11.4 ms → 0.6 ms on the server). Time-series indexes point at buckets, not events, so most inserts land in an open bucket without a new index entry (REVISIONS 22, 25). Index size: 7.5 MB and 6.9 MB.
- **Writes.** Events are inserted, never updated. The app can send them as an unordered batch with write concern `w: 1`, off the request path, because a lost event only changes a count.

## How it is used

| Use | Read | Result |
|---|---|---|
| Task 5: views per product | `$match {meta.type: "view"}`, `$group` by product | 193 ms over all 314k views. A background report, not a page |
| Task 6: Sarah's searches by time of day | Index on `(meta.user_id, meta.type, ts)` | 1.3 ms |
| Task 2: last 5 products viewed | Redis `recent:{user_id}`, written with each `view` event and rebuildable from the events (1.8) | 1.1 ms |
| Cart abandonment, search with no results, click-through by `source` and `position` | Aggregations over `cart_*`, `search`, `click` | Not built; same pattern as Task 5 |

The events join the rest of the system only through shared IDs (1.6), so an analysis can bring in order data from MySQL by `user_id` or `product_id`.

## At production scale (not built)

Our 550,001 events are one year of a small shop. A large shop writes that many in minutes, so we would add:

```mermaid
flowchart LR
    client["Browser / app<br/>sendBeacon, batched"] --> collector["Collector API"]
    collector --> kafka[["Kafka topic<br/>events"]]
    kafka --> mongo[("MongoDB time series<br/>hot: last 90 days")]
    kafka --> lake[("Object storage<br/>Parquet by day")]
    kafka --> redis[("Redis<br/>recent:*, trending counters")]
    lake --> warehouse["Batch analytics<br/>(Spark / warehouse)"]
    warehouse -.->|"daily rollups"| mongo
```

- **Buffer writes.** The client batches events and the collector writes to Kafka, so a traffic spike or a slow database never blocks a page, and consumers can replay the topic after an outage.
- **Hot and cold storage.** MongoDB keeps recent events for queries such as Task 6, with `expireAfterSeconds` on the collection to drop old buckets. The full history goes to object storage as Parquet files, which is cheaper and fits scans like Task 5 over many months.
- **Rollups.** Daily counts per product (views, clicks, cart adds) computed in the background turn Task 5 from a scan into a read of 5,500 rows.
- **Scale out.** Shard the collection on `meta.user_id` so writes spread across shards and one user's history stays on one shard.
- **Privacy.** Events hold IDs, not names or addresses, and no payment data. Deleting a user's history is `deleteMany({"meta.user_id": …})` plus the same in the lake.
