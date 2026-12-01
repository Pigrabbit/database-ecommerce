# Redis keys

Redis holds three kinds of data from the 1.6 data flow in the [design draft](../../docs/design/dh.md): sessions, a display cache of stock, and each user's recently viewed products. Only sessions have Redis as their source of truth. Everything else is a copy that can be rebuilt from MySQL or MongoDB.

| Key | Type | Holds | TTL | Source of truth |
|---|---|---|---|---|
| `recent:{user_id}` | sorted set | Products the user viewed, newest last view first | none (entries trimmed) | MongoDB `events` (`view`) |
| `stock:{variant_id}` | string (integer) | `stock_qty` for display | 300 s | MySQL `product_variant.stock_qty` |
| `session:{session_id}` | hash | Who is logged in, on which device | 30 min idle | Redis |
| `user_sessions:{user_id}` | set | The user's open `session_id`s | 7 days | Redis |

Connect with `db.redis_client()` (`decode_responses=True`, so values come back as `str`).

## Conventions

- IDs inside keys are the shared IDs from the generator, written as decimal strings: `recent:1`, `stock:5`. `session_id` is the UUID v4 string from the events.
- Times are UTC. Scores are epoch seconds. Times stored as values are `YYYY-MM-DDTHH:MM:SSZ`, the same as the generator files.
- Values shared with MySQL keep MySQL's spelling (`device`: `DESKTOP`, `LAPTOP`, `TABLET`, `MOBILE`).
- "Past six months" means the past **180 days** (15,552,000 s) everywhere: the trim below, the loader, and Task 2.

## `recent:{user_id}`

