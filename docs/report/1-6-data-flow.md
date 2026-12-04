# 1.6 Data flow

Each piece of data has one source of truth (1.1). The other stores hold copies that are either written right after the source or rebuilt from it in the background. The first diagram shows what the app reads and writes during a request. The second shows how copies move between stores.

We did not build an app server. In our build the generator writes one file set with shared IDs, and the loaders fill all four stores from it (`loaders/`). The flows below are what the app would do. The keys, documents, and graph shapes they write are the ones we built.

## A. Request path

```mermaid
flowchart LR
    client["Client<br/>tablet / laptop"] -->|"HTTPS + session cookie"| app["App server"]

    app <-->|"session:{id} hash<br/>read every request, write at login"| redis[("Redis")]
    app <-->|"stock:{variant_id}<br/>MGET for display, SET on miss"| redis
    app <-->|"recent:{user_id}<br/>ZADD on view, ZRANGE for list"| redis

    app <-->|"products<br/>browse, search, product page"| mongo[("MongoDB")]
    app -->|"events<br/>insert on view, search, click, cart action"| mongo

    app <-->|"users, carts<br/>read / write"| mysql[("MySQL")]
    app <-->|"checkout transaction<br/>stock, order, payment; returns, refunds"| mysql

    app -->|"bought together<br/>read only"| neo4j[("Neo4j")]
    client -->|"card number<br/>straight to provider"| pay["Payment provider"]
    pay -->|"token"| app
```

| Request | Reads | Writes |
|---|---|---|
| Login | MySQL `users` | Redis `session:{id}` (`HSET`, `EXPIRE 1800`) |
| Any request | Redis `session:{id}` | Redis `last_seen_at`, TTL reset |
| Browse, search | MongoDB `products` (names and prices are copied in, 1.5), Redis `MGET stock:*` (miss: MySQL, then `SET … EX 300`) | MongoDB `search` / `click` event |
| Product page | MongoDB `products`, Redis `stock:*` | MongoDB `view` event, Redis `ZADD recent:{user_id}` and trims |
| Add to cart | MySQL `cart` by `user_id` | MySQL `cart_item`, `cart.last_device`; MongoDB `cart_add` event |
| Checkout | MySQL `cart`, `product_variant`, `tax_rate` | One MySQL transaction: `UPDATE product_variant SET stock_qty = stock_qty - ? WHERE variant_id = ? AND stock_qty >= ?`, `orders`, `order_item`, `payment`, `shipment`, cart `CONVERTED`. After commit: Redis `SET stock:*` |
| Return | MySQL `order_item`, `return_policy` | MySQL `return_request`, `return_item`, `refund` or exchange order, status history |
| "Bought together" | Neo4j | |

## B. Sync between stores

```mermaid
flowchart LR
    mysql[("MySQL<br/>SoT: users, products, prices,<br/>stock, carts, orders, returns")]
    mongo[("MongoDB<br/>SoT: attributes, options,<br/>behavior events")]
    redis[("Redis<br/>SoT: sessions")]
    neo4j[("Neo4j<br/>copy only")]
    batch["Nightly batch"]
    notifier["Notifier worker"]
    channels["Email / push / SMS"]

    mysql -->|"stock:{variant_id}<br/>SET after commit, TTL 300 s"| redis
    mysql -->|"IDs, SKU, name, prices<br/>upsert document after write"| mongo
    mongo -.->|"recent:{user_id}<br/>rebuild from view events"| redis
    mysql -.->|"new categories, products, users,<br/>orders, items, status changes"| batch
    batch -.->|"MERGE nodes and relationships"| neo4j
    mysql -.->|"new status history rows"| notifier
    notifier -.-> channels
    notifier -.->|"notification row<br/>unique idempotency_key"| mysql
```

Solid = in the request, after the source write. Dashed = background. Neo4j is written only by the batch.

## Freshness and latency

| Copy | Source of truth | How it syncs | Expected freshness |
|---|---|---|---|
| Redis `stock:{variant_id}` | MySQL `product_variant.stock_qty` | `SET` after the checkout commit; cache-aside on a miss | Under a second normally, at most 300 s (TTL) if the post-commit write is lost. Display only: checkout re-checks MySQL |
| MongoDB `products`: IDs, SKU, name, prices | MySQL `product`, `product_variant` | App writes MySQL, then upserts the document; retried on failure | Immediate. Prices change rarely, and the order price always comes from MySQL (1.5) |
| Redis `recent:{user_id}` | MongoDB `view` events | Written in the same request as the event; the loader rebuilds it from events | Immediate. A lost entry returns on the next view of that product |
| Neo4j `Category`, `Product`, `User`, `Order`, relationships | MySQL | Nightly batch of rows created or changed since the last run (`schema/neo4j/README.md`) | Up to one day. "Bought together" does not need today's orders |
| MySQL `notification` | MySQL status history | Worker polls new history rows | Seconds to a minute |
| Redis `session:{id}` | Redis | none | 30 min idle TTL. Losing it means logging in again |

Latency on the request path: Redis reads are under a millisecond; indexed MySQL and MongoDB reads are a few to tens of milliseconds. In `perf/results.md` every task except 5 and 12 finishes in under 40 ms. Those two (193 ms for view counts over all events, 65 ms for co-purchases) are analytics and recommendation reads, which would be computed in the background and cached rather than run per request.

The weak spot is a crash between a MySQL commit and the follow-up write to Redis or MongoDB. TTLs and retries bound it here. In production a transactional outbox or change data capture (e.g. Debezium on the MySQL binlog) would drive these copies from the commit log instead of the app (1.7).

## Shared IDs

| ID | Type | Where |
|---|---|---|
| `user_id` | bigint | MySQL `users`; MongoDB `events.meta.user_id`; Redis `recent:{user_id}` key and the `session:*` hash; Neo4j `User` |
| `product_id` | bigint | MySQL `product`; MongoDB `products._id` and events; Redis `recent:*` members; Neo4j `Product` |
| `variant_id` | bigint | MySQL `product_variant`; MongoDB `products.variants[].variant_id` and cart events; Redis `stock:{variant_id}`; Neo4j `CONTAINS.variant_id` |
| `category_id` | bigint | MySQL `category`; MongoDB `products.category_id`; Neo4j `Category` |
| `order_id` | bigint | MySQL `orders`; Neo4j `Order` |
| `cart_id` | bigint | MySQL `cart`; MongoDB cart events |
| `session_id` | UUID v4 string | Redis `session:{session_id}`; MongoDB `events.session_id` |

- Every bigint ID is assigned once, by the data generator in our build (each table from 1) and by MySQL `AUTO_INCREMENT` for rows an app would insert later. The other stores copy it; none issues its own ID for these entities (REVISIONS 11).
- MongoDB stores IDs as Int64, not ObjectId, so `products._id` equals `product_id`. Redis keeps them in key strings, and Neo4j as integer properties with uniqueness constraints.
- All stores hold UTC times, so "past 30 days" means the same thing in each one (REVISIONS 12).
