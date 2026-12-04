# 1.8 In-memory storage

Redis earns its place where data is read on almost every request, is small per key, and can be lost or briefly stale without harm. We put three kinds of data there and kept everything else out. Only sessions have Redis as their source of truth. The other two are copies that can be rebuilt from MySQL or MongoDB at any time. Full key spec: [`schema/redis/README.md`](../../schema/redis/README.md).

## What we store in Redis

| Key | Type | Why in memory | Source of truth | Sync strategy | Max staleness |
|---|---|---|---|---|---|
| `session:{session_id}` | hash | Read on every request to identify the user | Redis | None (see 1.4) | n/a |
| `stock:{variant_id}` | integer string, TTL 300 s | Read for every product on every listing and product page ("only 3 left") | MySQL `product_variant.stock_qty` | Cache-aside, plus a write after commit | 300 s, usually under a second |
| `recent:{user_id}` | sorted set, TTL 180 days | "Recently viewed" on every page (Task 2), one range read | MongoDB `view` events | Written on the same request as the event, rebuildable | Immediate |

**Stock display.** A listing page shows stock for dozens of variants. `MGET stock:{v1} stock:{v2} …` fetches them all in one round trip, where MySQL would take a query per page. We use one string per variant instead of a hash per product, so `MGET` can fetch any mix of variants and each key expires on its own.

**Recently viewed.** One sorted set per user: the member is `product_id` and the score is the time of the last view. Viewing a product again overwrites its score, so each product appears once and Task 2's "last five products" needs no de-duplication:

```
ZRANGE recent:1 +inf ({now − 15552000} BYSCORE REV LIMIT 0 5 WITHSCORES
```

That costs O(log N + 5) with N ≤ 100. In MongoDB the same answer needs a group-by over a user's view events. On our data, 10,593 users have a list, and Redis uses about 5 MB in total.

## Keeping it consistent

**`stock:*`: MySQL is authoritative, Redis is for display only.**

1. *Read:* `MGET`. On a miss, read MySQL and `SET stock:{v} {qty} EX 300`.
2. *Write:* checkout decrements stock in MySQL inside the order transaction with a conditional update, `UPDATE product_variant SET stock_qty = stock_qty - ? WHERE variant_id = ? AND stock_qty >= ?`. **After the commit**, the app runs `SET stock:{v} {new_qty} EX 300`.
3. *Checkout never reads Redis.* The conditional `UPDATE` is what prevents overselling, so a stale cache can at worst show "3 left" when 2 are left. It can never sell an item that does not exist.

The only gap is a crash between the MySQL commit and the Redis `SET`. The 300 s TTL bounds that: the wrong value expires and the next read refills it from MySQL. In production we would close the gap with a transactional outbox or change data capture (e.g. Debezium reading the MySQL binlog), which updates Redis from the commit log rather than from the app.

**`recent:*`: MongoDB events are authoritative.** On each product view the app inserts the `view` event into MongoDB and runs this pipeline in Redis:

```
ZADD recent:{user_id} {ts} {product_id}
ZREMRANGEBYSCORE recent:{user_id} -inf ({ts − 15552000}   # drop views older than 180 days
ZREMRANGEBYRANK recent:{user_id} 0 -101                   # keep the newest 100
EXPIRE recent:{user_id} 15552000                          # remove users who stop visiting
```

The trims keep memory per user bounded. If Redis is lost, the loader ([`loaders/redis.py`](../../loaders/redis.py)) rebuilds every list from MongoDB: the latest view per (user, product) in the past 180 days, the newest 100 per user, and an `EXPIREAT` at the newest view + 180 days, so each key expires exactly when it would have under the app. A missed `ZADD` loses one entry from a convenience list and is fixed by the next view of that product.

**`session:*`: no synchronization.** Redis is the source of truth, and losing a session only means logging in again (1.4).

| If Redis… | `session:*` | `stock:*` | `recent:*` |
|---|---|---|---|
| has a wrong or missing key | User logs in again | Expires within 300 s, refilled from MySQL | Fixed on the next view of that product |
| is wiped | Everyone logs in again | Nothing to do: misses read MySQL | Rebuild from MongoDB (`python -m loaders.redis`) |

## What we kept out of Redis

- **Carts** stay in MySQL. They must survive for days, are shared across devices, and become orders in the checkout transaction (1.4).
- **Stock used by checkout** stays in MySQL, for the reason above.
- **Product documents** stay in MongoDB. They are large and already served from an indexed collection.

## Other good candidates (not built)

| Candidate | Redis structure | Sync |
|---|---|---|
| Trending products, by views today | `ZINCRBY trending:{date} 1 {product_id}`, 2-day TTL | Approximate live counter. Task 5's exact counts still come from MongoDB, and a nightly job can overwrite the set from the same aggregation |
| Rate limiting login and checkout | `INCR rl:{user_id}:{minute}` with `EXPIRE 60` | Not needed: short-lived by design |
| Rendered category page or search results | string, 60 s TTL | Cache-aside, invalidated when a product in that category changes |
