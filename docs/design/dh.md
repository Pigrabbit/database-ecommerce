# Design draft: DH

## 1.1 Database choice per feature

| Feature | DB type | Product | Why |
|---|---|---|---|
| User accounts + shipping addresses | Relational | MySQL | Fixed schema. Orders, carts, and addresses reference users by FK, and auth needs strong consistency |
| Category browsing + product search | Document | MongoDB | Text index for full text search, indexes on category and attributes for browsing by properties of item. Production would use a search engine (Elasticsearch), but MongoDB covers tasks |
| Product master (id, name, base price) | Relational | MySQL | Source of truth. Variants and order items reference it by FK |
| Product catalog (category-specific attributes) | Document | MongoDB | Different fields needed for each category |
| Product variants + stock (source of truth) | Relational | MySQL | Transaction and lock needed for stock. Holds only SKU, price, and stock  |
| Size visualization (compare against household items) | Document | MongoDB | Product dimensions live in the product document, household reference items in a separate collection. Image files would sit in object storage (e.g. Amazon S3) with only the URL kept in the document |
| Real-time stock counter (display) | Key-value | Redis | Use it as cache to support high read operations with low latency. Relational DB is source of truth |
| Session (cross-device) | Key-value | Redis | Need to support high traffic, key: session id, val: serialized user info |
| Cart (active + history for conversion rate, Task 11) | Relational | MySQL | To be shared across devices. Active and past carts share the same table |
| Recently viewed | Key-value | Redis | Sorted set per user, score = view timestamp. Trim entries older than 6 months by score, read the latest 5 (Task 2). Derived from behavior events in MongoDB |
| Orders, payments, shipping (incl. tax and shipping fees) | Relational | MySQL | Consistency, Integrity matters. Need Transaction support |
| Payment methods (tokenized, PCI DSS) | Relational | MySQL | Store only the payment provider's token, card brand, and last 4 digits. Never the full card number |
| Returns / refunds / exchanges | Relational | MySQL | Tied to order items and payments by FK. Refund amount and restocking fee must stay consistent with the original payment, so updates need transactions |
| Notifications (send history) | Relational | MySQL | Logs every order/shipment/return notification for support, retry, and dedupe. Linked to users, orders, and returns by FK, and a unique `idempotency_key` (e.g. `ORDER_PAID:123:EMAIL`) blocks double sends |
| Behavior events (views, searches, clicks, cart actions) | Document | MongoDB | Handle heavy write operations. Fields differ per event type (search term, product, cart action), so a flexible schema fits |
| Co-purchase / recommendations | Graph | Neo4j | `(:Order)-[:CONTAINS]->(:Product)` relations answer "bought together" by traversal instead of self-joins on order items |


## 1.2 ERD (rough)