| | |
|---|---|
| Type | Sorted set |
| Member | `product_id` |
| Score | Time of the user's last view of that product, epoch seconds |
| Size | At most 100 members, all from the past 180 days |
| Written by | App on every product view; loader (#15) from MongoDB `view` events |

Each product appears once. Viewing it again overwrites the score with the newer time, so it moves to the front. Task 2 asks for the last five *products*, so this gives distinct products without any filtering.

On every view the app runs, in one pipeline:

```
ZADD recent:{user_id} {ts} {product_id}
ZREMRANGEBYSCORE recent:{user_id} -inf ({ts - 15552000}
ZREMRANGEBYRANK recent:{user_id} 0 -101
```

The second command drops views older than 180 days, and the third keeps the 100 newest. Both bound memory per user. Nothing reads more than 5.

### Task 2: Sarah's last five viewed, past six months

Sarah is `user_id` 1 (generator contract). Take the cutoff from the Redis server clock (`TIME`), not the manifest, so the query uses the store's current time:

```
TIME                                            → 1795996800 ...   (2026-11-30T00:00:00Z)
ZRANGE recent:1 +inf (1780444800 BYSCORE REV LIMIT 0 5 WITHSCORES
```

`1780444800` is `now − 15552000`. `BYSCORE REV` walks from the newest score down, so the result is ordered most recent first. On Redis older than 6.2 the same query is `ZREVRANGEBYSCORE recent:1 +inf (1780444800 LIMIT 0 5 WITHSCORES`.

The score filter keeps the result right even if a user has not viewed anything for months and the trim has not run since. The query returns `product_id`s and view times. Names come from MongoDB `products` if the output needs them.

Cost: O(log N + 5) with N ≤ 100, so well under a millisecond.

### Rebuild

From MongoDB `events` where `meta.type = "view"` and `ts ≥ now − 180 days`: keep the latest `ts` per (`user_id`, `product_id`), `ZADD` them, then trim to 100 per user. This is what the loader does.

## `stock:{variant_id}`

| | |
|---|---|
| Type | String holding an integer |
| Value | `product_variant.stock_qty` |
| TTL | 300 s |
| Written by | App after a stock change commits in MySQL, and on a cache miss; loader (#15) from `product_variant.jsonl` |

Cache-aside, for display only (listing badges, "only 3 left"):

- **Read:** `MGET stock:{v1} stock:{v2} ...` for all variants on the page in one round trip. On a miss, read MySQL and `SET stock:{v} {qty} EX 300`.
- **Write:** after the checkout transaction commits (`UPDATE product_variant SET stock_qty = stock_qty - ? WHERE variant_id = ? AND stock_qty >= ?`), `SET stock:{v} {new_qty} EX 300`.
- Checkout never trusts this value. MySQL's conditional `UPDATE` is what prevents overselling.

A plain string per variant, instead of one hash per product, so `MGET` can fetch any set of variants and each key expires on its own.

The TTL bounds how stale a value can be if the app crashes between the MySQL commit and the `SET`. Production would use an outbox or CDC instead (design draft 1.6). Keys loaded by the loader expire 5 minutes after loading. That is expected: no task reads `stock:*`, and the loader prints its counts right after loading.

## `session:{session_id}`

| | |
|---|---|
| Type | Hash |
| Fields | `user_id`, `device`, `created_at`, `last_seen_at` |
| TTL | 30 min, reset on every request |
| Written by | App at login and on each request; loader (#15) writes a few from the events |

```
HSET session:6f1c2a9e-... user_id 1 device TABLET created_at 2026-11-26T20:42:00Z last_seen_at 2026-11-26T20:44:00Z
EXPIRE session:6f1c2a9e-... 1800
SADD user_sessions:1 6f1c2a9e-...
EXPIRE user_sessions:1 604800
```

- **Each request:** `HGETALL session:{id}`. If empty, the user is logged out. Otherwise `HSET ... last_seen_at` and `EXPIRE ... 1800` (sliding expiry). A session older than 7 days by `created_at` is ended even if active.
- **Logout:** `DEL session:{id}`, `SREM user_sessions:{user_id} {id}`.
- **Log out everywhere:** `SMEMBERS user_sessions:{user_id}`, `DEL` each session, `DEL user_sessions:{user_id}`.

A hash, not a serialized string, so a request can update `last_seen_at` without rewriting the rest.

### Across devices

Each device gets its own session, and `user_sessions:{user_id}` ties them to one user. The cart is not in the session, not even its ID. Each request that needs it reads the user's one `ACTIVE` cart from MySQL (`cart` where `user_id = ? AND status = 'ACTIVE'`), so a cart started on the laptop is the same cart on the tablet, and a checkout on one device shows on the next request from any other. A cached `cart_id` would still point at the converted cart after that checkout. The app copies `session.device` into `cart.last_device` when the cart changes (Task 7).

`user_sessions:{user_id}` can name sessions that already expired. Readers skip members whose `session:` key is gone and `SREM` them.

### Loader

The generator contract has no session table. Sessions come from the events: one session per `session_id`, with `user_id` and `device` from `meta`, `created_at` = first `ts`, `last_seen_at` = last `ts`. Real sessions from months ago would have expired, so the loader writes only a few demo sessions (Sarah's most recent ones, on more than one device), each with the normal 30 min TTL counted from the load.

## Consistency and rebuild

| Key | If it is wrong or missing | If Redis is wiped |
|---|---|---|
| `recent:*` | App writes it on the same request as the MongoDB view event | Rebuild from MongoDB view events of the past 180 days |
| `stock:*` | Expires within 300 s, then refilled from MySQL | Nothing to do: misses read MySQL |
| `session:*`, `user_sessions:*` | | Users log in again |

## Loading (#15)

1. Delete the four prefixes: `SCAN 0 MATCH recent:* COUNT 1000` (and the others), `UNLINK` in a pipeline. Never `KEYS` or `FLUSHDB`.
2. Load with `r.pipeline(transaction=False)`, executing every ~10k commands.
3. Print the key count per prefix. A rerun gives the same counts (`stock:*` only within its 5 minute TTL).