```mermaid
erDiagram
    users ||--o{ address : has
    users ||--o{ payment_method : saves
    users ||--o{ cart : owns
    users ||--o{ orders : places

    category ||--o{ category : "parent of"
    category ||--o{ product : contains
    category ||--o| return_policy : has
    product ||--|{ product_variant : has

    cart ||--o{ cart_item : contains
    product_variant ||--o{ cart_item : "added as"
    cart |o--o| orders : "converts to"

    address ||--o{ orders : "ships to"
    shipping_option ||--o{ orders : "chosen for"
    orders ||--|{ order_item : contains
    product_variant ||--o{ order_item : "ordered as"
    orders ||--o{ payment : "paid by"
    payment_method ||--o{ payment : "used in"
    orders ||--o{ shipment : "shipped by"
    orders ||--o{ order_status_history : logs
    shipment ||--o{ shipment_status_history : logs

    orders ||--o{ return_request : has
    return_request ||--|{ return_item : includes
    order_item ||--o{ return_item : "returned as"
    product_variant |o--o{ return_item : "exchanged for"
    shipping_option |o--o{ return_request : "return shipping"
    return_request ||--o| refund : "results in"
    payment ||--o{ refund : "refunded from"
    return_request |o--o| orders : "exchange order"
    return_request ||--o{ return_status_history : logs

    users ||--o{ notification : receives
    orders |o--o{ notification : about
    return_request |o--o{ notification : about

    users {
        bigint user_id PK
        varchar email UK
        varchar name
    }
    address {
        bigint address_id PK
        bigint user_id FK
    }
    payment_method {
        bigint payment_method_id PK
        bigint user_id FK
        varchar provider_token
    }
    category {
        bigint category_id PK
        bigint parent_id FK
        varchar name
    }
    return_policy {
        bigint return_policy_id PK
        bigint category_id FK
        decimal restocking_fee_rate
    }
    product {
        bigint product_id PK
        bigint category_id FK
        varchar name
        decimal base_price
    }
    product_variant {
        bigint variant_id PK
        bigint product_id FK
        varchar sku UK
        decimal price
        int stock_qty
    }
    cart {
        bigint cart_id PK
        bigint user_id FK
        varchar status
        varchar last_device
        datetime created_at
    }
    cart_item {
        bigint cart_id PK, FK
        bigint variant_id PK, FK
    }
    shipping_option {
        bigint shipping_option_id PK
    }
    tax_rate {
        char state PK
        decimal rate
    }
    orders {
        bigint order_id PK
        bigint user_id FK
        bigint cart_id FK, UK
        bigint address_id FK
        bigint shipping_option_id FK
        varchar status
        datetime ordered_at
    }
    order_item {
        bigint order_item_id PK
        bigint order_id FK
        bigint variant_id FK
        decimal unit_price
    }
    payment {
        bigint payment_id PK
        bigint order_id FK
        bigint payment_method_id FK
        varchar idempotency_key UK
    }
    shipment {
        bigint shipment_id PK
        bigint order_id FK
    }
    shipment_status_history {
        bigint id PK
        bigint shipment_id FK
    }
    order_status_history {
        bigint id PK
        bigint order_id FK
    }
    return_request {
        bigint return_id PK
        bigint order_id FK
        bigint return_shipping_option_id FK
        bigint exchange_order_id FK
        varchar type
        varchar status
        decimal restocking_fee
    }
    return_item {
        bigint return_item_id PK
        bigint return_id FK
        bigint order_item_id FK
        bigint exchange_variant_id FK
    }
    refund {
        bigint refund_id PK
        bigint return_id FK, UK
        bigint payment_id FK
        decimal amount
    }
    return_status_history {
        bigint id PK
        bigint return_id FK
    }
    notification {
        bigint notification_id PK
        bigint user_id FK
        bigint order_id FK
        bigint return_id FK
        varchar idempotency_key UK
        varchar channel
        varchar type
        varchar status
        datetime sent_at
    }
```

- One `ACTIVE` cart per user, enforced by the app. When it converts, `orders.cart_id` points to it and a new cart starts. Task 11 = carts with no matching order.
- `tax_rate` has no FK. Tax is looked up by the shipping address's state at checkout and snapshotted on the order.
- Notifications are triggered by `order_status_history` / `shipment_status_history` / `return_status_history` changes and logged in `notification`. Exactly one of `order_id` / `return_id` is set; shipment notifications use the shipment's `order_id`.
- Variant options (color, size, ...) are not columns here. They live in MongoDB (see 1.3).

## 1.3 Varying product attributes + variants

Two kinds of attributes vary by category:
- **Descriptive**: battery life, material, care instructions. Same for every variant of a product.
- **Option**: color, size. These split a product into SKUs. A dress has color × size, headphones only color, a vase none.

- Approach A: **Fixed columns in MySQL** (`product_variant.color`, `size`, ... and descriptive attributes as a JSON column on `product`). Simple, and every task stays in SQL. But each new option axis (e.g. shoe width) needs a schema change, most option columns are NULL, and JSON attributes are awkward to index.
- Approach B: **Document store (MongoDB)** for both descriptive and option attributes. One document per product holds its category-specific attributes and its variants with their options. MySQL keeps only what needs transactions: SKU, price, stock.
- Others considered: EAV tables (fully flexible, but every attribute read is a pivot join), table per category (clean types, but a new table for each category and cross-category queries need UNION).
- Pick and why: **B**. It follows the 1.1 split: varying attributes in MongoDB, stock and anything ordered in MySQL. New categories and option axes need no migration, and a product page is one document read.
- How variants and per-variant stock are stored:

```
MySQL    product(product_id, category_id, name, base_price)
         product_variant(variant_id, product_id, sku, price, stock_qty)

MongoDB  products: {
           _id: <product_id>,
           category: "fashion",
           attributes: { material: "linen", care: "hand wash" },
           variants: [
             { variant_id: 101, sku: "DRS-AQU-M", options: { color: "aqua-blue", size: "M" } },
             { variant_id: 102, sku: "DRS-AQU-L", options: { color: "aqua-blue", size: "L" } }
           ]
         }
```

  - `variant_id` is issued by MySQL and copied into the document, so the two stores join on it.
  - Stock lives only in MySQL (`product_variant.stock_qty`). Orders, carts, and returns reference `variant_id`.
  - A product with no options still gets one variant, so order and stock logic is the same for every product.
  - Trade-off: queries that mix options and stock (Task 4, if "available" means in stock) need MongoDB first for matching `variant_id`s, then MySQL for stock. Copying `options` into MySQL as a JSON column would avoid this. Candidate for 1.5.

## 1.6 Data flow

### A. How the application reads and writes

```mermaid
flowchart LR
    client["Client<br/>tablet / laptop"] -->|"HTTPS + session cookie"| app["App server"]

    app <-->|"session:{session_id}\nread every request, write at login"| redis[("Redis")]
    app <-->|"stock:{variant_id}\nread for display"| redis[("Redis")]
    app <-->|"recent:{user_id}\nZADD on view, ZREVRANGE for list"| redis[("Redis")]
    
    app <-->|"products\nread for browse, detail"| mongo[("MongoDB")]
    app <-->|"events\ninsert on view, action"| mongo[("MongoDB")]

    app <-->|"users, carts\nread / write"| mysql[("MySQL")]
    app <-->|"checkout TX\nstock, order, payment, returns, refunds"| mysql[("MySQL")]

    app -->|"co-purchase — read"| neo4j[("Neo4j")]
    app <-->|"card details → token"| pg["Payment provider"]

```

| Request | Reads | Writes |
|---|---|---|
| Login | MySQL `users` | Redis `session:{session_id}` |
| Any request | Redis `session:{session_id}` | |
| Browse / search | MongoDB `products`, Redis `stock:*` (miss → MySQL, then SET) | MongoDB event |
| Product page | MongoDB `products`, Redis `stock:*` | MongoDB view event, Redis `ZADD recent:{user_id}` |
| Add to cart | MySQL `cart` | MySQL `cart_item`, `cart.last_device`; MongoDB event |
| Checkout | MySQL `product_variant` | MySQL TX: `UPDATE stock ... WHERE stock_qty >= ?`, `orders`, `order_item`, `payment`. After commit: Redis `stock:*` |
| Return | MySQL `order_item`, `return_policy` | MySQL `return_request`, `return_item`, `refund`, status history |
| "Bought together" | Neo4j | |

### B. How data syncs from the source of truth

```mermaid
flowchart LR
    mysql[("MySQL\nSoT: users, products,\nstock, carts,\norders, returns, notifications")]
    mongo[("MongoDB\nSoT: attributes, options,\nbehavior events")]
    redis[("Redis\nSoT: sessions")]
    neo4j[("Neo4j\nderived only")]
    batch["Batch job\nnightly"]
    notifier["Notifier worker"]
    channels["Email / push"]

    mysql -->|"stock:{variant_id}\nSET after commit"| redis
    mysql -->|"product_id, variant_id, sku\nupsert doc on product create"| mongo

    mongo -.->|"recent:{user_id}\nrebuild from view events"| redis

    mysql -.->|"orders, order_items\nsince last run"| batch
    batch -.->|"Order, Product, CONTAINS\nMERGE"| neo4j

    mysql -.->|"status history rows\npoll new"| notifier
    notifier -.->|"send"| channels
    notifier -.->|"notification\nINSERT with idempotency_key"| mysql
```

Solid = in the request, dashed = background.

| Copy | Source of truth | How it syncs | Freshness |
|---|---|---|---|
| Redis `stock:{variant_id}` | MySQL `product_variant.stock_qty` | App SETs after commit. On a miss, read MySQL and SET with a short TTL | Seconds. Display only; checkout always re-checks MySQL |
| MongoDB `products.variants[]` IDs | MySQL `product_variant` | App writes MySQL first, then upserts the document | Immediate. A failed upsert is retried |
| Redis `recent:{user_id}` | MongoDB view events | App writes both on each view | Immediate. Rebuildable from MongoDB if Redis is lost |
| Neo4j `Order`, `Product` | MySQL `orders`, `order_item` | Nightly batch of new orders | Up to 1 day. "Bought together" tolerates staleness |
| `notification` rows | MySQL status history | Worker polls new history rows | Seconds to minutes |
| Redis `session:{session_id}` | Redis itself | | Sliding TTL. Losing it only means logging in again |

- Latency: request-path reads hit Redis (sub-ms) or indexed MySQL / MongoDB (tens of ms). Neo4j is read only for recommendations.
- Production would replace "app writes after commit" and polling with a transactional outbox or CDC (e.g. Debezium → Kafka), so a crash between commit and the Redis write cannot drop an update. Here the short TTL on `stock:*` bounds that staleness.

## Shared IDs

| ID | Type | Used in |
|---|---|---|
| `user_id` | bigint | MySQL (`users`), MongoDB (behavior events), Redis (inside the `session:{session_id}` value; key of the `recent:{user_id}` sorted set), Neo4j (`User` node) |
| `product_id` | bigint | MySQL (`product`), MongoDB (`products._id`-product variant documents, behavior events), Redis (members of each user's `recent:{user_id}` sorted set), Neo4j (`Product` node) |
| `variant_id` | bigint | MySQL (`product_variant`), MongoDB (`products.variants[].variant_id`), Redis (`stock:{variant_id}` key) |
| `category_id` | bigint | MySQL (`category`), MongoDB (`products.category_id`), Neo4j (`Category` node) |
| `order_id` | bigint | MySQL (`orders`), Neo4j (`Order` node) |
| `session_id` | varchar (UUID v4) | Redis (`session:{session_id}` key), MongoDB (behavior events, to group one visit) |

- Every bigint ID is issued by MySQL (AUTO_INCREMENT) and copied into the other stores. No store issues its own ID for these entities.
- MongoDB stores them as Int64, not ObjectId, so `products._id` = `product_id` as-is. Redis keeps them inside key strings, Neo4j as an integer property with a uniqueness constraint.
- `session_id` is the only ID not from MySQL. The app generates it at login and stores it in Redis.

## Open questions

1. Task 4 "available in blue or size large": does "available" mean in stock? If yes, the query needs MongoDB (options) and then MySQL (stock).
2. Product listing price: browse and search read only MongoDB, but price lives in MySQL. Copy price into the MongoDB product document? (1.5 candidate)
3. Neo4j: keep `User` and `Category` nodes, or only `Order` and `Product`? (1.10)
4. 1.3 MongoDB example has `category: "fashion"` only. Add `category_id` to match Shared IDs?
