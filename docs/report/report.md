# E-Commerce Polyglot Database: Final Report

MPCS 53001 Databases, Autumn 2026

**Group 9:** Donghyuk Kang, Ryan Hsu, Sean Neiza

## Contents

- Introduction
- Part 1: Database design
  - 1.1 Choosing a database for each feature
  - 1.2 ERD: MySQL
  - 1.3 Varying product attributes
  - 1.4 Session management
  - 1.5 Denormalization
  - 1.6 Data flow
  - 1.7 Challenges and mitigations
  - 1.8 In-memory storage
  - 1.9 Behavior tracking
  - 1.10 Graph model
- Part 2: Fetching data
  - Task 1: Fashion products with attributes
  - Task 2: Sarah's last 5 viewed, past 6 months
  - Task 3: Variants with stock < 5
  - Task 4: Fashion in blue or size large
  - Task 5: View count per product
  - Task 6: Sarah's searches, past 30 days, by frequency and time of day
  - Task 7: Active carts: last device, item count, total
  - Task 8: Sarah's orders with items, payment, shipping, status
  - Task 9: Sarah's returns with refund/exchange status and fees
  - Task 10: Average days between Sarah's purchases
  - Task 11: % of carts in past 30 days never converted
  - Task 12: Top 3 co-purchased with headphones
  - Task 13: Days since last purchase and order count per user
- Part 3: Data generation and performance evaluation
  - Generated data
  - Performance evaluation
- Contributions
- Citations and use of AI

# Introduction

This report describes the database backend we designed and built for the e-commerce platform in Sarah's story. It follows the project spec: Part 1 is the design (1.1 to 1.10), Part 2 the 13 queries with their results, and Part 3 the generated data and the performance evaluation. Contributions and citations come last. The revision log is a separate document.

Repository: https://github.com/Pigrabbit/database-ecommerce. Its README shows how to start the databases, load the data, and run every query.

| Store type | Product | Version | Holds |
|---|---|---|---|
| Relational | MySQL | 8.4 | Users, catalog master and stock, carts, orders, payments, shipping, returns |
| Document | MongoDB | 8.0 | Product documents with category-specific attributes and variants; behavior events |
| Key-value | Redis | 8.8 | Sessions, recently viewed products, stock display cache |
| Graph | Neo4j | 2026.10 Community | Users, orders, products, and categories, for co-purchase questions |

All four run in Docker Compose. The data generator, loaders, queries, and performance harness are Python 3.12. Every store uses the same bigint IDs (`user_id`, `product_id`, `variant_id`, `order_id`, `category_id`), assigned once by the data generator, so a row in one store can be matched to the others without a lookup (1.6).

Links in this report point to files in the repository.

# Part 1: Database design

## 1.1 Choosing a database for each feature

We use four stores, and each feature goes to the one whose guarantees it needs:

- **MySQL** holds anything that changes money or stock, or that other rows reference by foreign key. Those writes need transactions and constraints.
- **MongoDB** holds data whose shape differs from row to row (category attributes, event types), plus the high-volume, append-only event stream.
- **Redis** holds small values that are read on almost every request and are safe to lose or serve slightly stale.
- **Neo4j** holds a read-only copy of who bought what, for questions that follow several relationships in a row.

Every entity ID is a shared bigint that exists in each store that holds the entity (1.6), so no store needs to look up another store's keys.

| Feature | DB type | Product | Reasoning | Tasks |
|---|---|---|---|---|
| User accounts, shipping addresses | Relational | MySQL 8.4 | Fixed schema. Carts, orders, and payment methods reference users and addresses by foreign key, and login needs a consistent read | 13 |
| Product master and variants (SKU, price, stock) | Relational | MySQL | Source of truth for everything an order or cart points to. Stock is decremented inside the checkout transaction with a conditional `UPDATE`, which needs row locks | 3, 7, 8, 9 |
| Category tree and return policies | Relational | MySQL | Two levels through `category.parent_id`. A return policy is a row per top-level category, read when a return is priced | |
| Category-specific attributes and variant options (color, size, …) | Document | MongoDB 8.0 | Every category has different fields (battery life for headphones, size for dresses, dimensions for vases). One document per product holds them all, checked by a `$jsonSchema` validator. See 1.3 | 1, 4 |
| Browsing and product search | Document | MongoDB | Category filters and a text index on name, description, and category names. The document also carries copies of name and prices (1.5), so a listing is one query. Production would use a search engine such as Elasticsearch (not built) | 1, 4 |
| Size visualization (compare with household items) | Document | MongoDB | Dimensions are attributes in the product document (`dimensions_cm`). Reference objects would be a small collection, and images would sit in object storage such as S3 with only the URL stored (not built) | |
| Real-time stock shown on pages | Key-value | Redis 8.8 | `stock:{variant_id}`, a cache-aside copy of MySQL with a 300 s TTL, so a listing gets dozens of stock values with one `MGET`. Checkout never reads it. See 1.8 | |
| Sessions across devices | Key-value | Redis | `session:{session_id}` hash, one per device, with a 30 min sliding TTL. Read on every request; losing one only means logging in again. See 1.4 | |
| Carts (active and past) | Relational | MySQL | One `ACTIVE` cart per user, read by `user_id`, so every device sees the same cart. It becomes an order in the checkout transaction, and past carts stay for conversion analysis | 7, 11 |
| Recently viewed products | Key-value | Redis | `recent:{user_id}` sorted set: member `product_id`, score = time of last view, trimmed to 180 days and 100 products. "Last 5 viewed" is one range read. Derived from MongoDB view events | 2 |
| Orders, payments, shipping, tax and fees | Relational | MySQL | Order, items, stock, and payment must commit together. `CHECK` constraints keep `total = subtotal + tax + shipping`. Split shipments are rows in `shipment_item` | 8, 10, 13 |
| Saved payment methods | Relational | MySQL | Only the payment provider's token, brand, last 4 digits, and expiry. Never the card number. See 1.7 | 8 |
| Returns, refunds, exchanges | Relational | MySQL | Tied to order items and payments by foreign key. The refund, restocking fee, and exchange order must stay consistent with the original order | 9 |
| Notifications (send history) | Relational | MySQL | One row per message, linked to the order or return it is about. A unique `idempotency_key` (e.g. `ORDER_PAID:123:EMAIL`) blocks double sends | |
| Behavior events (views, searches, clicks, cart actions, time on page) | Document (time series) | MongoDB | High write volume, append-only, read by time range. Each event type has different fields. A time-series collection buckets and compresses them. See 1.9 | 5, 6 |
| Co-purchase and recommendations | Graph | Neo4j 2026.10 | `(:Order)-[:CONTAINS]->(:Product)` answers "bought together" by following relationships instead of self-joining order items. A nightly copy from MySQL. See 1.10 | 12 |

### What we did not split out

- **Prices** stay in MySQL as the source of truth. MongoDB keeps a copy for display only (1.5), and checkout reads the MySQL price.
- **Stock** is never copied to MongoDB or Neo4j. It changes on every order, so the only copy is the Redis display cache, which has a short TTL.
- **The cart** is not in Redis, although sessions are. A cart must outlive sessions and devices and turns into an order in a MySQL transaction (1.4).

## 1.2 ERD: MySQL

Crow's foot ERD of the relational part of the design. It matches [`schema/mysql/schema.sql`](https://github.com/Pigrabbit/database-ecommerce/blob/main/schema/mysql/schema.sql) table by table and column by column.

There is one overview of all 23 tables and their relationships, then one detailed diagram per domain with every column. In the domain diagrams, tables from another domain appear as empty boxes, so relationships that cross domains are still visible.

How to read the columns:
- `PK`, `FK`, `UK` = primary, foreign, unique key. `cart_item` and `shipment_item` have composite PKs. `order_item` and `return_item` have composite unique keys; see Keys and constraints.
- Mermaid types cannot contain a comma, so `decimal` precision is in the comment: `"10,2"` = `DECIMAL(10,2)`.
- `enum` columns list their values in the comment.
- `NULL` in the comment = nullable. Every other column is `NOT NULL`.
- Times are `datetime` in UTC.

### Overview

```mermaid
erDiagram
    users ||--o{ address : has
    users ||--o{ payment_method : saves
    users ||--o{ cart : owns
    users ||--o{ orders : places
    users ||--o{ notification : receives

    category |o--o{ category : "parent of"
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
    shipment ||--|{ shipment_item : carries
    order_item ||--o{ shipment_item : "shipped in"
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

    orders |o--o{ notification : about
    return_request |o--o{ notification : about

    tax_rate {
        char(2) state PK "no FK, looked up by address.state"
    }
```

### 1. Users, catalog, cart

```mermaid
erDiagram
    users ||--o{ address : has
    users ||--o{ payment_method : saves
    users ||--o{ cart : owns
    category |o--o{ category : "parent of"
    category ||--o{ product : contains
    product ||--|{ product_variant : has
    cart ||--o{ cart_item : contains
    product_variant ||--o{ cart_item : "added as"

    users {
        bigint user_id PK
        varchar(255) email UK
        varchar(100) name
        varchar(255) password_hash
        datetime created_at
    }
    address {
        bigint address_id PK
        bigint user_id FK
        varchar(100) recipient_name
        varchar(255) line1
        varchar(255) line2 "NULL"
        varchar(100) city
        char(2) state "joins tax_rate.state"
        varchar(10) postal_code
        char(2) country "default US"
        boolean is_default
    }
    payment_method {
        bigint payment_method_id PK
        bigint user_id FK
        enum type "CARD, BANK_ACCOUNT"
        varchar(50) provider
        varchar(255) provider_token UK "provider token, never the card number"
        varchar(50) brand "card brand or bank name"
        char(4) last4
        tinyint exp_month "NULL, 1-12"
        smallint exp_year "NULL"
        datetime created_at
    }
    category {
        bigint category_id PK
        bigint parent_id FK "NULL for top level"
        varchar(100) name UK
    }
    product {
        bigint product_id PK
        bigint category_id FK
        varchar(255) name
        decimal base_price "10,2"
        datetime created_at
    }
    product_variant {
        bigint variant_id PK
        bigint product_id FK
        varchar(64) sku UK
        decimal price "10,2"
        int stock_qty "CHECK >= 0"
    }
    cart {
        bigint cart_id PK
        bigint user_id FK
        enum status "ACTIVE, CONVERTED, ABANDONED"
        enum last_device "DESKTOP, LAPTOP, TABLET, MOBILE"
        datetime created_at
        datetime updated_at
    }
    cart_item {
        bigint cart_id PK, FK
        bigint variant_id PK, FK
        int quantity "CHECK > 0"
        datetime added_at
    }
```

### 2. Orders, payment, shipping

```mermaid
erDiagram
    users ||--o{ orders : places
    cart |o--o| orders : "converts to"
    address ||--o{ orders : "ships to"
    shipping_option ||--o{ orders : "chosen for"
    orders ||--|{ order_item : contains
    product_variant ||--o{ order_item : "ordered as"
    orders ||--o{ payment : "paid by"
    payment_method ||--o{ payment : "used in"
    orders ||--o{ shipment : "shipped by"
    shipment ||--|{ shipment_item : carries
    order_item ||--o{ shipment_item : "shipped in"
    orders ||--o{ order_status_history : logs
    shipment ||--o{ shipment_status_history : logs


    orders {
        bigint order_id PK
        bigint user_id FK
        bigint cart_id FK, UK "NULL only for exchange orders"
        bigint address_id FK
        bigint shipping_option_id FK
        enum order_type "PURCHASE, EXCHANGE"
        enum status "PENDING, PAID, PARTIALLY_SHIPPED, SHIPPED, DELIVERED, CANCELLED"
        decimal subtotal "10,2"
        decimal tax_amount "10,2"
        decimal shipping_fee "10,2"
        decimal total "10,2; CHECK = subtotal + tax_amount + shipping_fee"
        datetime ordered_at
    }
    order_item {
        bigint order_item_id PK
        bigint order_id FK
        bigint variant_id FK
        int quantity "CHECK > 0"
        decimal unit_price "10,2; price at order time"
        decimal tax_amount "10,2; tax for this line"
    }
    payment {
        bigint payment_id PK
        bigint order_id FK
        bigint payment_method_id FK
        decimal amount "10,2"
        enum status "PENDING, APPROVED, DECLINED"
        varchar(100) provider_tx_id UK "NULL; payment provider's transaction ID"
        varchar(100) idempotency_key UK
        datetime created_at
        datetime approved_at "NULL"
    }
    shipping_option {
        bigint shipping_option_id PK
        varchar(50) name UK
        decimal fee "10,2"
        tinyint min_days
        tinyint max_days
        boolean is_active "false = hidden, kept for old orders"
    }
    tax_rate {
        char(2) state PK
        decimal rate "5,4"
    }
    shipment {
        bigint shipment_id PK
        bigint order_id FK
        varchar(50) carrier
        varchar(64) tracking_number UK "NULL"
        enum status "PENDING, LABEL_CREATED, IN_TRANSIT, DELIVERED, EXCEPTION"
        date expected_ship_date
        date expected_delivery_date
        datetime shipped_at "NULL"
        datetime delivered_at "NULL"
    }
    shipment_item {
        bigint shipment_id PK, FK
        bigint order_item_id PK, FK
        int quantity "CHECK > 0"
    }
    order_status_history {
        bigint id PK
        bigint order_id FK
        enum status "same values as orders.status"
        datetime changed_at
    }
    shipment_status_history {
        bigint id PK
        bigint shipment_id FK
        enum status "same values as shipment.status"
        datetime changed_at
    }
```

### 3. Returns, notifications

```mermaid
erDiagram
    category ||--o| return_policy : has
    users ||--o{ notification : receives
    orders ||--o{ return_request : has
    return_request ||--|{ return_item : includes
    order_item ||--o{ return_item : "returned as"
    product_variant |o--o{ return_item : "exchanged for"
    shipping_option |o--o{ return_request : "return shipping"
    return_request ||--o| refund : "results in"
    payment ||--o{ refund : "refunded from"
    return_request |o--o| orders : "exchange order"
    return_request ||--o{ return_status_history : logs
    orders |o--o{ notification : about
    return_request |o--o{ notification : about


    return_policy {
        bigint return_policy_id PK
        bigint category_id FK, UK
        smallint return_window_days
        decimal restocking_fee_rate "5,4; 0-1"
    }
    return_request {
        bigint return_id PK
        bigint order_id FK
        enum type "REFUND, EXCHANGE"
        enum status "REQUESTED, APPROVED, IN_TRANSIT, RECEIVED, COMPLETED, REJECTED"
        varchar(255) reason
        bigint return_shipping_option_id FK "NULL"
        varchar(64) return_tracking_number "NULL"
        decimal restocking_fee "10,2"
        bigint exchange_order_id FK, UK "NULL; set only when type = EXCHANGE"
        datetime requested_at
        datetime completed_at "NULL"
    }
    return_item {
        bigint return_item_id PK
        bigint return_id FK
        bigint order_item_id FK
        int quantity "CHECK > 0"
        bigint exchange_variant_id FK "NULL"
    }
    refund {
        bigint refund_id PK
        bigint return_id FK, UK
        bigint payment_id FK
        decimal amount "10,2"
        enum status "PENDING, COMPLETED, FAILED"
        varchar(100) provider_refund_id UK "NULL; payment provider's refund ID"
        datetime created_at
        datetime completed_at "NULL"
    }
    return_status_history {
        bigint id PK
        bigint return_id FK
        enum status "same values as return_request.status"
        datetime changed_at
    }
    notification {
        bigint notification_id PK
        bigint user_id FK
        bigint order_id FK "NULL; exactly one of order_id, return_id"
        bigint return_id FK "NULL"
        varchar(100) idempotency_key UK "e.g. ORDER_PAID:123:EMAIL"
        enum channel "EMAIL, PUSH, SMS"
        enum type "ORDER_STATUS, SHIPMENT_STATUS, RETURN_STATUS"
        enum status "PENDING, SENT, FAILED"
        datetime created_at
        datetime sent_at "NULL"
    }
```

### Cardinality notes

| Relationship | Reads as |
|---|---|
| `category \|o--o{ category` | A category has zero or more children. Top-level categories have no parent |
| `category \|\|--o\| return_policy` | A category has at most one return policy (`return_policy.category_id` is unique) |
| `product \|\|--\|{ product_variant` | Every product has at least one variant. A product with no options still gets one, so stock and order logic is the same for every product |
| `cart \|o--o\| orders` | A cart converts to at most one order (`orders.cart_id` is unique). A `PURCHASE` order always has a cart and an `EXCHANGE` order never does. A cart with no order never converted (Task 11) |
| `orders \|\|--\|{ order_item` | An order has at least one item |
| `shipment \|\|--\|{ shipment_item`, `order_item \|\|--o{ shipment_item` | An order can ship in several shipments (split shipment). `shipment_item.quantity` lets one order item be split across shipments, e.g. 2 today and 1 tomorrow. The order is `PARTIALLY_SHIPPED` until every shipment has shipped |
| `return_request \|\|--o\| refund` | A refund-type return has one refund (`refund.return_id` is unique). Exchange-type returns have none |
| `return_request \|o--o\| orders` | An exchange-type return creates at most one new order (`exchange_order_id` is unique), with `order_type = EXCHANGE`. Purchase counts and intervals (Tasks 10, 13) filter on `order_type = PURCHASE` |
| `orders \|o--o{ notification`, `return_request \|o--o{ notification` | Each notification is about exactly one order or one return. Shipment notifications use the shipment's order |

### Value lists

Fixed in the DDL as `ENUM`. The generator contract (#10) uses these exact values.

| Column | Values |
|---|---|
| `cart.status` | `ACTIVE`, `CONVERTED`, `ABANDONED` |
| `cart.last_device` | `DESKTOP`, `LAPTOP`, `TABLET`, `MOBILE` |
| `orders.order_type` | `PURCHASE`, `EXCHANGE` |
| `orders.status`, `order_status_history.status` | `PENDING`, `PAID`, `PARTIALLY_SHIPPED`, `SHIPPED`, `DELIVERED`, `CANCELLED` |
| `payment.status` | `PENDING`, `APPROVED`, `DECLINED` |
| `payment_method.type` | `CARD`, `BANK_ACCOUNT` |
| `shipment.status`, `shipment_status_history.status` | `PENDING`, `LABEL_CREATED`, `IN_TRANSIT`, `DELIVERED`, `EXCEPTION` |
| `return_request.type` | `REFUND`, `EXCHANGE` |
| `return_request.status`, `return_status_history.status` | `REQUESTED`, `APPROVED`, `IN_TRANSIT`, `RECEIVED`, `COMPLETED`, `REJECTED` |
| `refund.status` | `PENDING`, `COMPLETED`, `FAILED` |
| `notification.channel` | `EMAIL`, `PUSH`, `SMS` |
| `notification.type` | `ORDER_STATUS`, `SHIPMENT_STATUS`, `RETURN_STATUS` |
| `notification.status` | `PENDING`, `SENT`, `FAILED` |

### Keys and constraints

- Composite keys: `cart_item` PK `(cart_id, variant_id)`, `shipment_item` PK `(shipment_id, order_item_id)`. Unique `order_item (order_id, variant_id)` and `return_item (return_id, order_item_id)`.
- CHECK constraints: quantities `> 0`; `stock_qty`, prices, fees, and amounts `>= 0`; rates between 0 and 1; `orders.total = subtotal + tax_amount + shipping_fee`; `cart_id` is set exactly when `order_type = PURCHASE`; `shipment.expected_ship_date <= expected_delivery_date`; `shipping_option.min_days <= max_days`; `exchange_order_id` only on `EXCHANGE` returns; a notification has exactly one of `order_id` / `return_id`.
- Foreign keys use the default `RESTRICT`. Nothing cascades, so orders, payments, and their history cannot be deleted by accident.
- Indexes in `schema.sql`: only the PK, the unique keys, and the index InnoDB creates on its own for each foreign key column. Three query indexes from the performance evaluation live in [`schema/mysql/perf-indexes.sql`](https://github.com/Pigrabbit/database-ecommerce/blob/main/schema/mysql/perf-indexes.sql), so the baseline can be measured again: `cart (status)` for Task 7, `cart (created_at, status)` for Task 11, and `orders (user_id, order_type, status, ordered_at)` for Tasks 10 and 13 (REVISIONS 21, 24).
- Enforced by the app, not the DDL (rules across rows, which `CHECK` cannot express): one `ACTIVE` cart per user; `orders.tax_amount` = sum of `order_item.tax_amount`; per order item, the sum of `shipment_item.quantity` ≤ `order_item.quantity`.

## 1.3 Varying product attributes

Products vary in two different ways, and the design treats them differently:

- **Descriptive attributes** are the same for every variant of a product: battery life and connectivity for headphones, material and care for a dress, dimensions for a vase.
- **Option attributes** split a product into SKUs: a dress comes in color × size, headphones only in color, a skillet in diameter, a vase in nothing.

Stock and price belong to a SKU, so options decide the rows that orders, carts, and returns point to.

### Approaches compared

| | JSON column in MySQL | Entity-attribute-value tables | Table per category | Document store (MongoDB) |
|---|---|---|---|---|
| Shape | `product.attributes JSON`, option columns or JSON on `product_variant` | `attribute(id, name, type)`, `product_attribute(product_id, attribute_id, value)` | `headphones(product_id, battery_life_h, …)`, `dresses(…)`, … | One document per product with `attributes` and `variants[].options` |
| New attribute or category | No migration for JSON. A new option column needs `ALTER TABLE` | New rows only | New table, new code paths | No migration. Validator checks shared fields only |
| Filtering and indexes | Needs generated columns or multi-valued indexes per path | Every filter is a self-join, values stored as text | Plain typed columns, easy to index | Indexes on any path, multikey on `variants[]` |
| Read a product page | One row plus variants | A pivot over many rows | Join to the right table, chosen at runtime | One document |
| Cross-category queries | Easy | Easy but slow | `UNION` over every category table | Easy |
| Types | Checked only by `JSON_SCHEMA_VALID` constraints | Lost unless one value column per type | Strong | `$jsonSchema` on shared fields, free-form inside `attributes` |

**Choice: MongoDB documents for attributes and options, MySQL for SKU, price, and stock.** EAV turns every read into a pivot, and a table per category means a schema change for each new department. A JSON column would work for descriptive attributes, but the catalog would still be split across columns and JSON, and searching it would still need a separate engine. A document keeps everything a product page shows in one read and lets each category have its own fields, while the data that needs transactions stays in MySQL. This follows the split in 1.1.

### How it is stored

One MongoDB document per MySQL `product` row, `_id` = `product_id`. Each element of `variants[]` corresponds to one MySQL `product_variant` row through `variant_id`. Example from [`schema/mongo/examples/products.json`](https://github.com/Pigrabbit/database-ecommerce/blob/main/schema/mongo/examples/products.json):

```js
{
  _id: 1001, category_id: 6, category: "fashion", subcategory: "dresses",
  name: "Linen Summer Dress", base_price: 59.90,           // copies from MySQL (1.5)
  attributes: { material: "linen", care: "hand wash cold", fit: "regular", season: "summer" },
  variants: [
    { variant_id: 5001, sku: "DRS-1001-AQU-M", price: 59.90, color_family: "blue", options: { color: "aqua-blue", size: "M" } },
    { variant_id: 5002, sku: "DRS-1001-AQU-L", price: 59.90, color_family: "blue", options: { color: "aqua-blue", size: "L" } },
    { variant_id: 5003, sku: "DRS-1001-CRL-M", price: 64.90, color_family: "red",  options: { color: "coral",     size: "M" } }
  ]
}
```

```
-- matching MySQL rows (stock values are illustrative)
MySQL  product          (product_id 1001, category_id 6, name, base_price)
       product_variant  (variant_id 5001, product_id 1001, sku 'DRS-1001-AQU-M', price 59.90, stock_qty 12)
                        (variant_id 5002, product_id 1001, sku 'DRS-1001-AQU-L', price 59.90, stock_qty  0)
                        (variant_id 5003, product_id 1001, sku 'DRS-1001-CRL-M', price 64.90, stock_qty  4)
```

- **Per-variant stock** is `product_variant.stock_qty` in MySQL, and only there. Carts, order items, and exchanges reference `variant_id`, and checkout decrements stock in the same transaction that creates the order.
- A product with no options still has one variant (`options: {}`), so stock and order logic is the same for every product.
- Option values that tasks filter on are fixed: `size` is one of `XS`–`XL`, and each colored variant has a `color_family` (`aqua-blue` → `blue`). Task 4's "blue or size large" is then an indexable equality match, not a regex on color names.
- The validator requires IDs as Int64, prices as Decimal128, and at least one variant. It does not look inside `attributes` or `options`, which differ by category.

Attributes and options per top-level category (full field list in [`schema/mongo/README.md`](https://github.com/Pigrabbit/database-ecommerce/blob/main/schema/mongo/README.md)):

| Category | `attributes` | `options` |
|---|---|---|
| fashion | `material`, `care`, `fit`, `season` | `color`, `size` |
| electronics | `battery_life_h`, `connectivity`, `bluetooth_version`, `weight_g`, `noise_cancelling` (headphones only) | `color` |
| home décor | `dimensions_cm {h, w, d}`, `material`, `ceramic_type` (vases only), `weight_g`, `care` | none |
| kitchen | `material`, `capacity_l` (cookware only), `dishwasher_safe`, `weight_g` | `diameter_cm` (cookware only) |
| books | `author`, `isbn`, `pages`, `language` | `format` |

On the generated data this is 5,500 product documents with 13,467 variants. Tasks 1 and 4 read only MongoDB (7.9 ms and 12.2 ms, `perf/results.md`), for example Task 4 in [`queries/task04.py`](https://github.com/Pigrabbit/database-ecommerce/blob/main/queries/task04.py):

```js
db.products.find(
  { category: "fashion", $or: [ { "variants.color_family": "blue" }, { "variants.options.size": "L" } ] },
  { name: 1, subcategory: 1, base_price: 1, "variants.sku": 1, "variants.color_family": 1, "variants.options": 1 }
).sort({ _id: 1 })
```

### Trade-offs we accepted

- A query that combines options with stock needs both stores: options from MongoDB, then `stock_qty` from MySQL by `variant_id`. Task 3 does this the other way round (low stock in MySQL, then options from MongoDB). We read "available in blue or size large" in Task 4 as "offered in", which needs no stock (REVISIONS 16).
- The database cannot check that every `variant_id` in a document exists in MySQL, or the other way round. The app writes MySQL first and then upserts the document (1.6), and the data checks compare both stores row by row.

## 1.4 Session management

A shopper like Sarah browses on her tablet in the evening and checks out on her laptop the next day. The design separates two things that are often stored together:

- **The session** answers "who is making this request, and from which device". It is short-lived, per device, read on every request, and cheap to lose. It lives in **Redis**.
- **The cart** answers "what does this user intend to buy". It must survive logouts, device changes, and days of inactivity, and checkout turns it into an order in one transaction. It lives in **MySQL**.

Nothing about the cart is stored in the session, not even its ID. The only link between them is `user_id`.

### Sessions in Redis

One hash per session, keyed by a random UUID v4 that the app issues at login and sends to the client as a cookie. Full spec: [`schema/redis/README.md`](https://github.com/Pigrabbit/database-ecommerce/blob/main/schema/redis/README.md).

| Key | Fields | Expiry |
|---|---|---|
| `session:{session_id}` | `user_id`, `device` (`DESKTOP`, `LAPTOP`, `TABLET`, `MOBILE`), `created_at`, `last_seen_at` | 30 min idle (sliding), 7 days at most |

| Event | Redis commands |
|---|---|
| Login | `HSET session:{id} user_id … device … created_at … last_seen_at …`, `EXPIRE session:{id} 1800` |
| Each request | `HGETALL session:{id}`. Empty means logged out. Otherwise `HSET … last_seen_at`, `EXPIRE … 1800`. If `created_at` is more than 7 days ago, end the session anyway |
| Logout | `DEL session:{id}` |

Why Redis: the session is read on every request, so it needs sub-millisecond lookups by a single key, and expiry has to be automatic. Redis TTLs do both with no cleanup job. A hash, not a serialized string, lets each request update `last_seen_at` without rewriting the rest. Redis is the source of truth for sessions, and that is acceptable because losing one only means logging in again.

### Across devices

Each device logs in and gets **its own session** holding the same `user_id`. We do not keep a per-user index of sessions, because nothing in the story needs "log out everywhere". If it were needed, a set `user_sessions:{user_id}` would hold the session IDs.

On every request that needs the cart, the app reads it from MySQL by user, not by session:

```sql
SELECT cart_id FROM cart WHERE user_id = ? AND status = 'ACTIVE';
```

So a cart started on the tablet is the same cart on the laptop, with no copying or merging. Each user has at most one `ACTIVE` cart. The app enforces this, since MySQL cannot express "one `ACTIVE` row per user" as a unique key (Revision 2). When the cart changes, the app copies `session.device` into `cart.last_device`, which is what Task 7 reports.

Sarah's generated data shows the flow. Her cart 8 is `ACTIVE`: she added a vase (`VAS-3`) on her **tablet**, and a day later added cookware (`CKW-4-25`) on her **laptop**. That is one cart with `last_device = LAPTOP`, and the loader writes her latest session on each device into Redis as demo sessions.

We decided not to cache `cart_id` in the session (Revision 14). If Sarah checks out on the laptop, the cart becomes `CONVERTED` and a new `ACTIVE` cart starts with her next add-to-cart. A `cart_id` cached in the tablet's session would still point at the converted cart. Reading by `user_id` makes the next request from any device see the change.

Two devices adding the same item at the same moment cannot create two rows: `cart_item` has the primary key `(cart_id, variant_id)`, so the second add becomes a quantity update (`INSERT … ON DUPLICATE KEY UPDATE quantity = quantity + ?`).

### Across shopping sessions

| Data | Store | Keyed by | Lifetime |
|---|---|---|---|
| Session | Redis `session:*` | `session_id` | 30 min idle |
| Cart and its items | MySQL `cart`, `cart_item` | `user_id` | Until `CONVERTED` (an order references it) or `ABANDONED` |
| Recently viewed | Redis `recent:{user_id}` | `user_id` | 180 days after the last view |
| Behavior events | MongoDB `events` | `meta.user_id`, plus `session_id` per visit | Permanent |

Everything that should outlive a visit is keyed by `user_id`, so it carries over when a session expires. `session_id` is copied into each MongoDB event, so one visit's views, searches, and cart actions can be grouped later (1.9). Old carts are kept with their status rather than deleted, so Task 11 can measure how many carts never converted.

### Failure behavior

- **Redis restart or wipe:** users log in again. Carts, orders, and history are untouched. The `recent:*` lists are rebuilt from MongoDB (1.8).
- **Session hijacking risk:** the session ID is an unguessable UUID v4, and the 7-day cap bounds how long a stolen cookie works. In production the cookie would be `HttpOnly`, `Secure`, and `SameSite`, and a new ID would be issued at login.
- **Guest carts** are outside the story, and `cart.user_id` is `NOT NULL`. Supporting them would mean a session with no `user_id`, a cart keyed by `session_id` (a nullable `user_id` plus a `session_id` column), and a merge into the user's `ACTIVE` cart at login.

## 1.5 Denormalization

### What we denormalized

Product name and prices belong to MySQL: `product.name`, `product.base_price`, and `product_variant.price`. Orders, carts, and returns reference those rows, and checkout reads the price there. We **copy them into each MongoDB `products` document** (REVISIONS 8):

| MongoDB field | Copied from MySQL | Rule |
|---|---|---|
| `name` | `product.name` | Same value |
| `base_price` | `product.base_price` | Always the lowest variant price, shown as "from $X" on listings |
| `variants[].price` | `product_variant.price` | Same value, Decimal128 like MySQL `DECIMAL(10,2)` |
| `category`, `subcategory` | `category.name` of the parent and of `category_id` | Names of the two category levels (REVISIONS 7, 13) |

Without the copy, the catalog document would only hold what MySQL lacks (attributes, options), and every listing would be a cross-store join done in the app: query MongoDB for matching products, then `SELECT … FROM product JOIN product_variant WHERE product_id IN (…)` in MySQL, then merge the results.

Stock is **not** copied. It changes on every order, so a copy in the document would be wrong most of the time. The stock shown on a page comes from the Redis cache (1.8).

### Why this part

Browsing, search, and the product page are the most frequent reads in the story, and each shows name and price for every product it lists. Prices change rarely, set by a merchant. The data is read on every page view but written a few times per product, which is the case where a copy pays off.

### Trade-offs

**Reads.** A listing or product page is one MongoDB query, with no second round trip to MySQL and no merge in the app. Tasks 1 and 4 read only MongoDB (7.9 ms and 12.2 ms in `perf/results.md`). The category names let them filter on `{category: "fashion"}` without looking up category IDs in MySQL first.

**Writes.** A price or name change becomes two writes: the MySQL update (source of truth), then an update of the MongoDB document, the same path that upserts a new product's variant IDs (1.6). The app has to recompute `base_price` whenever a variant price changes, because it must stay the minimum. A change of category name touches every document in that category; that is a rare admin action, run as one `updateMany`. Order writes are not affected, because nothing on an order is copied.

**Consistency.** The two stores are not updated atomically. If the app fails after the MySQL write, the document shows the old price until the retry succeeds. We keep that safe in three ways:

- MySQL is the only source for money. Checkout reads `product_variant.price` in its transaction and stores it in `order_item.unit_price`. A stale price in MongoDB can mislead a shopper for a moment, but it is never charged, and the cart can show "price changed" at checkout.
- The copies can be rebuilt from MySQL at any time.
- Our data checks (`generator/check.py`) compare every product and variant across the two stores (name, `base_price`, each variant's SKU and price) and check that `base_price` is the lowest variant price. They pass on the loaded data.

In production, change data capture on the MySQL tables would update the documents instead of the app, so a crash between the two writes could not lose an update (1.7).

**Storage.** Measured on the loaded dataset (5,500 products, 13,467 variants), with `$bsonSize` over the copied fields: about 0.72 MB of the collection's 3.6 MB of uncompressed BSON, about 20%. `$bsonSize` counts a small wrapper for each value, so the real share is a little lower. The extra cost is mostly 16 bytes of Decimal128 per variant plus the name. The same data in MySQL (`product` and `product_variant`, with indexes) takes 3.9 MB, so the copy is small next to the data it saves a join on.

### Other denormalization in the design

| Where | What | Why it is acceptable |
|---|---|---|
| MySQL `orders` | `subtotal`, `tax_amount`, `shipping_fee`, `total` stored, not summed from items | A snapshot of what was charged. `CHECK (total = subtotal + tax_amount + shipping_fee)` keeps it internally consistent (REVISIONS 1, 2, 4) |
| MySQL `order_item` | `unit_price`, `tax_amount` | A snapshot: later price changes must not change past orders, and partial refunds need tax per line |
| Redis | `stock:*`, `recent:*` | Copies for fast reads, with a TTL or rebuild path (1.8) |
| Neo4j | The whole graph | A copy of orders and products, rebuilt nightly (1.10) |

One we chose not to add: a stored view count per product for Task 5 (193 ms, the slowest task). It would make every view event also update a counter, and the task is an analytics read that can run in the background (REVISIONS 22, 24).

## 1.6 Data flow

Each piece of data has one source of truth (1.1). The other stores hold copies that are either written right after the source or rebuilt from it in the background. The first diagram shows what the app reads and writes during a request. The second shows how copies move between stores.

We did not build an app server. In our build the generator writes one file set with shared IDs, and the loaders fill all four stores from it (`loaders/`). The flows below are what the app would do. The keys, documents, and graph shapes they write are the ones we built.

### A. Request path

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

### B. Sync between stores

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

### Freshness and latency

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

### Shared IDs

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

## 1.7 Challenges and mitigations

### Payment data security

**We never store a card number or security code.** The card form is served by the payment provider (Stripe in our data) inside our checkout page, so the card number goes from the browser straight to the provider. The provider returns a token that stands for the card, and that token is all our servers receive and store.

What MySQL `payment_method` holds for a saved card:

| Column | Example (Sarah) | Purpose |
|---|---|---|
| `provider` | `stripe` | Which provider issued the token |
| `provider_token` | `pm_1QsarahVisa4242` | Reference to the card at the provider. Unique. Used to charge the card later |
| `type` | `CARD` or `BANK_ACCOUNT` | |
| `brand`, `last4` | `VISA`, `4242` | So Sarah can tell her cards apart ("Visa ending 4242") |
| `exp_month`, `exp_year` | `8`, … | To warn before a card expires. `NULL` for bank accounts |

There is no column for the full card number (PAN), the CVV, or the PIN, and none of them appears in logs, MongoDB events, or Redis sessions.

Why this is enough under PCI DSS:

- Sensitive authentication data (the card verification code, the PIN) must not be stored after authorization, even encrypted ([PCI SSC FAQ 1533](https://www.pcisecuritystandards.org/faqs/1533)). We never receive it.
- Truncation may keep at most the first 6 and last 4 digits of a PAN ([FAQ 1091](https://www.pcisecuritystandards.org/faqs/1091)). We keep only the last 4.
- When card data goes straight to a provider and never passes through the merchant's servers, the merchant can use SAQ A, the self-assessment for merchants that outsource card handling, instead of the more than 300 controls that can apply when its own servers take card numbers ([Stripe integration security guide](https://docs.stripe.com/security/guide), [FAQ 1588](https://www.pcisecuritystandards.org/faqs/1588) on SAQ A for embedded and redirected payment pages).

The rest of the payment path:

- **No double charges.** Each `payment` row has a unique `idempotency_key`, sent to the provider with the charge. Retrying after a timeout cannot charge twice.
- **Reconciliation.** `payment.provider_tx_id` and `refund.provider_refund_id` (both unique) store the provider's IDs, so webhooks and the provider's reports map to exactly one row (REVISIONS 5).
- **Refunds** go back through the provider against the original `payment_id`. They never need the card.
- **Still needed in production:** the token is not a card number, but it can charge a card through our provider account, so it is protected like a secret: encryption at rest (InnoDB tablespace encryption), TLS between the app and the database, and read access to `payment_method` only for the payment service.

### Other challenges

| Challenge | Risk | What we did | Production mitigation |
|---|---|---|---|
| **Consistency across four stores** | No transaction spans MySQL, MongoDB, Redis, and Neo4j. A crash between the MySQL commit and the next write leaves a stale copy | One source of truth per fact (1.1). Every copy is either short-lived (`stock:*` TTL 300 s), rebuildable (`recent:*`, Neo4j, product documents), or never used for money. Data checks compare the stores (21 checks, all passing) | Transactional outbox or change data capture (Debezium on the MySQL binlog into Kafka), so copies follow the commit log and a crash cannot skip an update |
| **Overselling and hot items** | Two shoppers buy the last unit at once. A sale on one product makes every checkout wait on the same row lock | Stock lives only in MySQL. Checkout uses `UPDATE … SET stock_qty = stock_qty - ? WHERE stock_qty >= ?` in the order transaction, so the database refuses to go below zero. The Redis count is display only (1.8) | Short reservations at checkout start, released by a TTL. For flash sales, a queue in front of the hot SKU, or stock split across several counter rows |
| **Event volume** | Behavior events grow without bound and outnumber orders by orders of magnitude | Time-series collection with compressed buckets: 108 MB of events on 23.7 MB of disk (1.9). One extra index, chosen from query plans | Kafka buffer, retention with `expireAfterSeconds`, old events in object storage, daily rollups, sharding on `meta.user_id` (1.9) |
| **Rules a `CHECK` cannot express** | Rules across rows: one `ACTIVE` cart per user; `orders.tax_amount` = sum of the lines; per order item, shipped quantity ≤ ordered quantity; order status matches its shipments; an exchange variant belongs to the same product | The app enforces them. The data checks count violating rows for the cart and tax rules. Rules inside one row are `CHECK`s and `ENUM`s (REVISIONS 2) | Triggers, or a generated column for "one active cart" (`active_user_id` = `user_id` when `ACTIVE`, else `NULL`, with a unique key) |
| **Sales tax** | `tax_rate` is per state. Real US sales tax also depends on county, city, and product type (clothing is exempt in PA, NJ, and MN) | Tax is computed per line (`order_item.tax_amount`) and stored, so a partial refund returns the right tax (REVISIONS 4) | A tax engine (Avalara, Stripe Tax) with a tax code per product; or `tax_rate (jurisdiction, tax_category, effective_from)` and a tax category on `product` |
| **Stale recommendations** | Neo4j is copied nightly, so today's orders are missing from "bought together" | Accepted: co-purchase patterns change slowly. The graph can be rebuilt from MySQL at any time (1.10) | Stream new orders into Neo4j from the same CDC feed |
| **Growth of one MySQL node** | `orders`, `order_item`, and the history tables grow with every order | Indexes chosen from measured plans; every task under 2 s (Part 3) | Read replicas for order history; partition order tables by month; archive old status history |

### Known limits and how we would extend the schema

From building the MySQL schema and walking through Sarah's returns. None of these is needed by the 13 tasks.

| Limit | Today | Extension |
|---|---|---|
| Exchange for a variant with a different price | No rule for the difference | Record the original price on the exchange order, add `orders.credit_applied`, charge or refund only the difference |
| One return with a refund for one item and an exchange for another; exchange item out of stock → refund instead | The resolution is per request (`return_request.type`) | Move it to `return_item.resolution` and link refunds per item. `order_item.tax_amount` already gives the tax per line |
| Return shipping | Only `return_tracking_number`: no carrier, status history, or multiple boxes | `shipment.direction` (`OUTBOUND`, `RETURN`) plus a nullable `return_id`, reusing shipment status history and notifications |
| Advance exchange (ship the replacement before the return arrives) | Not supported | Reserved stock for the replacement, and a charge if the return never arrives |
| Shipping option per shipment | Chosen per order, though shipments can be split (`shipment_item`) | Move the option to `shipment`, like delivery groups |
| Stock per warehouse | One `stock_qty` per variant | `warehouse` and `inventory (variant_id, warehouse_id, qty)`; `stock_qty` becomes their sum |
| Shipping fees | Fixed per option | Rules by weight, destination, and order total (e.g. free over $35) |

## 1.8 In-memory storage

Redis earns its place where data is read on almost every request, is small per key, and can be lost or briefly stale without harm. We put three kinds of data there and kept everything else out. Only sessions have Redis as their source of truth. The other two are copies that can be rebuilt from MySQL or MongoDB at any time. Full key spec: [`schema/redis/README.md`](https://github.com/Pigrabbit/database-ecommerce/blob/main/schema/redis/README.md).

### What we store in Redis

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

### Keeping it consistent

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

The trims keep memory per user bounded. If Redis is lost, the loader ([`loaders/redis.py`](https://github.com/Pigrabbit/database-ecommerce/blob/main/loaders/redis.py)) rebuilds every list from MongoDB: the latest view per (user, product) in the past 180 days, the newest 100 per user, and an `EXPIREAT` at the newest view + 180 days, so each key expires exactly when it would have under the app. A missed `ZADD` loses one entry from a convenience list and is fixed by the next view of that product.

**`session:*`: no synchronization.** Redis is the source of truth, and losing a session only means logging in again (1.4).

| If Redis… | `session:*` | `stock:*` | `recent:*` |
|---|---|---|---|
| has a wrong or missing key | User logs in again | Expires within 300 s, refilled from MySQL | Fixed on the next view of that product |
| is wiped | Everyone logs in again | Nothing to do: misses read MySQL | Rebuild from MongoDB (`python -m loaders.redis`) |

### What we kept out of Redis

- **Carts** stay in MySQL. They must survive for days, are shared across devices, and become orders in the checkout transaction (1.4).
- **Stock used by checkout** stays in MySQL, for the reason above.
- **Product documents** stay in MongoDB. They are large and already served from an indexed collection.

### Other good candidates (not built)

| Candidate | Redis structure | Sync |
|---|---|---|
| Trending products, by views today | `ZINCRBY trending:{date} 1 {product_id}`, 2-day TTL | Approximate live counter. Task 5's exact counts still come from MongoDB, and a nightly job can overwrite the set from the same aggregation |
| Rate limiting login and checkout | `INCR rl:{user_id}:{minute}` with `EXPIRE 60` | Not needed: short-lived by design |
| Rendered category page or search results | string, 60 s TTL | Cache-aside, invalidated when a product in that category changes |

## 1.9 Behavior tracking

Behavior data looks nothing like order data. It is written far more often than it is read, never updated, always queried by time range, and each event type carries different fields. Losing a few events is acceptable; slowing down a page to record one is not. We keep it out of MySQL and store it in a **MongoDB time-series collection**, with a small Redis copy for the one view that pages show (recently viewed). Full spec: [`schema/mongo/README.md`](https://github.com/Pigrabbit/database-ecommerce/blob/main/schema/mongo/README.md).

### What we capture

Every event has `ts` (UTC), `meta = {user_id, type, device}`, and the `session_id` of the Redis session, which groups the events of one visit.

| `meta.type` | Extra fields | Captures | Count |
|---|---|---|---:|
| `view` | `product_id`, `duration_sec` | Product page views and **time spent on the page**, sent when the shopper leaves the page | 314,067 |
| `click` | `product_id`, `source` (`search`, `category`, `recently_viewed`, `recommendation`), `position` | Clicks on product links, and where the link was | 101,506 |
| `cart_add`, `cart_update`, `cart_remove` | `cart_id`, `product_id`, `variant_id`, `quantity` | Cart actions, including ones later undone, which MySQL `cart_item` does not keep | 71,997 / 8,425 / 2,078 |
| `search` | `term`, `results_count` | Search queries, including those with no results | 51,928 |

Counts are from the loaded dataset: 550,001 events from 11,000 users over one year.

### How it is stored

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

### How it is used

| Use | Read | Result |
|---|---|---|
| Task 5: views per product | `$match {meta.type: "view"}`, `$group` by product | 193 ms over all 314k views. A background report, not a page |
| Task 6: Sarah's searches by time of day | Index on `(meta.user_id, meta.type, ts)` | 1.3 ms |
| Task 2: last 5 products viewed | Redis `recent:{user_id}`, written with each `view` event and rebuildable from the events (1.8) | 1.1 ms |
| Cart abandonment, search with no results, click-through by `source` and `position` | Aggregations over `cart_*`, `search`, `click` | Not built; same pattern as Task 5 |

The events join the rest of the system only through shared IDs (1.6), so an analysis can bring in order data from MySQL by `user_id` or `product_id`.

### At production scale (not built)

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

## 1.10 Graph model

### Questions a graph answers better than joins

A relational database answers "what is related to X" by joining tables on keys. Each hop of the relationship is another join, often a self-join on a large table, and the optimizer has to plan it before it knows how many rows each step will touch. A graph database stores each relationship as a direct pointer between two records. A query starts from a few indexed nodes and follows pointers outward, so its cost depends on **how much of the graph it touches, not how big the tables are**.

That fits questions shaped like paths:

| Question | Pattern | In SQL |
|---|---|---|
| Products bought together with headphones (Task 12) | `Category ← Product ← Order → Product` | `order_item` self-join on `order_id`, plus variant, product, and category on both sides |
| Customers who bought X also bought Y | `Product ← Order ← User → Order → Product` | Four joins through `order_item` and `orders` |
| Users similar to Sarah by shared purchases, and what they bought that she has not | `User → Order → Product ← Order ← User → Order → Product` | Two CTEs, a `GROUP BY`, and a `NOT IN` |
| How two users or categories are connected, at any depth | `shortestPath((a)-[*..6]-(b))` | Recursive CTE that is hard to write and to bound |

The last row is the clearest difference. SQL needs to know the number of hops when the query is written, unless it uses a recursive CTE. Cypher states variable depth in the pattern (`[*1..4]`).

### Our model

Neo4j holds a read-only copy of who bought what, derived entirely from MySQL. Full spec: [`schema/neo4j/README.md`](https://github.com/Pigrabbit/database-ecommerce/blob/main/schema/neo4j/README.md). Constraints: [`schema/neo4j/constraints.cypher`](https://github.com/Pigrabbit/database-ecommerce/blob/main/schema/neo4j/constraints.cypher).

```mermaid
flowchart LR
    U(["User<br/>user_id, name"])
    O(["Order<br/>order_id, ordered_at, order_type, status"])
    P(["Product<br/>product_id, name"])
    S(["Category (sub)<br/>category_id, name"])
    T(["Category (top)<br/>category_id, name"])

    U -->|PLACED| O
    O -->|"CONTAINS<br/>order_item_id, variant_id, quantity"| P
    P -->|IN_CATEGORY| S
    S -->|SUBCATEGORY_OF| T
```

| Element | Properties | Unique | Count |
|---|---|---|---:|
| `User` | `user_id`, `name` | `user_id` | 11,000 |
| `Order` | `order_id`, `ordered_at`, `order_type`, `status` | `order_id` | 112,313 |
| `Product` | `product_id`, `name` | `product_id` | 5,500 |
| `Category` | `category_id`, `name` | `category_id`, `name` | 17 |
| `PLACED` | | | 112,313 |
| `CONTAINS` | `order_item_id`, `variant_id`, `quantity` | `order_item_id` | 247,727 |
| `IN_CATEGORY` | | | 5,500 |
| `SUBCATEGORY_OF` | | | 12 |

Counts are from our local load. `Order` and `CONTAINS` equal MySQL `orders` and `order_item`, which the loader checks.

Design decisions:

- **Products, not variants, are nodes.** "Bought together" is about products. Which variant was bought is kept as a property on `CONTAINS`, so no information is lost.
- **One `CONTAINS` per order item.** This keeps counts equal to MySQL. Co-purchase queries count `DISTINCT` orders, so two colors of the same headphones in one order count once.
- **`Order` is a node, not a `BOUGHT_WITH` edge between products.** Precomputed product-to-product edges would grow with the square of items per order and would have to be recomputed on every new order. With order nodes the graph stays append-only, and the same data answers user-level questions.
- **`User` and `Category` nodes are kept** (Open Question 3, Revision 15). `Category` makes Task 12's start point one unique-index lookup, and `SUBCATEGORY_OF` lets the same query start from `electronics` instead of `headphones`. `User` enables the customers-who-bought and similar-users questions.
- **Exchange and cancelled orders are loaded but filtered.** `order_type` and `status` stay on `Order`, so counts match MySQL. Co-purchase queries keep only `PURCHASE` orders that are not `CANCELLED`, since an exchange is a replacement and a cancelled order was never bought.
- **Prices, stock, and attributes are left out.** Each extra property is one more thing to keep in sync, and the graph answers only "who bought what together".

**Sync:** a nightly batch `MERGE`s new categories, products, and users, then orders and items created since the last run, then the `status` of orders with new status history. "Bought together" can be up to a day stale, and the graph can be rebuilt from MySQL at any time ([`loaders/neo4j.py`](https://github.com/Pigrabbit/database-ecommerce/blob/main/loaders/neo4j.py)).

### Task 12 in the graph

```cypher
MATCH (:Category {name: 'headphones'})<-[:IN_CATEGORY]-(:Product)<-[:CONTAINS]-(o:Order {order_type: 'PURCHASE'})
WHERE o.status <> 'CANCELLED'
WITH DISTINCT o
MATCH (o)-[:CONTAINS]->(p:Product)
WITH p, count(DISTINCT o) AS orders
MATCH (p)-[:IN_CATEGORY]->(c:Category)
WHERE c.name <> 'headphones'
RETURN p.product_id AS product_id, p.name AS name, c.name AS category, orders
ORDER BY orders DESC, product_id
LIMIT 3
```

The query reads like the question: start at headphones, walk to the orders that contain them, then out to the other products in those orders. It counts orders per product before it looks up any category. The planner then sorts the 5,403 counts and follows `IN_CATEGORY` from the top down, stopping once it has 3 products outside headphones: 3 lookups (12 db hits), where the original query followed it for each of 143,955 order-product rows (1.6M db hits). In total, 2.55M → 491k db hits for the same result (Revisions 23 and 26).

The SQL equivalent joins nine table references:

```sql
SELECT p2.product_id, p2.name, c2.name AS category, COUNT(DISTINCT o.order_id) AS orders
FROM category c1
JOIN product p1 ON p1.category_id = c1.category_id
JOIN product_variant v1 ON v1.product_id = p1.product_id
JOIN order_item i1 ON i1.variant_id = v1.variant_id
JOIN orders o ON o.order_id = i1.order_id
JOIN order_item i2 ON i2.order_id = o.order_id
JOIN product_variant v2 ON v2.variant_id = i2.variant_id
JOIN product p2 ON p2.product_id = v2.product_id
JOIN category c2 ON c2.category_id = p2.category_id
WHERE c1.name = 'headphones' AND c2.name <> 'headphones'
  AND o.order_type = 'PURCHASE' AND o.status <> 'CANCELLED'
GROUP BY p2.product_id, p2.name, c2.name
ORDER BY orders DESC, p2.product_id
LIMIT 3;
```

Both return the same top 3: Halo Waterproof Speaker (12,841 orders), *Designing Data Systems* (9,584), and another Halo Waterproof Speaker (5,428).

### What we measured, honestly

Measured as in Part 3 ([`perf/results.md`](https://github.com/Pigrabbit/database-ecommerce/blob/main/perf/results.md)): one warm-up run, then the median of 3, on one laptop with local Docker (seed 53001, scale 1.0). The Neo4j numbers are from `python -m perf`. The MySQL query above was timed the same way, with the Part 3 indexes applied. Its plan uses none of them: every join is a primary-key, unique-key, or foreign-key lookup.

| Query | Neo4j (Cypher) | MySQL (joins) |
|---|---:|---:|
| Task 12, original Cypher (before Revision 23) | 209.8 ms | n/a |
| Task 12, current Cypher / SQL above | 65.3 ms | about 285 ms |

At our size (112k orders), **Neo4j is about 4x faster on Task 12**, though both finish well under a second. The tables fit in memory and the `(order_id, variant_id)` index covers the self-join. Task 12 is also a broad question. Headphones are 835 of 5,500 products and appear in about a third of purchase orders (36,561 of 107,799), so both stores have to read a large part of `order_item` either way. Most of Neo4j's lead came from writing the query to aggregate before expanding (209.8 → 65.3 ms), not from the storage model alone.

The graph's advantage is in how cost grows. A traversal from one user or product touches only that node's neighborhood. A join's cost grows with the tables, and it grows multiplicatively with each added hop. The graph also wins on how easy the queries are to write: patterns of any depth read as the question, and adding a hop adds one arrow instead of two joins. So we use Neo4j for the questions that are about relationships (Task 12 and recommendations), and MySQL stays the source of truth.

# Part 2: Fetching data

Every task is one Python module, `queries/taskNN.py`. It holds the queries in the store's own language and a `run()` function that runs them, and for tasks that span several stores, combines the results. `uv run python -m queries` runs them and prints the same queries and results shown here. Results below are the first 10 rows from the dataset described in Generated data (Part 3), and runtimes are the median of 3 runs after the optimizations in Part 3.

Relative times ("past 30 days", "past six months") are computed by each store from its own clock (`NOW()`, `$$NOW`, Redis `TIME`), never hard-coded, so the queries stay correct on any day the data is regenerated.

| Store | Tasks | What it answers from |
|---|---|---|
| MySQL | 3, 7, 8, 9, 10, 11, 13 | Orders, carts, payments, returns, and stock: transactional data with foreign keys |
| MongoDB | 1, 2, 3, 4, 5, 6 | Product documents with category-specific attributes and variants; the `events` time-series collection |
| Redis | 2 | Recently viewed products per user |
| Neo4j | 12 | Co-purchase traversal |

Two tasks combine stores in application code. Task 2 reads the five most recent product IDs from Redis, then their names from MongoDB. Task 3 finds low-stock variants in MySQL, which owns stock, then adds each variant's size and color from MongoDB. Both join on the shared `product_id` and `variant_id`.



## Task 1: Fashion products with attributes

MongoDB holds the category-specific attributes and variant options (size, color) in one product document, so one find answers the task with no joins.

**MongoDB**

```javascript
db.products.find({"category": "fashion"}, {"name": 1, "subcategory": 1, "attributes": 1, "variants.variant_id": 1, "variants.sku": 1, "variants.options": 1}).sort({"_id": 1})
```

**Result**

| product_id | name | subcategory | attributes | variants |
|---|---|---|---|---|
| 1 | Linen Summer Dress | dresses | {"material": "linen", "care": "hand wash cold", "fit": "regular", "season": "summer"} | [{"variant_id": 1, "sku": "DRS-1-AQU-XS", "options": {"color": "aqua-blue", "size": "XS"}}, {"varia… |
| 7 | Ruffled Midi Dress | dresses | {"material": "viscose", "care": "machine wash warm", "fit": "regular", "season": "summer"} | [{"variant_id": 17, "sku": "DRS-7-CHR-S", "options": {"color": "charcoal", "size": "S"}}, {"variant… |
| 15 | Leather Jacket | outerwear | {"material": "cotton", "care": "hand wash cold", "fit": "slim", "season": "summer"} | [{"variant_id": 36, "sku": "OUT-15-CBT-XS", "options": {"color": "cobalt", "size": "XS"}}, {"varian… |
| 19 | Waterproof Parka | outerwear | {"material": "silk", "care": "hand wash cold", "fit": "relaxed", "season": "winter"} | [{"variant_id": 44, "sku": "OUT-19-MST-L", "options": {"color": "mustard", "size": "L"}}, {"variant… |
| 20 | Velvet Shift Dress | dresses | {"material": "linen", "care": "machine wash warm", "fit": "slim", "season": "spring"} | [{"variant_id": 46, "sku": "DRS-20-BRG-L", "options": {"color": "burgundy", "size": "L"}}, {"varian… |
| 21 | Smocked Shirt Dress | dresses | {"material": "silk", "care": "hand wash cold", "fit": "relaxed", "season": "fall"} | [{"variant_id": 48, "sku": "DRS-21-BEG-L", "options": {"color": "beige", "size": "L"}}] |
| 22 | Linen Wrap Dress | dresses | {"material": "denim", "care": "machine wash cold", "fit": "regular", "season": "winter"} | [{"variant_id": 49, "sku": "DRS-22-CML-S", "options": {"color": "camel", "size": "S"}}, {"variant_i… |
| 23 | Tiered Summer Dress | dresses | {"material": "silk", "care": "machine wash cold", "fit": "oversized", "season": "all-season"} | [{"variant_id": 51, "sku": "DRS-23-MST-S", "options": {"color": "mustard", "size": "S"}}, {"variant… |
| 24 | Wool Parka | outerwear | {"material": "polyester", "care": "dry clean only", "fit": "slim", "season": "summer"} | [{"variant_id": 53, "sku": "OUT-24-HGR-XS", "options": {"color": "heather gray", "size": "XS"}}, {"… |
| 32 | Relaxed Cardigan | tops | {"material": "wool", "care": "machine wash cold", "fit": "relaxed", "season": "summer"} | [{"variant_id": 73, "sku": "TOP-32-CBT-M", "options": {"color": "cobalt", "size": "M"}}, {"variant_… |

First 10 of 1,680 rows.

1,680 fashion products (727 dresses, 539 tops, 414 outerwear), each with its own attributes (material, care, fit, season) and its variants' options. One document holds everything the task asks for, so the find needs no join, and the projection leaves out the fields the task does not ask for.

**Runtime:** 7.9 ms (median of 3; 16.7 ms before optimization). Plans: Part 3, Task 1.

## Task 2: Sarah's last 5 viewed, past 6 months

Redis keeps each user's recently viewed products in a sorted set scored by view time, so the last five in six months is one range read. Names come from MongoDB.

**Redis**

```text
TIME
```

**Redis**

```text
ZRANGE recent:1 +inf (1780783694 BYSCORE REV LIMIT 0 5 WITHSCORES
```

**MongoDB**

```javascript
db.products.find({"_id": {"$in": [4, 3, 1069, 5, 4473]}}, {"name": 1})
```

**Application code** (`run()`)

```python
def run() -> list[dict]:
    now = int(NOW.run()[0][0])
    recent = RedisCommands([f"ZRANGE recent:1 +inf ({now - SIX_MONTHS_S} BYSCORE REV LIMIT 0 5 WITHSCORES"]).run()[0]
    viewed = [(int(member), int(score)) for member, score in recent]  # redis-py returns [member, score] pairs
    docs = MongoFind("products", {"_id": {"$in": [pid for pid, _ in viewed]}}, {"name": 1}).run()
    names = {doc["_id"]: doc["name"] for doc in docs}
    return [{"product_id": pid, "name": names.get(pid), "viewed_at": datetime.fromtimestamp(ts, UTC)} for pid, ts in viewed]
```

**Result**

| product_id | name | viewed_at |
|---|---|---|
| 4 | Cast Iron Skillet | 2026-12-03 03:11:45+00:00 |
| 3 | Glazed Ceramic Vase | 2026-12-02 02:11:03+00:00 |
| 1069 | Zen Noise Cancelling Earbuds | 2026-12-01 03:05:20+00:00 |
| 5 | Designing Data Systems | 2026-11-27 18:27:20+00:00 |
| 4473 | Fluted Floor Vase | 2026-11-26 16:20:43+00:00 |

5 rows.

Sarah's five most recent views, newest first: the skillet, the vase, the earbuds, the book, and a floor vase, all in the eight days before the data was generated. Redis keeps one member per product, so a product she viewed many times appears once, at its last view time.

**Runtime:** 1.1 ms (median of 3; 1.3 ms before optimization). Plans: Part 3, Task 2.

## Task 3: Variants with stock < 5

MySQL owns stock, so the low-stock filter runs there. Variant options (size, color) live only in MongoDB.

**MySQL**

```sql
SELECT v.variant_id, v.product_id, p.name, v.sku, v.stock_qty
FROM product_variant v
JOIN product p ON p.product_id = v.product_id
WHERE v.stock_qty < 5
ORDER BY v.stock_qty, v.variant_id
```

**MongoDB**

```javascript
db.products.find({"_id": {"$in": [1, 2, 4, 6, 9, … 1,141 more]}}, {"variants.variant_id": 1, "variants.options": 1})
```

**Application code** (`run()`)

```python
def run() -> list[dict]:
    rows = LOW_STOCK_SQL.run()
    product_ids = sorted({row["product_id"] for row in rows})
    docs = MongoFind(
        "products",
        {"_id": {"$in": product_ids}},
        {"variants.variant_id": 1, "variants.options": 1},
    ).run()
    options = {v["variant_id"]: v["options"] for doc in docs for v in doc["variants"]}
    return [{**row, "options": options.get(row["variant_id"])} for row in rows]
```

**Result**

| variant_id | product_id | name | sku | stock_qty | options |
|---|---|---|---|---|---|
| 7 | 1 | Linen Summer Dress | DRS-1-CRL-M | 0 | {"color": "coral", "size": "M"} |
| 25 | 9 | Minimalist Vase | VAS-9 | 0 | {} |
| 136 | 58 | The Silent Archive | FIC-58-PB | 0 | {"format": "paperback"} |
| 196 | 82 | Bamboo Slotted Spoon | UTN-82 | 0 | {} |
| 198 | 83 | Packable Parka | OUT-83-WHT-L | 0 | {"color": "white", "size": "L"} |
| 212 | 89 | Satin Slip Dress | DRS-89-WHT-M | 0 | {"color": "white", "size": "M"} |
| 335 | 142 | Smocked Midi Dress | DRS-142-SAG-M | 0 | {"color": "sage", "size": "M"} |
| 349 | 148 | The Glass Lighthouse | FIC-148-PB | 0 | {"format": "paperback"} |
| 353 | 150 | Pleated Shift Dress | DRS-150-NVY-XS | 0 | {"color": "navy", "size": "XS"} |
| 416 | 171 | Velvet Slip Dress | DRS-171-CBT-S | 0 | {"color": "cobalt", "size": "S"} |

First 10 of 1,337 rows.

1,337 of the 13,467 variants have fewer than five units; 251 of them are out of stock (0), and 248, 280, 298, and 260 have 1, 2, 3, and 4 units. The `options` column comes from MongoDB: a dress variant shows its color and size, a book its format, and a product without options (the vase) an empty object.

**Runtime:** 23.7 ms (median of 3; 21.9 ms before optimization). Plans: Part 3, Task 3.

## Task 4: Fashion in blue or size large

MongoDB owns variant options (color, size), so one find there answers the task. "Available in" means the product is offered in that color or size, not that it is in stock, so MySQL is not needed.

**MongoDB**

```javascript
db.products.find({"category": "fashion", "$or": [{"variants.color_family": "blue"}, {"variants.options.size": "L"}]}, {"name": 1, "subcategory": 1, "base_price": 1, "variants.sku": 1, "variants.color_family": 1, "variants.options": 1}).sort({"_id": 1})
```

**Result**

| _id | subcategory | name | base_price | variants |
|---|---|---|---|---|
| 1 | dresses | Linen Summer Dress | 59.90 | [{"sku": "DRS-1-AQU-XS", "color_family": "blue", "options": {"color": "aqua-blue", "size": "XS"}}, … |
| 7 | dresses | Ruffled Midi Dress | 155.00 | [{"sku": "DRS-7-CHR-S", "color_family": "gray", "options": {"color": "charcoal", "size": "S"}}, {"s… |
| 15 | outerwear | Leather Jacket | 96.50 | [{"sku": "OUT-15-CBT-XS", "color_family": "blue", "options": {"color": "cobalt", "size": "XS"}}, {"… |
| 19 | outerwear | Waterproof Parka | 318.00 | [{"sku": "OUT-19-MST-L", "color_family": "yellow", "options": {"color": "mustard", "size": "L"}}, {… |
| 20 | dresses | Velvet Shift Dress | 115.50 | [{"sku": "DRS-20-BRG-L", "color_family": "red", "options": {"color": "burgundy", "size": "L"}}, {"s… |
| 21 | dresses | Smocked Shirt Dress | 36.99 | [{"sku": "DRS-21-BEG-L", "color_family": "beige", "options": {"color": "beige", "size": "L"}}] |
| 24 | outerwear | Wool Parka | 218.99 | [{"sku": "OUT-24-HGR-XS", "color_family": "gray", "options": {"color": "heather gray", "size": "XS"… |
| 32 | tops | Relaxed Cardigan | 24.50 | [{"sku": "TOP-32-CBT-M", "color_family": "blue", "options": {"color": "cobalt", "size": "M"}}, {"sk… |
| 44 | tops | Ribbed T-Shirt | 67.50 | [{"sku": "TOP-44-AQU-M", "color_family": "blue", "options": {"color": "aqua-blue", "size": "M"}}, {… |
| 48 | outerwear | Lightweight Blazer | 112.99 | [{"sku": "OUT-48-MST-S", "color_family": "yellow", "options": {"color": "mustard", "size": "S"}}, {… |

First 10 of 1,306 rows.

1,306 of the 1,680 fashion products have at least one blue variant or one in size L. "Blue" is matched on `color_family`, so shades such as aqua-blue, navy, and cobalt count (revision 10), and "available" means offered in that color or size, not in stock (revision 16). The `variants` column lists every variant so the match can be checked; Ruffled Midi Dress qualifies through its size L variant.

**Runtime:** 12.2 ms (median of 3; 14.8 ms before optimization). Plans: Part 3, Task 4.

## Task 5: View count per product

View events are in MongoDB, so the count is one aggregation there. Products with no views come in through $unionWith with 0, so every product page is listed.

**MongoDB**

```javascript
db.events.aggregate([
  {
    "$match": {
      "meta.type": "view"
    }
  },
  {
    "$group": {
      "_id": "$product_id",
      "views": {
        "$sum": 1
      }
    }
  },
  {
    "$unionWith": {
      "coll": "products",
      "pipeline": [
        {
          "$project": {
            "_id": 1,
            "name": 1,
            "views": {
              "$literal": 0
            }
          }
        }
      ]
    }
  },
  {
    "$group": {
      "_id": "$_id",
      "views": {
        "$sum": "$views"
      },
      "name": {
        "$max": "$name"
      }
    }
  },
  {
    "$sort": {
      "views": -1,
      "_id": 1
    }
  },
  {
    "$project": {
      "_id": 0,
      "product_id": "$_id",
      "name": 1,
      "views": 1
    }
  }
])
```

**Result**

| views | name | product_id |
|---|---|---|
| 7183 | Zen Noise Cancelling Earbuds | 1069 |
| 6281 | Designing Data Systems | 5 |
| 4337 | Pulse ANC Wireless Headphones | 3638 |
| 4200 | Halo Waterproof Speaker | 1563 |
| 3825 | Glazed Ceramic Vase | 3 |
| 3759 | Linen Summer Dress | 1 |
| 3753 | Cast Iron Skillet | 4 |
| 3675 | Aero ANC Wireless Headphones | 2 |
| 3493 | Striped Polo | 153 |
| 2850 | Aero Noise Cancelling Earbuds | 265 |

First 10 of 5,500 rows.

All 5,500 products are listed, including 4 with no views, which come last with 0. 314,067 views in total. The top of the list is Sarah's story: the earbuds, the book, and headphones lead, because the generator gives popular products more views (Generated data, "Patterns built into the data").

**Runtime:** 193.2 ms (median of 3; 191.3 ms before optimization). Plans: Part 3, Task 5.

## Task 6: Sarah's searches, past 30 days, by frequency and time of day

Search events are in the MongoDB events time series, so one aggregation filters, buckets, and counts them there. Hours are America/Chicago local time; events are stored in UTC.

**MongoDB**

```javascript
db.events.aggregate([
  {
    "$match": {
      "meta.user_id": 1,
      "meta.type": "search",
      "$expr": {
        "$gte": [
          "$ts",
          {
            "$dateSubtract": {
              "startDate": "$$NOW",
              "unit": "day",
              "amount": 30
            }
          }
        ]
      }
    }
  },
  {
    "$set": {
      "hour": {
        "$hour": {
          "date": "$ts",
          "timezone": "America/Chicago"
        }
      }
    }
  },
  {
    "$group": {
      "_id": "$term",
      "frequency": {
        "$sum": 1
      },
      "night": {
        "$sum": {
          "$cond": [
            {
              "$and": [
                {
                  "$gte": [
                    "$hour",
                    0
                  ]
                },
                {
                  "$lt": [
                    "$hour",
                    6
                  ]
                }
              ]
            },
            1,
            0
          ]
        }
      },
      "morning": {
        "$sum": {
          "$cond": [
            {
              "$and": [
                {
                  "$gte": [
                    "$hour",
                    6
                  ]
                },
                {
                  "$lt": [
                    "$hour",
                    12
                  ]
                }
              ]
            },
            1,
            0
          ]
        }
      },
      "afternoon": {
        "$sum": {
          "$cond": [
            {
              "$and": [
                {
                  "$gte": [
                    "$hour",
                    12
                  ]
                },
                {
                  "$lt": [
                    "$hour",
                    18
                  ]
                }
              ]
            },
            1,
            0
          ]
        }
      },
      "evening": {
        "$sum": {
          "$cond": [
            {
              "$and": [
                {
                  "$gte": [
                    "$hour",
                    18
                  ]
                },
                {
                  "$lt": [
                    "$hour",
                    24
                  ]
                }
              ]
            },
            1,
            0
          ]
        }
      }
    }
  },
  {
    "$sort": {
      "frequency": -1,
      "_id": 1
    }
  },
  {
    "$replaceWith": {
      "term": "$_id",
      "frequency": "$frequency",
      "night": "$night",
      "morning": "$morning",
      "afternoon": "$afternoon",
      "evening": "$evening"
    }
  }
])
```

**Result**

| term | frequency | night | morning | afternoon | evening |
|---|---|---|---|---|---|
| wireless headphones | 3 | 1 | 0 | 0 | 2 |
| noise cancelling headphones | 2 | 1 | 1 | 0 | 0 |
| summer dress | 2 | 0 | 0 | 2 | 0 |
| cast iron skillet | 1 | 0 | 0 | 1 | 0 |
| ceramic vase | 1 | 0 | 1 | 0 | 0 |

5 rows.

Sarah searched 9 times in the past 30 days with 5 distinct terms. "wireless headphones" is the most frequent (3 times: 1 at night, 2 in the evening). Hours are converted to America/Chicago before they are put in periods, since the stores hold UTC (revision 12).

**Runtime:** 1.3 ms (median of 3; 13.5 ms before optimization). Plans: Part 3, Task 6.

## Task 7: Active carts: last device, item count, total

Carts are in MySQL so every device sees the same cart, and prices come from product_variant there, so one join gives device, item count, and total.

**MySQL**

```sql
SELECT c.cart_id,
       c.user_id,
       c.last_device,
       COUNT(ci.variant_id)                            AS line_count,
       CAST(COALESCE(SUM(ci.quantity), 0) AS UNSIGNED) AS item_count,
       COALESCE(SUM(ci.quantity * pv.price), 0.00)     AS total,
       c.updated_at
FROM cart c
LEFT JOIN cart_item ci       ON ci.cart_id = c.cart_id
LEFT JOIN product_variant pv ON pv.variant_id = ci.variant_id
WHERE c.status = 'ACTIVE'
GROUP BY c.cart_id, c.user_id, c.last_device, c.updated_at
ORDER BY c.cart_id
```

**Result**

| cart_id | user_id | last_device | line_count | item_count | total | updated_at |
|---|---|---|---|---|---|---|
| 8 | 1 | LAPTOP | 2 | 2 | 82.50 | 2026-12-03 03:15:00 |
| 135009 | 4526 | MOBILE | 5 | 6 | 1338.88 | 2026-11-30 04:06:46 |
| 135010 | 1519 | MOBILE | 2 | 4 | 125.70 | 2026-11-21 17:16:11 |
| 135011 | 9932 | LAPTOP | 2 | 4 | 769.49 | 2026-12-02 18:02:38 |
| 135012 | 8379 | LAPTOP | 2 | 4 | 1517.20 | 2026-11-21 19:45:34 |
| 135013 | 10656 | MOBILE | 1 | 1 | 26.50 | 2026-11-10 18:32:01 |
| 135014 | 9260 | DESKTOP | 2 | 4 | 1353.47 | 2026-12-03 16:05:43 |
| 135015 | 10265 | MOBILE | 1 | 1 | 481.90 | 2026-12-02 22:55:02 |
| 135016 | 785 | TABLET | 5 | 8 | 1636.67 | 2026-11-30 12:03:33 |
| 135017 | 6112 | DESKTOP | 3 | 5 | 763.37 | 2026-12-02 19:04:42 |

First 10 of 3,001 rows.

3,001 active carts. The last device is mostly mobile (1,213), then laptop (747), desktop (741), and tablet (300). Sarah's active cart (cart 8) was last used on her laptop, as in the story: she started on her tablet and came back on her laptop. `line_count` is the number of distinct variants, `item_count` the sum of quantities, and `total` is computed from current variant prices, since the cart is not an order yet.

**Runtime:** 25.7 ms (median of 3; 34.8 ms before optimization). Plans: Part 3, Task 7.

## Task 8: Sarah's orders with items, payment, shipping, status

Orders, payments, and shipping options are in MySQL, the system of record for purchases, so the joins give one row per order with its items as JSON. Exchange orders have no payment, so payment is a LEFT JOIN on the approved one.

**MySQL**

```sql
SELECT o.order_id,
       o.order_type,
       o.status,
       o.ordered_at,
       o.total,
       pm.type  AS payment_type,
       pm.brand AS payment_brand,
       pm.last4 AS payment_last4,
       so.name  AS shipping_option,
       (SELECT JSON_ARRAYAGG(JSON_OBJECT('order_item_id', oi.order_item_id,
                                         'sku',           pv.sku,
                                         'product',       p.name,
                                         'quantity',      oi.quantity,
                                         'unit_price',    oi.unit_price))
        FROM order_item oi
        JOIN product_variant pv ON pv.variant_id = oi.variant_id
        JOIN product p          ON p.product_id = pv.product_id
        WHERE oi.order_id = o.order_id) AS items
FROM orders o
JOIN shipping_option so     ON so.shipping_option_id = o.shipping_option_id
LEFT JOIN payment pay       ON pay.order_id = o.order_id AND pay.status = 'APPROVED'
LEFT JOIN payment_method pm ON pm.payment_method_id = pay.payment_method_id
WHERE o.user_id = 1
ORDER BY o.order_id
```

**Result**

| order_id | order_type | status | ordered_at | total | payment_type | payment_brand | payment_last4 | shipping_option | items |
|---|---|---|---|---|---|---|---|---|---|
| 1 | PURCHASE | DELIVERED | 2026-01-08 02:10:00 | 83.14 | CARD | VISA | 4242 | Economy | [{"sku": "TEC-5-PB", "product": "Designing Data Systems", "quantity": 1, "unit_price": "39.99", "or… |
| 2 | PURCHASE | DELIVERED | 2026-03-29 02:30:00 | 217.43 | CARD | VISA | 4242 | Standard | [{"sku": "HPH-2-BLK", "product": "Aero ANC Wireless Headphones", "quantity": 1, "unit_price": "199.… |
| 3 | PURCHASE | DELIVERED | 2026-06-16 18:15:00 | 56.99 | BANK_ACCOUNT | Chase | 6789 | Standard | [{"sku": "VAS-3", "product": "Glazed Ceramic Vase", "quantity": 1, "unit_price": "48.00", "order_it… |
| 4 | PURCHASE | DELIVERED | 2026-08-30 14:40:00 | 70.15 | CARD | VISA | 4242 | Overnight | [{"sku": "CKW-4-30", "product": "Cast Iron Skillet", "quantity": 1, "unit_price": "42.50", "order_i… |
| 5 | PURCHASE | DELIVERED | 2026-10-25 00:05:00 | 339.07 | CARD | VISA | 4242 | Expedited | [{"sku": "HPH-2-NVY", "product": "Aero ANC Wireless Headphones", "quantity": 1, "unit_price": "199.… |
| 6 | PURCHASE | SHIPPED | 2026-11-27 18:50:00 | 64.42 | BANK_ACCOUNT | Chase | 6789 | Standard | [{"sku": "TEC-5-HC", "product": "Designing Data Systems", "quantity": 1, "unit_price": "54.99", "or… |
| 7 | EXCHANGE | DELIVERED | 2026-11-08 00:05:00 | 0.00 |  |  |  | Standard | [{"sku": "DRS-1-AQU-L", "product": "Linen Summer Dress", "quantity": 1, "unit_price": "0.00", "orde… |

7 rows.

Sarah's 7 orders: 6 purchases and 1 exchange. Each row has the items as a JSON array, the method of the approved payment (only its type, brand, and last 4 digits are stored, see 1.7), the shipping option, and the status. Order 7 is the free exchange for the dress that was too small, so it has no payment (revision 19).

**Runtime:** 6.5 ms (median of 3; 6.2 ms before optimization). Plans: Part 3, Task 8.

## Task 9: Sarah's returns with refund/exchange status and fees

Returns, refunds, and restocking fees are all in MySQL, the system of record for purchases, so one SQL query joins them. The refund amount and restocking fee are stored per return, so they repeat on each item of a multi-item return.

**MySQL**

```sql
SELECT rr.return_id,
       rr.order_id,
       rr.type          AS return_type,
       rr.status        AS return_status,
       rr.reason,
       rr.requested_at,
       rr.completed_at,
       ri.return_item_id,
       p.name           AS product_name,
       pv.sku,
       ri.quantity      AS quantity_returned,
       xv.sku           AS exchange_sku,
       rr.exchange_order_id,
       xo.status        AS exchange_order_status,
       rf.status        AS refund_status,
       rf.amount        AS return_refund_amount,
       rr.restocking_fee AS return_restocking_fee
FROM return_request rr
JOIN orders o               ON o.order_id = rr.order_id
JOIN return_item ri         ON ri.return_id = rr.return_id
JOIN order_item oi          ON oi.order_item_id = ri.order_item_id
JOIN product_variant pv     ON pv.variant_id = oi.variant_id
JOIN product p              ON p.product_id = pv.product_id
LEFT JOIN product_variant xv ON xv.variant_id = ri.exchange_variant_id
LEFT JOIN refund rf         ON rf.return_id = rr.return_id
LEFT JOIN orders xo         ON xo.order_id = rr.exchange_order_id
WHERE o.user_id = 1
ORDER BY rr.requested_at DESC, rr.return_id, ri.return_item_id
```

**Result**

| return_id | order_id | return_type | return_status | reason | requested_at | completed_at | return_item_id | product_name | sku | quantity_returned | exchange_sku | exchange_order_id | exchange_order_status | refund_status | return_refund_amount | return_restocking_fee |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2 | 5 | EXCHANGE | COMPLETED | Too small | 2026-11-06 00:05:00 | 2026-11-14 00:05:00 | 2 | Linen Summer Dress | DRS-1-AQU-M | 1 | DRS-1-AQU-L | 7 | DELIVERED |  |  | 0.00 |
| 1 | 2 | REFUND | COMPLETED | Changed my mind | 2026-04-08 02:30:00 | 2026-04-16 02:30:00 | 1 | Aero ANC Wireless Headphones | HPH-2-BLK | 1 |  |  |  | COMPLETED | 181.59 | 29.85 |

2 rows.

Sarah returned 2 items. The dress (order 5) was exchanged for size L, and the replacement order 7 has been delivered. The headphones (order 2) were refunded, $181.59 after a $29.85 restocking fee. The amounts are stored per return, so a return with two items would show them on both rows; the column names say so (revision 20).

**Runtime:** 6.4 ms (median of 3; 6.1 ms before optimization). Plans: Part 3, Task 9.

## Task 10: Average days between Sarah's purchases

Orders are in MySQL, the system of record for purchases, and a window function gives the gaps between Sarah's orders in one query.

**MySQL**

```sql
WITH purchases AS (
    SELECT user_id,
           ordered_at,
           LAG(ordered_at) OVER (ORDER BY ordered_at) AS prev_at
    FROM orders
    WHERE user_id = 1
      AND order_type = 'PURCHASE'
      AND status <> 'CANCELLED'
)
SELECT user_id,
       COUNT(*)                                                         AS purchase_count,
       MIN(ordered_at)                                                  AS first_purchase_at,
       MAX(ordered_at)                                                  AS last_purchase_at,
       ROUND(AVG(TIMESTAMPDIFF(SECOND, prev_at, ordered_at)) / 86400, 2) AS avg_days_between
FROM purchases
GROUP BY user_id
```

**Result**

| user_id | purchase_count | first_purchase_at | last_purchase_at | avg_days_between |
|---|---|---|---|---|
| 1 | 6 | 2026-01-08 02:10:00 | 2026-11-27 18:50:00 | 64.74 |

1 row.

Sarah made 6 purchases between January 8 and November 27, 2026, on average 64.74 days apart. Exchange orders and cancelled orders are not purchases (revision 17).

**Runtime:** 5.8 ms (median of 3; 5.7 ms before optimization). Plans: Part 3, Task 10.

## Task 11: % of carts in past 30 days never converted

Carts are in MySQL so every device shares one cart, and cart.status already records whether a cart became an order. One scan of the carts created in the past 30 days gives the answer; still-active carts count as not converted.

**MySQL**

```sql
SELECT COUNT(*)                                                              AS carts_created,
       COUNT(CASE WHEN status = 'CONVERTED' THEN 1 END)                      AS converted,
       COUNT(CASE WHEN status = 'ABANDONED' THEN 1 END)                      AS abandoned,
       COUNT(CASE WHEN status = 'ACTIVE' THEN 1 END)                         AS active,
       COUNT(CASE WHEN status <> 'CONVERTED' THEN 1 END)                     AS never_converted,
       ROUND(100 * COUNT(CASE WHEN status <> 'CONVERTED' THEN 1 END) / NULLIF(COUNT(*), 0), 2) AS pct_never_converted
FROM cart
WHERE created_at >= NOW() - INTERVAL 30 DAY
```

**Result**

| carts_created | converted | abandoned | active | never_converted | pct_never_converted |
|---|---|---|---|---|---|
| 28319 | 20900 | 4835 | 2584 | 7419 | 26.20 |

1 row.

Of the 28,319 carts created in the past 30 days, 7,419 (26.2%) never became an order: 4,835 abandoned and 2,584 still active. Active carts count as not converted, since they have not become orders yet (revision 18).

**Runtime:** 12.2 ms (median of 3; 19.5 ms before optimization). Plans: Part 3, Task 11.

## Task 12: Top 3 co-purchased with headphones

Neo4j stores orders as nodes linked to their products, so "bought in the same order as headphones" is a two-hop traversal from the headphones category instead of a self-join on order_item.

**Neo4j**

```cypher
MATCH (:Category {name: 'headphones'})<-[:IN_CATEGORY]-(:Product)<-[:CONTAINS]-(o:Order {order_type: 'PURCHASE'})
WHERE o.status <> 'CANCELLED'
WITH DISTINCT o
MATCH (o)-[:CONTAINS]->(p:Product)
WITH p, count(DISTINCT o) AS orders
MATCH (p)-[:IN_CATEGORY]->(c:Category)
WHERE c.name <> 'headphones'
RETURN p.product_id AS product_id, p.name AS name, c.name AS category, orders
ORDER BY orders DESC, product_id
LIMIT 3
```

**Result**

| product_id | name | category | orders |
|---|---|---|---|
| 1563 | Halo Waterproof Speaker | speakers | 12841 |
| 5 | Designing Data Systems | technology | 9584 |
| 345 | Halo Waterproof Speaker | speakers | 5428 |

3 rows.

Speakers, a technology book, and another speaker are bought most often in the same order as headphones (12,841, 9,584, and 5,428 orders). Products 1563 and 345 are different products with the same generated name. Headphones themselves are left out, so the answer is about other categories. Section 1.10 explains why this traversal fits a graph.

**Runtime:** 65.3 ms (median of 3; 209.8 ms before optimization). Plans: Part 3, Task 12.

## Task 13: Days since last purchase and order count per user

Users and orders are in MySQL, and a LEFT JOIN with GROUP BY also returns users who have never bought anything. purchase_count is the "total number of orders": PURCHASE orders that are not CANCELLED.

**MySQL**

```sql
SELECT u.user_id,
       COUNT(o.order_id)                            AS purchase_count,
       MAX(o.ordered_at)                            AS last_purchase_at,
       TIMESTAMPDIFF(DAY, MAX(o.ordered_at), NOW()) AS days_since_last_purchase
FROM users u
LEFT JOIN orders o ON o.user_id = u.user_id
                  AND o.order_type = 'PURCHASE'
                  AND o.status <> 'CANCELLED'
GROUP BY u.user_id
ORDER BY u.user_id
```

**Result**

| user_id | purchase_count | last_purchase_at | days_since_last_purchase |
|---|---|---|---|
| 1 | 6 | 2026-11-27 18:50:00 | 6 |
| 2 | 8 | 2026-11-02 10:41:33 | 31 |
| 3 | 4 | 2026-10-12 11:12:00 | 52 |
| 4 | 3 | 2026-10-25 00:45:52 | 39 |
| 5 | 7 | 2026-11-24 19:22:42 | 9 |
| 6 | 1 | 2026-09-21 09:32:59 | 73 |
| 7 | 7 | 2026-11-18 01:12:57 | 15 |
| 8 | 9 | 2026-11-30 12:21:08 | 3 |
| 9 | 6 | 2026-11-26 13:07:06 | 7 |
| 10 | 0 |  |  |

First 10 of 11,000 rows.

One row per user, all 11,000, including the 812 who never purchased (count 0, no date). The most active user has 128 purchases. "Total number of orders" counts purchases only, the same rule as Task 10 (revision 17).

**Runtime:** 35.3 ms (median of 3; 81.8 ms before optimization). Plans: Part 3, Task 13.

# Part 3: Data generation and performance evaluation

## Generated data

`python -m generator` (seed `53001`, scale `1.0`) run with `NOW` = 2026-12-03T18:23:13Z (`data/manifest.json`). This is the dataset loaded for the performance evaluation (`perf/results.md`) and the report. The generator, its flags, and every file are described in [`generator/README.md`](https://github.com/Pigrabbit/database-ecommerce/blob/main/generator/README.md). The numbers below come from that run. A run on another day moves `NOW` and the dates, and changes the counts slightly (e.g. 13,370 variants and 112,279 orders on a 2026-11-28 run); the spec minimums are met either way.

### Volumes

| Entity | Rows | Spec minimum |
|---|---:|---:|
| Users | 11,000 | 10,000 |
| Products | 5,500 (13,467 variants) | 5,000 |
| Orders | 112,313 (110,006 purchases + 2,307 exchanges), 247,727 order items | 100,000 |
| Behavior events | 550,001 | 500,000 |
| Carts | 138,008 (110,006 converted, 25,001 abandoned, 3,001 active) | |
| Returns | 5,110 (2,803 refunds, 2,380 of them with a refund record; 2,307 exchanges) | |

Events by type: 314,067 `view`, 101,506 `click`, 51,928 `search`, 71,997 `cart_add`, 8,425 `cart_update`, 2,078 `cart_remove`.

Shipments, the three status-history tables, and notifications have about 1% of orders and 10% of returns (1,130 shipments, 2,773 notifications). No task reads them.

### Dates

Every timestamp falls in the 365 days before `NOW`: 2025-12-03 to 2026-12-03 UTC. Orders and events start a week into the window, after the first products exist.

### Categories

| Category | Sub category | Products |
|---|---|---:|
| fashion | dresses | 727 |
| fashion | tops | 539 |
| fashion | outerwear | 414 |
| electronics | headphones | 835 |
| electronics | speakers | 533 |
| home décor | vases | 391 |
| home décor | wall art | 332 |
| home décor | lighting | 389 |
| kitchen | cookware | 435 |
| kitchen | utensils | 358 |
| books | fiction | 326 |
| books | technology | 221 |

### Patterns built into the data

Random data alone would give flat, tie-heavy answers. A few patterns make the task results easy to read:

- Product popularity follows a Zipf-like curve, so view counts (Task 5) and purchases have a clear head and a long tail.
- Orders with headphones often include one of three fixed companion products (a bookshelf speaker, a distributed-systems book, a soundbar), so Task 12 has a clear top 3.
- About 10% of variants have fewer than 5 units in stock (Task 3: 1,337 variants).
- Fashion products get one to three colors and a range of sizes, so some products match "blue or size L" (Task 4) and some do not.
- About a quarter of the carts created in the past 30 days never converted (Task 11).
- About 7% of users have never ordered (Task 13).
- Event times peak in the evening, America/Chicago time (Task 6's buckets).

### Limitations

**Some results depend on when the queries run.** The generated timestamps end at the generator's `NOW` and the data does not grow after loading, but the queries use the store's current time. Every day, more of the data falls out of the "past 30 days" window.

- Tasks 6 and 11 are affected first, because their window is 30 days.
- Task 13's days since last purchase go up by one per day.
- Task 2's window is 6 months, so its result changes much later.

For example, Task 6 returns 9 searches right after generation. On data generated on 2026-11-29 it returned 8 on the afternoon of 2026-12-01 (Chicago time), because the `summer dress` search from 2026-11-01 13:10 was more than 30 days old. About four weeks after generation it returns nothing.

Running the generator and loaders again right before the queries resets the windows, because `NOW` defaults to the generation time. Sarah's searches are then the same 9. Results that include other users can differ from the report, because their data depends on `NOW`.

## Performance evaluation

### Method

`python -m perf` runs each task's `run()` once untimed as a warm-up, since the first call in a process opens connections and compiles plans. It then times 3 more runs with garbage collection off, as `timeit` does, and reports the median. For tasks that span several stores, the time covers every query and the application code that combines them. Every query a task runs is recorded with its plan: MySQL `EXPLAIN ANALYZE`, MongoDB `explain` with `executionStats`, Neo4j `PROFILE`, and the documented time complexity of each Redis command.

All four stores ran in Docker on one laptop (Apple silicon, 14 CPUs) with the dataset described in Generated data. "Before" is the baseline schema: primary keys, unique keys, the indexes InnoDB creates for foreign keys, and the indexes MongoDB needs for `_id` and the time-series collection. "After" adds the performance indexes, which are kept outside the init schema in [`schema/mysql/perf-indexes.sql`](https://github.com/Pigrabbit/database-ecommerce/blob/main/schema/mysql/perf-indexes.sql) and [`schema/mongo/perf-indexes.json`](https://github.com/Pigrabbit/database-ecommerce/blob/main/schema/mongo/perf-indexes.json) so the baseline can be measured again at any time.

### Summary

Every task finished well under the 2-second limit even before optimization. The slowest was Task 12 at 210 ms before and Task 5 at 193 ms after. We still looked at each plan for full scans and wasted work, and kept a change only when it removed real work at an acceptable write cost:

- **Kept, 5 indexes:** MySQL `cart (status)` for Task 7, `cart (created_at, status)` for Task 11, and `orders (user_id, order_type, status, ordered_at)` for Tasks 10 and 13; MongoDB `products {category, _id}` for Tasks 1 and 4 and `events {meta.user_id, meta.type, ts}` for Task 6 (revisions 21, 22, 25).
- **Rewritten query:** Task 12's Cypher counts orders per product before it looks up categories: 2.55M db hits down to 491k, 210 ms down to 65 ms (revisions 23, 26).
- **Tried and removed, 2 indexes:** `product_variant (stock_qty)` for Task 3 and `events {meta.type}` for Task 5. Neither saved measurable time, and the first adds a cost to every stock write (revision 24).
- **Full scans we kept:** Task 3 (a small table that sits in memory, see Task 3 below), Task 5 (an aggregation over every view event, which no index makes cheaper), and Task 13 (it returns every user, so reading every user is the job).

Full plans for every query, before and after, are in [`perf/results.md`](https://github.com/Pigrabbit/database-ecommerce/blob/main/perf/results.md). Below are the parts of each plan that the decisions rest on.

### Results

| Task | Stores | Rows | Before (ms) | After (ms) | Change |
|---|---|---:|---:|---:|---:|
| 1 | MongoDB | 1,680 | 16.7 | 7.9 | -52% |
| 2 | Redis, MongoDB | 5 | 1.3 | 1.1 | -21% |
| 3 | MySQL, MongoDB | 1,337 | 21.9 | 23.7 | +8% |
| 4 | MongoDB | 1,306 | 14.8 | 12.2 | -18% |
| 5 | MongoDB | 5,500 | 191.3 | 193.2 | +1% |
| 6 | MongoDB | 5 | 13.5 | 1.3 | -91% |
| 7 | MySQL | 3,001 | 34.8 | 25.7 | -26% |
| 8 | MySQL | 7 | 6.2 | 6.5 | +4% |
| 9 | MySQL | 2 | 6.1 | 6.4 | +4% |
| 10 | MySQL | 1 | 5.7 | 5.8 | +2% |
| 11 | MySQL | 1 | 19.5 | 12.2 | -38% |
| 12 | Neo4j | 3 | 209.8 | 65.3 | -69% |
| 13 | MySQL | 11,000 | 81.8 | 35.3 | -57% |

![Runtime before and after](../../perf/charts/runtime.png)

![Work examined before and after](../../perf/charts/examined.png)

### Workload classification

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

### Task 1: Fashion products with attributes

Before 16.7 ms, after 7.9 ms (-52%).

`products_category {category: 1, _id: 1}` lets the find read only the fashion products (1,680 index keys and documents instead of all 5,500), already in `_id` order for the sort. Before, the planner walked the whole `_id_` index for the sort and filtered every document.

Plan before: **MongoDB** · 5,500 docs examined

```text
products: PROJECTION_DEFAULT > FETCH > IXSCAN (_id_)
nReturned 1,680, totalKeysExamined 5,500, totalDocsExamined 5,500
```

Plan after: **MongoDB** · 1,680 docs examined

```text
products: PROJECTION_DEFAULT > FETCH > IXSCAN (products_category)
nReturned 1,680, totalKeysExamined 1,680, totalDocsExamined 1,680
```

### Task 2: Sarah's last 5 viewed, past 6 months

Before 1.3 ms, after 1.1 ms (-21%).

Redis: `ZRANGE recent:1 +inf (… BYSCORE REV LIMIT 0 5` is O(log N + M) with M = 5 and N at most 100 (the trim in revision 14), then a MongoDB find by `_id` for the five names. Nothing to optimize; at about 1 ms the median moves by a millisecond between runs.

Plan, same before and after: **Redis**

```text
TIME → O(1)
```

Plan, same before and after: **Redis**

```text
ZRANGE recent:1 +inf (1780783694 BYSCORE REV LIMIT 0 5 WITHSCORES → O(log(N)+M) with N being the number of elements in the sorted set and M the number of elements returned.
```

Plan, same before and after: **MongoDB** · 5 docs examined

```text
products: PROJECTION_SIMPLE > FETCH > IXSCAN (_id_)
nReturned 5, totalKeysExamined 8, totalDocsExamined 5
```

### Task 3: Variants with stock < 5

Before 21.9 ms, after 23.7 ms (+8%).

`idx_product_variant_stock (stock_qty)` was added and then removed; the plan is back to the table scan plus sort. The index turned the scan into a range scan over the 1,337 low-stock variants, but the gain was small and the cost is on a hot write: `stock_qty` changes on every order and every restock, so each of those writes would also update a secondary index, to speed up a back-office query. `product_variant` has about 13,000 short rows that sit in the buffer pool, and at about 10% selectivity the range scan pays a primary-key lookup per row, so it is not much cheaper than the scan. Measured alternately 41 times, the MySQL query took a median of 8.4 ms with the index and 11.7 ms with `IGNORE INDEX`, and `EXPLAIN ANALYZE` showed 1.2 ms against 2.5 ms on the server; the whole task took 17.5 ms with the index and 20.5 ms without it. Most of the task's time is the MongoDB `$in` over about 1,100 product IDs and the transfer of 1,337 rows. A full scan of a small table is fine for a back-office report; in production it would run on a read replica, away from checkout. The 3-run task medians also move between batches on the same machine by more than this difference, so the before/after numbers in the table do not show it.

Plan, same before and after: **MySQL** · full scan · 14,804 rows read

```text
-> Nested loop inner join  (actual time=2.64..4.07 rows=1337 loops=1)
    -> Sort: v.stock_qty, v.variant_id  (actual time=2.63..2.68 rows=1337 loops=1)
        -> Filter: (v.stock_qty < 5)  (actual time=0.0337..2.44 rows=1337 loops=1)
            -> Table scan on v  (actual time=0.0305..1.98 rows=13467 loops=1)
    -> Single-row index lookup on p using PRIMARY (product_id=v.product_id)  (actual time=828e-6..861e-6 rows=1 loops=1337)
```

Plan, same before and after: **MongoDB** · 1,146 docs examined

```text
products: PROJECTION_DEFAULT > FETCH > IXSCAN (_id_)
nReturned 1,146, totalKeysExamined 2,039, totalDocsExamined 1,146
```

### Task 4: Fashion in blue or size large

Before 14.8 ms, after 12.2 ms (-18%).

Same index as Task 1: 1,680 fashion documents examined instead of 5,500; the `$or` on `variants.color_family` and `variants.options.size` is checked on those documents only.

Plan before: **MongoDB** · 5,500 docs examined

```text
products: PROJECTION_DEFAULT > FETCH > IXSCAN (_id_)
nReturned 1,306, totalKeysExamined 5,500, totalDocsExamined 5,500
```

Plan after: **MongoDB** · 1,680 docs examined

```text
products: PROJECTION_DEFAULT > FETCH > IXSCAN (products_category)
nReturned 1,306, totalKeysExamined 1,680, totalDocsExamined 1,680
```

### Task 5: View count per product

Before 191.3 ms, after 193.2 ms (+1%).

`events_type {"meta.type": 1}` was added and then removed. It let the `$match` read only the `view` buckets (65,630 of 168,295), but the runtime stayed about 195 ms: the cost is unpacking and grouping all 314,000 view events, which the task needs, plus the `$unionWith` that reads all 5,500 products so products with no views are listed (the `COLLSCAN` on `products`). An index cannot make an aggregation over every view event cheaper. Its write cost is small, since a `meta` index on a time-series collection changes only when a new bucket opens (revision 25), but an index that saves no time is not worth keeping. This is an analytics query, and it stays under 2 s without help. Two ways to make it fast, neither implemented: (a) a counter, Redis `ZINCRBY product_views 1 <product_id>` on each view event; the sorted set gives the ordered result directly, and the counts are synced to MongoDB or MySQL periodically; (b) a rollup, a daily `product_daily_views(date, product_id, views)` table or collection, updated incrementally because past days never change, and summed at read time. Both store derived data, a denormalization the team decided against for now (rev 8 stays the 1.5 example).

Plan, same before and after: **MongoDB** · full scan · 173,795 docs examined

```text
pipeline: $cursor → $unionWith → $group → $sort → $project
system.buckets.events: GROUP > UNPACK_TS_BUCKET > COLLSCAN
products: PROJECTION_DEFAULT > COLLSCAN
nReturned 10,996, totalKeysExamined 0, totalDocsExamined 173,795
```

### Task 6: Sarah's searches, past 30 days, by frequency and time of day

Before 13.5 ms, after 1.3 ms (-91%).

`events_user_type_ts {"meta.user_id": 1, "meta.type": 1, ts: 1}` goes straight to Sarah's search buckets in the 30-day window (6 buckets instead of 50,226 checked by time only). The time-series collection's default index is on the whole `meta` object, which a filter on `meta.user_id` and `meta.type` cannot use.

Plan before: **MongoDB** · 50,226 docs examined

```text
pipeline: $cursor → $_internalUnpackBucket → $set → $group → $sort → $replaceRoot
system.buckets.events: CLUSTERED_IXSCAN
nReturned 6, totalKeysExamined 0, totalDocsExamined 50,226
```

Plan after: **MongoDB** · 6 docs examined

```text
pipeline: $cursor → $_internalUnpackBucket → $set → $group → $sort → $replaceRoot
system.buckets.events: FETCH > IXSCAN (events_user_type_ts)
nReturned 6, totalKeysExamined 7, totalDocsExamined 6
```

### Task 7: Active carts: last device, item count, total

Before 34.8 ms, after 25.7 ms (-26%).

`idx_cart_status (status)` replaces the scan of every cart with a lookup of the `ACTIVE` ones (about 3,000 of 138,000). The rest of the time is the join to `cart_item` and `product_variant` and the `GROUP BY`.

Plan before: **MySQL** · full scan · 154,881 rows read

```text
-> Sort: c.cart_id, c.user_id, c.last_device, c.updated_at  (actual time=22.5..22.6 rows=3001 loops=1)
    -> Table scan on <temporary>  (actual time=22..22.2 rows=3001 loops=1)
        -> Aggregate using temporary table  (actual time=22..22 rows=3001 loops=1)
            -> Nested loop left join  (actual time=0.197..18.5 rows=8440 loops=1)
                -> Nested loop left join  (actual time=0.196..14.6 rows=8440 loops=1)
                    -> Filter: (c.`status` = 'ACTIVE')  (actual time=0.191..12.3 rows=3001 loops=1)
                        -> Table scan on c  (actual time=0.189..9.36 rows=138008 loops=1)
                    -> Index lookup on ci using PRIMARY (cart_id=c.cart_id)  (actual time=476e-6..630e-6 rows=2.81 loops=3001)
                -> Single-row index lookup on pv using PRIMARY (variant_id=ci.variant_id)  (actual time=389e-6..400e-6 rows=1 loops=8440)
```

Plan after: **MySQL** · 19,874 rows read

```text
-> Sort: c.cart_id, c.user_id, c.last_device, c.updated_at  (actual time=11.2..11.3 rows=3001 loops=1)
    -> Table scan on <temporary>  (actual time=10.7..10.9 rows=3001 loops=1)
        -> Aggregate using temporary table  (actual time=10.7..10.7 rows=3001 loops=1)
            -> Nested loop left join  (actual time=0.133..7.14 rows=8440 loops=1)
                -> Nested loop left join  (actual time=0.129..3.27 rows=8440 loops=1)
                    -> Index lookup on c using idx_cart_status (status='ACTIVE'), with index condition: (c.`status` = 'ACTIVE')  (actual time=0.122..1.11 rows=3001 loops=1)
                    -> Index lookup on ci using PRIMARY (cart_id=c.cart_id)  (actual time=465e-6..610e-6 rows=2.81 loops=3001)
                -> Single-row index lookup on pv using PRIMARY (variant_id=ci.variant_id)  (actual time=381e-6..393e-6 rows=1 loops=8440)
```

### Task 8: Sarah's orders with items, payment, shipping, status

Before 6.2 ms, after 6.5 ms (+4%).

No new index needed: Sarah has 7 orders, and every join is a primary-key, foreign-key, or unique-key lookup. `idx_orders_user_purchase` also starts with `user_id`, so the optimizer may read `orders` through it instead of `fk_orders_user`; either way the plan stays a lookup and the runtime stays within noise.

Plan before: **MySQL** · 56 rows read

```text
-> Nested loop left join  (actual time=0.016..0.0267 rows=7 loops=1)
    -> Nested loop left join  (actual time=0.0139..0.0227 rows=7 loops=1)
        -> Nested loop inner join  (actual time=0.0108..0.0135 rows=7 loops=1)
            -> Filter: (o.shipping_option_id is not null)  (actual time=0.00817..0.00904 rows=7 loops=1)
                -> Index lookup on o using fk_orders_user (user_id=1)  (actual time=0.00775..0.00846 rows=7 loops=1)
            -> Single-row index lookup on so using PRIMARY (shipping_option_id=o.shipping_option_id)  (actual time=488e-6..518e-6 rows=1 loops=7)
        -> Filter: (pay.`status` = 'APPROVED')  (actual time=0.00108..0.00121 rows=0.857 loops=7)
            -> Index lookup on pay using fk_payment_order (order_id=o.order_id)  (actual time=941e-6..0.00103 rows=0.857 loops=7)
    -> Single-row index lookup on pm using PRIMARY (payment_method_id=pay.payment_method_id)  (actual time=494e-6..494e-6 rows=0.857 loops=7)
-> Select #2 (subquery in projection; dependent)
    -> Aggregate: json_arrayagg(json_object('order_item_id',oi.order_item_id,'sku',pv.sku,'product',p.`name`,'quantity',oi.quantity,'unit_price',oi.unit_price))  (actual time=0.00469..0.00473 rows=1 loops=7)
        -> Nested loop inner join  (actual time=0.00265..0.0033 rows=1.43 loops=7)
… 4 more lines
```

Plan after: **MySQL** · 56 rows read

```text
-> Nested loop left join  (actual time=0.0335..0.0424 rows=7 loops=1)
    -> Nested loop left join  (actual time=0.0275..0.0346 rows=7 loops=1)
        -> Nested loop inner join  (actual time=0.0229..0.0248 rows=7 loops=1)
            -> Sort: o.order_id  (actual time=0.0199..0.02 rows=7 loops=1)
                -> Filter: (o.shipping_option_id is not null)  (actual time=0.0139..0.0148 rows=7 loops=1)
                    -> Index lookup on o using idx_orders_user_purchase (user_id=1)  (actual time=0.0136..0.0142 rows=7 loops=1)
            -> Single-row index lookup on so using PRIMARY (shipping_option_id=o.shipping_option_id)  (actual time=571e-6..577e-6 rows=1 loops=7)
        -> Filter: (pay.`status` = 'APPROVED')  (actual time=0.0012..0.00131 rows=0.857 loops=7)
            -> Index lookup on pay using fk_payment_order (order_id=o.order_id)  (actual time=0.00104..0.00113 rows=0.857 loops=7)
    -> Single-row index lookup on pm using PRIMARY (payment_method_id=pay.payment_method_id)  (actual time=0.00104..0.00104 rows=0.857 loops=7)
-> Select #2 (subquery in projection; dependent)
    -> Aggregate: json_arrayagg(json_object('order_item_id',oi.order_item_id,'sku',pv.sku,'product',p.`name`,'quantity',oi.quantity,'unit_price',oi.unit_price))  (actual time=0.00464..0.00466 rows=1 loops=7)
… 5 more lines
```

### Task 9: Sarah's returns with refund/exchange status and fees

Before 6.1 ms, after 6.4 ms (+4%).

No new index needed: 2 returns, reached through `fk_orders_user` → `fk_return_request_order` → unique keys. After `idx_orders_user_purchase` is applied, the `orders` access stays a covering lookup, since the query reads only `order_id`, which every secondary index carries.

Plan before: **MySQL** · 20 rows read

```text
-> Sort: rr.requested_at DESC, rr.return_id, ri.return_item_id  (actual time=0.032..0.0322 rows=2 loops=1)
    -> Stream results  (actual time=0.017..0.0245 rows=2 loops=1)
        -> Nested loop inner join  (actual time=0.0152..0.0217 rows=2 loops=1)
            -> Nested loop inner join  (actual time=0.0141..0.0203 rows=2 loops=1)
                -> Nested loop inner join  (actual time=0.013..0.0187 rows=2 loops=1)
                    -> Nested loop left join  (actual time=0.0116..0.0168 rows=2 loops=1)
                        -> Nested loop left join  (actual time=0.0111..0.0154 rows=2 loops=1)
                            -> Nested loop left join  (actual time=0.00892..0.0128 rows=2 loops=1)
                                -> Nested loop inner join  (actual time=0.00812..0.0114 rows=2 loops=1)
                                    -> Nested loop inner join  (actual time=0.00604..0.00837 rows=2 loops=1)
                                        -> Covering index lookup on o using fk_orders_user (user_id=1)  (actual time=0.00283..0.00329 rows=7 loops=1)
                                        -> Index lookup on rr using fk_return_request_order (order_id=o.order_id)  (actual time=649e-6..678e-6 rows=0.286 loops=7)
… 7 more lines
```

Plan after: **MySQL** · 20 rows read

```text
-> Sort: rr.requested_at DESC, rr.return_id, ri.return_item_id  (actual time=0.047..0.0472 rows=2 loops=1)
    -> Stream results  (actual time=0.0315..0.0409 rows=2 loops=1)
        -> Nested loop inner join  (actual time=0.0277..0.0361 rows=2 loops=1)
            -> Nested loop inner join  (actual time=0.0255..0.0333 rows=2 loops=1)
                -> Nested loop inner join  (actual time=0.0234..0.0308 rows=2 loops=1)
                    -> Nested loop left join  (actual time=0.021..0.0279 rows=2 loops=1)
                        -> Nested loop left join  (actual time=0.0205..0.0253 rows=2 loops=1)
                            -> Nested loop left join  (actual time=0.0172..0.0215 rows=2 loops=1)
                                -> Nested loop inner join  (actual time=0.0164..0.0198 rows=2 loops=1)
                                    -> Nested loop inner join  (actual time=0.0127..0.015 rows=2 loops=1)
                                        -> Covering index lookup on o using idx_orders_user_purchase (user_id=1)  (actual time=0.00571..0.00625 rows=7 loops=1)
                                        -> Index lookup on rr using fk_return_request_order (order_id=o.order_id)  (actual time=0.0011..0.00114 rows=0.286 loops=7)
… 7 more lines
```

### Task 10: Average days between Sarah's purchases

Before 5.7 ms, after 5.8 ms (+2%).

Already a lookup on `user_id` (7 orders). `idx_orders_user_purchase` makes it a covering lookup; the runtime was already at the floor of a round trip.

Plan before: **MySQL** · 7 rows read

```text
-> Table scan on <temporary>  (actual time=0.0243..0.0244 rows=1 loops=1)
    -> Aggregate using temporary table  (actual time=0.0242..0.0242 rows=1 loops=1)
        -> Table scan on purchases  (actual time=0.0193..0.0195 rows=6 loops=1)
            -> Materialize CTE purchases  (actual time=0.0191..0.0191 rows=6 loops=1)
                -> Window aggregate with buffering: lag(orders.ordered_at) OVER (ORDER BY orders.ordered_at )   (actual time=0.0143..0.0168 rows=6 loops=1)
                    -> Sort: orders.ordered_at  (actual time=0.00988..0.00996 rows=6 loops=1)
                        -> Filter: ((orders.order_type = 'PURCHASE') and (orders.`status` <> 'CANCELLED'))  (actual time=0.00554..0.00654 rows=6 loops=1)
                            -> Index lookup on orders using fk_orders_user (user_id=1)  (actual time=0.00504..0.00546 rows=7 loops=1)
```

Plan after: **MySQL** · 6 rows read

```text
-> Table scan on <temporary>  (actual time=0.0248..0.0248 rows=1 loops=1)
    -> Aggregate using temporary table  (actual time=0.0245..0.0245 rows=1 loops=1)
        -> Table scan on purchases  (actual time=0.0196..0.0198 rows=6 loops=1)
            -> Materialize CTE purchases  (actual time=0.0195..0.0195 rows=6 loops=1)
                -> Window aggregate with buffering: lag(orders.ordered_at) OVER (ORDER BY orders.ordered_at )   (actual time=0.0143..0.0173 rows=6 loops=1)
                    -> Sort: orders.ordered_at  (actual time=0.00908..0.00912 rows=6 loops=1)
                        -> Filter: ((orders.order_type = 'PURCHASE') and (orders.`status` <> 'CANCELLED'))  (actual time=0.0045..0.006 rows=6 loops=1)
                            -> Covering index lookup on orders using idx_orders_user_purchase (user_id=1, order_type='PURCHASE')  (actual time=0.00375..0.00483 rows=6 loops=1)
```

### Task 11: % of carts in past 30 days never converted

Before 19.5 ms, after 12.2 ms (-38%).

`idx_cart_created_status (created_at, status)` is a covering index: the range scan reads only the carts created in the past 30 days (about 28,000) and never touches the table rows.

Plan before: **MySQL** · full scan · 138,008 rows read

```text
-> Aggregate: count(0), count((case when (cart.`status` <> 'CONVERTED') then 1 end)), count(0), count((case when (cart.`status` = 'CONVERTED') then 1 end)), count((case when (cart.`status` = 'ABANDONED') then 1 end)), count((case when (cart.`status` = 'ACTIVE') then 1 end)), count((case when (cart.`status` <> 'CONVERTED') then 1 end))  (actual time=14.7..14.7 rows=1 loops=1)
    -> Filter: (cart.created_at >= <cache>((now() - interval 30 day)))  (actual time=0.155..9.68 rows=28319 loops=1)
        -> Table scan on cart  (actual time=0.152..6.92 rows=138008 loops=1)
```

Plan after: **MySQL** · 28,319 rows read

```text
-> Aggregate: count(0), count((case when (cart.`status` <> 'CONVERTED') then 1 end)), count(0), count((case when (cart.`status` = 'CONVERTED') then 1 end)), count((case when (cart.`status` = 'ABANDONED') then 1 end)), count((case when (cart.`status` = 'ACTIVE') then 1 end)), count((case when (cart.`status` <> 'CONVERTED') then 1 end))  (actual time=7.08..7.08 rows=1 loops=1)
    -> Filter: (cart.created_at >= <cache>((now() - interval 30 day)))  (actual time=0.14..2.16 rows=28319 loops=1)
        -> Covering index range scan on cart using idx_cart_created_status over ('2026-11-03 22:08:15' <= created_at)  (actual time=0.139..1.34 rows=28319 loops=1)
```

### Task 12: Top 3 co-purchased with headphones

Before 209.8 ms, after 65.3 ms (-69%).

Rewritten, no index: the original query expanded `(p)-[:IN_CATEGORY]->(c)` for each of the 143,955 order-product rows before counting, which was 1.6M of its 2.55M db hits. The new query keeps each headphones order once (`WITH DISTINCT o`), counts orders per product first (5,403 products), and the planner sorts those counts before it follows `IN_CATEGORY`, from the top down, stopping once 3 products outside headphones pass the filter: 3 expansions and 12 db hits instead of 1.6M. 491,205 db hits in total, same three rows. The plan already started from a unique-index seek on `Category(name)`, so there was no scan to remove. The `before` numbers come from the original query (commit `81b315a^`, also kept as `ORIGINAL` in `tests/test_task12.py`); rerunning `--label before` now measures the rewritten query.

Query before the rewrite:

```cypher
MATCH (:Category {name: 'headphones'})<-[:IN_CATEGORY]-(:Product)<-[:CONTAINS]-(o:Order {order_type: 'PURCHASE'})
WHERE o.status <> 'CANCELLED'
MATCH (o)-[:CONTAINS]->(p:Product)-[:IN_CATEGORY]->(c:Category)
WHERE c.name <> 'headphones'
RETURN p.product_id AS product_id, p.name AS name, c.name AS category, count(DISTINCT o) AS orders
ORDER BY orders DESC, product_id
LIMIT 3
```

Plan before: **Neo4j** · 2,552,825 db hits

```text
Operator             Details                                                       Rows    DB Hits
ProduceResults       product_id, name, category, orders                            3       0
Top                  orders DESC, product_id ASC LIMIT 3                           3       0
EagerAggregation     cache[p.product_id] AS product_id, cache[p.name] AS name, c…  4568    0
CacheProperties      cache[p.product_id], cache[p.name]                            87186   174372
Filter               NOT cache[c.name] = $autostring_3 AND c:Category              87186   231141
Expand(All)          (p)-[:IN_CATEGORY]->(c)                                       143955  1595563
Filter               p:Product                                                     143955  143955
Expand(All)          (o)-[:CONTAINS]->(p)                                          143955  229609
Filter               o.order_type = $autostring_1 AND NOT o.status = $autostring…  42827   130627
Expand(All)          (anon_2)<-[:CONTAINS]-(o)                                     44092   45883
Filter               anon_2:Product                                                835     835
Expand(All)          (anon_0)<-[:IN_CATEGORY]-(anon_2)                             835     838
NodeUniqueIndexSeek  UNIQUE anon_0:Category(name) WHERE name = $autostring_0       1       2

Total database accesses: 2552825, total allocated memory: 4983128
```

Plan after: **Neo4j** · 491,205 db hits

```text
Operator             Details                                                       Rows    DB Hits
ProduceResults       product_id, name, category, orders                            3       0
Projection           cache[p.product_id] AS product_id, p.name AS name, cache[c.…  3       3
Limit                3                                                             3       0
Filter               NOT cache[c.name] = $autostring_3 AND c:Category              3       6
Expand(All)          (p)-[:IN_CATEGORY]->(c)                                       3       12
Sort                 orders DESC, `p.product_id` ASC                               3       0
Projection           cache[p.product_id] AS `p.product_id`                         5403    5403
EagerAggregation     p, count(DISTINCT o) AS orders                                5403    0
Filter               p:Product                                                     117237  117237
Expand(All)          (o)-[:CONTAINS]->(p)                                          117237  190359
Distinct             o                                                             36561   0
Filter               o.order_type = $autostring_1 AND NOT o.status = $autostring…  42827   130627
Expand(All)          (anon_2)<-[:CONTAINS]-(o)                                     44092   45883
Filter               anon_2:Product                                                835     835
Expand(All)          (anon_0)<-[:IN_CATEGORY]-(anon_2)                             835     838
NodeUniqueIndexSeek  UNIQUE anon_0:Category(name) WHERE name = $autostring_0       1       2

Total database accesses: 491205, total allocated memory: 7105104
```

### Task 13: Days since last purchase and order count per user

Before 81.8 ms, after 35.3 ms (-57%).

The task returns every user, so reading all 11,000 users (the covering scan on the primary key) stays. `idx_orders_user_purchase (user_id, order_type, status, ordered_at)` makes the per-user lookup into `orders` covering: the filter and `MAX(ordered_at)` are answered from the index without reading about 108,000 order rows.

Plan before: **MySQL** · full scan · 123,200 rows read

```text
-> Group aggregate: max(o.ordered_at), count(o.order_id), max(o.ordered_at)  (actual time=0.059..72.8 rows=11000 loops=1)
    -> Nested loop left join  (actual time=0.0466..67.5 rows=108611 loops=1)
        -> Covering index scan on u using PRIMARY  (actual time=0.0366..0.632 rows=11000 loops=1)
        -> Filter: ((o.order_type = 'PURCHASE') and (o.`status` <> 'CANCELLED'))  (actual time=0.0036..0.00578 rows=9.8 loops=11000)
            -> Index lookup on o using fk_orders_user (user_id=u.user_id)  (actual time=0.00349..0.00502 rows=10.2 loops=11000)
```

Plan after: **MySQL** · full scan · 121,000 rows read

```text
-> Group aggregate: max(o.ordered_at), count(o.order_id), max(o.ordered_at)  (actual time=0.0461..31 rows=11000 loops=1)
    -> Nested loop left join  (actual time=0.0419..26 rows=108611 loops=1)
        -> Covering index scan on u using PRIMARY  (actual time=0.0356..0.626 rows=11000 loops=1)
        -> Filter: ((o.order_type = 'PURCHASE') and (o.`status` <> 'CANCELLED'))  (actual time=795e-6..0.002 rows=9.8 loops=11000)
            -> Covering index lookup on o using idx_orders_user_purchase (user_id=u.user_id, order_type='PURCHASE')  (actual time=693e-6..0.00123 rows=10 loops=11000)
```

# Contributions

Work was split by GitHub issue: each one had an owner and was merged through a pull request reviewed by a teammate. The issue and PR numbers are in the repository.

**Donghyuk Kang (Pigrabbit)**
- Infrastructure: Docker Compose for the four stores, the Python project skeleton with one query class per store, GitHub Actions CI
- Design: the v1 design draft (Parts 1.1, 1.2, 1.3, 1.6), the MySQL DDL and ERD, the MongoDB collections, validators, and indexes
- Data: the generator contract, the data generator, Sarah's scripted history, the MySQL and MongoDB loaders
- Queries: Tasks 3, 4, 6, 10, 11, 13, and the final versions of Tasks 8 and 9
- Performance: the `perf` harness, the before and after runs, the MySQL and MongoDB indexes, and the Task 12 Cypher rewrite
- Write-ups: 1.1, 1.2, 1.3, 1.5, 1.6, 1.7, 1.9; the revision log; report assembly

**Ryan Hsu (ryan-hsu-17)**
- Design: the Redis key design and the Neo4j graph model
- Data: the Redis and Neo4j loaders, the data checks (`generator.check`)
- Queries: Tasks 1, 2, 5, 7, 12
- Performance: the MySQL version of Task 12, timed against the Cypher query for the comparison in 1.10
- Write-ups: 1.4, 1.8, 1.10; the README

**Sean Neiza (slneiza)**
- Queries: first drafts of Tasks 8 and 9

# Citations and use of AI

We added a citation in the same pull request where a source was used, so the list below is the full record kept during the project ([`docs/CITATIONS.md`](https://github.com/Pigrabbit/database-ecommerce/blob/main/docs/CITATIONS.md)). Each entry gives what we learned and whether we agreed, disagreed, or adapted it.

Most entries are Claude (Claude Code), which we used as a pair programmer: drafting code from an issue we had written, explaining database features, and drafting write-ups from our own notes and measurements. The design decisions were ours, and the entries record where we changed or rejected a suggestion. For example, we rejected regenerating the data to keep Sarah's Task 6 result fixed (entry 16), kept two separate cart indexes instead of a merged one that only matched them with a plan hint (entry 20), and corrected one of our own revision log claims after reading MongoDB's time-series documentation and source (entry 19). Every number in this report comes from our own runs, not from the AI.

**[1] Claude Opus 5.5 (Claude Code)**  
2026-11-27, Donghyuk Kang. Used for: #3: Docker Compose setup

- *What we learned:* A Compose setup for the four stores, with credentials and ports in `.env`
- *Our take:* Adapted. Kept the compose structure. We chose the versions, ports, and DB accounts, and added GUI client instructions to the README

**[2] Claude Opus 5.5 (Claude Code)**  
2026-11-27, Donghyuk Kang. Used for: #4: Python project skeleton

- *What we learned:* A uv project layout with one connection helper per store, a smoke script, query classes per store with `run()`, `explain()` and `source()`
- *Our take:* Adapted. We replaced the planned raw query files (`taskNN.sql`, `.js`, ...) with one `taskNN.py` per task holding its queries as `Sql` / `Cypher` / `RedisCommands` / `MongoFind` / `MongoAggregate` objects, and kept per-task result tests optional

**[3] Claude Opus 5.5 (Claude Code)**  
2026-11-28, Donghyuk Kang. Used for: #5: ERD Documentation

- *What we learned:* Writing a crow's foot ERD in Mermaid split by domain
- *Our take:* Adapted. We split the ERD by domain for the report

**[4] Claude Opus 5.5 (Claude Code)**  
2026-11-28, Donghyuk Kang. Used for: GitHub Actions CI

- *What we learned:* A workflow that starts the Compose databases on the runner, runs the smoke script and pytest, and a `REQUIRE_DB=1` switch in `tests/conftest.py` so CI fails instead of skipping `db` tests when a database is down
- *Our take:* Adapted. We chose uv over pip and left out lint and data loading for now. Load steps will be added once the loaders exist

**[5] Claude Opus 5.5 (Claude Code)**  
2026-11-28, Donghyuk Kang. Used for: #6: MongoDB Time Series collection and schema documentation

- *What we learned:* Time-series collections bucket documents by `metaField` and time; a high-cardinality field like `session_id` in `metaField` makes tiny buckets. MongoDB 8.0 time-series collections do not support schema validators. MongoDB docs: [Time Series Collection Limitations](https://www.mongodb.com/docs/v8.0/core/timeseries/timeseries-limitations/)
- *Our take:* Adapted. We chose a time-series collection for events and kept `session_id` out of `meta` as suggested.

**[6] Claude Opus 5.5 (Claude Code)**  
2026-11-28, Donghyuk Kang. Used for: #10: Generator contract

- *What we learned:* A JSONL contract with one file per MySQL table plus the two MongoDB collections, plain JSON with money as strings and UTC timestamps, a hand-written sample dataset whose foreign keys resolve, and a test that checks the samples against `schema.sql`
- *Our take:* Adapted. We kept plain JSON for every file instead of Extended JSON for the MongoDB files, so the Redis and Neo4j loaders need no BSON parsing. We kept containers in UTC and convert to America/Chicago only in Task 6.

**[7] Claude Opus 5.5 (Claude Code)**  
2026-11-28, Donghyuk Kang. Used for: #11: Data generator

- *What we learned:* A seeded generator in stdlib `random` with Faker only for small name and address pools, popularity weights by Zipf rank, a cumulative-weight sampler that only picks products created before a given time, and a contract test run on both the samples and a `--scale 0.01` output
- *Our take:* Adapted. We kept the planted patterns (popularity skew, headphones co-purchase companions, ~10% low stock) so task results are easy to explain, and left Sarah's history to #12

**[8] Claude Opus 5.5 (Claude Code)**  
2026-11-29, Donghyuk Kang. Used for: #12: Sarah's history

- *What we learned:* A scripted history for Sarah in `generator/sarah.py`, with every time set as `NOW` − *d* days at a fixed America/Chicago time. It is written before the random data so her rows get the lowest IDs, and a test checks each item on the spec's Sarah list
- *Our take:* Adapted. Claude suggested picking her products from the random catalog by rule. We pinned the story's products (dress, headphones, ceramic vase, skillet, book) as products 1–5 instead, so they exist at every `--scale`. We also give all of her orders and returns shipment and status history rows, which matches the story

**[9] Claude Opus 5.5 (Claude Code)**  
2026-11-29, Donghyuk Kang. Used for: #13: MySQL loader

- *What we learned:* A loader that truncates every table with foreign key checks off, then inserts the JSONL files in `schema.sql` order with batched `executemany` and foreign key checks on, plus shared loader helpers (`--data`, JSONL reading, count report) for #14–#16 and a test that loads the samples twice into a throwaway `ecommerce_test` database
- *Our take:* Adapted. We chose batched `executemany` over `LOAD DATA LOCAL INFILE` to avoid server config and a CSV step, kept foreign key checks on so a bad reference fails the load, and test in a separate database so pytest never wipes the local load

**[10] Claude Opus 5.5 (Claude Code)**  
2026-11-29, Donghyuk Kang. Used for: #14: MongoDB loader

- *What we learned:* A loader that converts the contract's fields to Int64, Decimal128, and dates, clears with `delete_many({})`.
- *Our take:* Adapted. We convert named fields instead of matching key names recursively, so `attributes` and `options` stay as generated, and kept the loader independent of MySQL: the tests compare IDs with the MySQL files and the cross-store checks stay in #17

**[11] Claude Opus 5.5 (Claude Code)**  
2026-11-30, Ryan Hsu. Used for: #7: Redis key design

- *What we learned:* A sorted set per user with one member per product (score = last view time) gives distinct "last viewed" products in one `ZRANGE ... BYSCORE REV LIMIT` call; trimming by score and rank bounds memory; a TTL on cache-aside stock keys bounds staleness when the post-commit write is lost; sessions as hashes plus a per-user set of session IDs support cross-device logout
- *Our take:* Adapted. The draft stored the session as a serialized value; we made it a hash. We chose 180 days for "past six months", a 300 s stock TTL, and a 30 min sliding session TTL. After review we dropped the session's cached `cart_id` (it goes stale after a checkout on another device) and the per-user session set (no use in the story), and added a TTL on `recent:` keys

**[12] Claude Opus 5.5 (Claude Code)**  
2026-11-30, Ryan Hsu. Used for: #8: Neo4j graph model

- *What we learned:* A co-purchase graph with `User`, `Order`, `Product`, and `Category` nodes; one `CONTAINS` edge per order item so counts match MySQL; uniqueness constraints so `MERGE` uses an index; and a Task 12 traversal that starts from the `headphones` category and counts distinct purchase orders
- *Our take:* Kept the draft. We kept `User` and `Category` nodes (Open Question 3) for the 1.10 multi-hop questions, kept exchange orders with an `order_type` filter, and left other headphones out of the Task 12 result. After review we added `status` to `Order` so Task 12 leaves out cancelled orders, and made the nightly sync add every new product, not only ordered ones

**[13] Claude Opus 5.5 (Claude Code)**  
2026-11-30, Ryan Hsu. Used for: #15: Redis loader

- *What we learned:* A loader in the shape of `loaders/mongo.py` that reduces view events to the latest view per (user, product) in Python before one `ZADD` per user, takes the 180-day cutoff from the Redis server clock, writes through non-transactional pipelines of 10k commands, clears only its own prefixes with `SCAN` + `UNLINK`, and tests in Redis DB 15 so the real keys in DB 0 are untouched
- *Our take:* Adapted. We kept the pre-reduce over replaying every view through `ZADD` + trims, since the result is the same and it sends one command per user. Sessions are limited to Sarah's latest per device, as the key design says

**[14] Claude Opus 5.5 (Claude Code)**  
2026-11-30, Ryan Hsu. Used for: #16: Neo4j loader

- *What we learned:* A loader in the shape of `loaders/mongo.py` that clears the graph with `CALL { DETACH DELETE } IN TRANSACTIONS` in an auto-commit session, runs the constraints file statement by statement, and loads with `UNWIND $rows ... MERGE` in 5k batches, mapping `variant_id` to `product_id` in Python
- *Our take:* Adapted. We kept one `CONTAINS` per order item so counts match MySQL, and after review gave the tests their own throwaway Neo4j container (`ecom-neo4j-test`), like the separate MySQL test database, so `pytest` never clears the loaded graph

**[15] Claude Opus 5.5 (Claude Code)**  
2026-11-30, Ryan Hsu. Used for: #17: Data checks, and Tasks 1, 2, 5, 7, 12 (#18, #19, #22, #24, #29)

- *What we learned:* A check script that measures every window from the manifest `NOW`, finds MySQL date columns through `information_schema`, and reports a store error as a FAIL instead of crashing. For the tasks: `$unionWith` to list products with 0 views in Task 5, building the Task 2 cutoff from Redis `TIME` inside `run()`, and that redis-py returns `[member, score]` pairs for `WITHSCORES`
- *Our take:* Adapted. We let `expected_ship_date` / `expected_delivery_date` run up to 30 days past `NOW`, since they are forecasts, and flagged it against the generator contract. After review we added the cross-file rules, event values, and event shapes that the READMEs promise, with each rule as a `COUNT(*)` of violating rows and the refund amount in `Decimal`. Task 5 at 3.8 s is left for #33 rather than tuned here

**[16] Claude Opus 5.5 (Claude Code)**  
2026-12-01, Donghyuk Kang. Used for: #23: Task 6

- *What we learned:* One aggregation that converts hours with a time zone name (so daylight saving time is handled) and counts searches per period in one `$group`.
- *Our take:* Adapted. We chose one row per term with a column per period. Claude suggested regenerating the data, then moving Sarah's searches closer to `NOW`, to keep the result at 9. We rejected both because we cannot control when a grader runs the queries, and documented the limitation instead

**[17] Claude Opus 5.5 (Claude Code)**  
2026-12-02, Donghyuk Kang. Used for: #27: Tasks 10

- *What we learned:* `LAG()` over Sarah's orders for the gaps between purchases
- *Our take:* Adapted.

**[18] Claude Opus 5.5 (Claude Code)**  
2026-12-02, Donghyuk Kang. Used for: #25, #26: Tasks 8, 9

- *What we learned:* `JSON_ARRAYAGG` to keep one row per order with its items, which does not keep item order, so `run()` sorts them; putting the approved-payment filter in the `LEFT JOIN`'s `ON` so exchange orders stay
- *Our take:* Adapted. We chose one row per order for Task 8, one row per returned item for Task 9 with the refund and restocking fee shown per return, and an empty refund (not 0.00) for exchanges

**[19] MongoDB docs: [Time Series Indexes](https://www.mongodb.com/docs/manual/core/timeseries/timeseries-index/), [Secondary Indexes on Time Series Collections](https://www.mongodb.com/docs/manual/core/timeseries/timeseries-secondary-index/); [mongo `src/mongo/db/timeseries/README.md`](https://github.com/mongodb/mongo/blob/master/src/mongo/db/timeseries/README.md)**  
2026-12-03, Donghyuk Kang. Used for: #33: write cost of the time-series perf indexes (REVISIONS 22, 24, 25)

- *What we learned:* Time-series indexes are on bucket documents; time-field keys map to `control.min/max`, and `meta` is one value per bucket, so most event inserts leave the meta keys unchanged
- *Our take:* Adapted. We corrected the "every event insert updates two indexes" claim in revision 25. When exactly an index entry is rewritten is not stated in the docs, so we wrote it as "may", not as certain

**[20] Claude Opus 5.5 (Claude Code)**  
2026-12-03, Donghyuk Kang. Used for: #33: dropping the Task 3 and 5 perf indexes; cart index merge experiment

- *What we learned:* Measured that a merged `cart (status, created_at)` index needs a `SKIP_SCAN` hint to match the two separate indexes for Task 11: without it the optimizer scans all 138,008 index entries (14.0 ms vs 7.2 ms on the server)
- *Our take:* Agreed. Kept the two cart indexes; we did not want a hint that pins the plan

**[21] Claude Opus 5.5 (Claude Code)**  
2026-12-03, Donghyuk Kang. Used for: #31–#34: perf harness, measurements, and report

- *What we learned:* The `perf` package: it records the queries each task's `run()` executes, takes the median of 3 runs, captures `EXPLAIN ANALYZE`, MongoDB `executionStats`, Neo4j `PROFILE`, and Redis command complexity, saves one JSON per task and label, and renders `perf/results.md`, `docs/queries.md`, and the runtime and work-examined charts (matplotlib). Also `python -m perf.indexes apply/drop/status` and the Task 12 Cypher rewrite.
- *Our take:* Adapted. We set the scope (every full scan in a plan, plus Task 5), kept the perf indexes outside the init schema so the baseline can be measured again.

**[22] Claude Opus 5.5 (Claude Code)**  
2026-12-03, Ryan Hsu. Used for: #36, #39, #41: write-ups for 1.4, 1.8, 1.10

- *What we learned:* Drafts of the three sections from our Redis and Neo4j READMEs, plus a MySQL version of Task 12 (nine joined tables) timed the same way as `perf` (one warm-up, median of 3): about 285 ms, against 65.3 ms for the rewritten Cypher
- *Our take:* Adapted. We report Neo4j as about 4x faster on Task 12 at our data size, and also argue for the graph on how cost grows and how easy queries are to write. A three-hop recommendation timing from the draft was dropped because its queries are not in the repo. Guest carts and the extra Redis uses are marked as not built but potentially useful in real life production

**[23] Claude Opus 5.5 (Claude Code)**  
2026-12-04, Donghyuk Kang. Used for: #35, #37, #38, #40: write-ups for 1.1, 1.2, 1.3, 1.5, 1.6, 1.7, 1.9

- *What we learned:* Drafts of the sections from the design draft (`docs/design/dh.md`), REVISIONS 1–26, and the schema READMEs, plus measurements on the loaded data.
- *Our take:* Adapted. We kept the design draft as the v1 baseline and wrote the sections from what we built.

**[24] PCI SSC FAQs [1533](https://www.pcisecuritystandards.org/faqs/1533), [1091](https://www.pcisecuritystandards.org/faqs/1091), [1588](https://www.pcisecuritystandards.org/faqs/1588); [Stripe integration security guide](https://docs.stripe.com/security/guide)**  
2026-12-04, Donghyuk Kang. Used for: #38: payment data security in 1.7

- *What we learned:* Sensitive authentication data must not be stored after authorization, even encrypted; truncation keeps at most the first 6 and last 4 PAN digits; SAQ A covers merchants that embed or redirect to a provider's payment page; untokenized card intake can mean more than 300 controls
- *Our take:* Agreed. We store only the provider token, brand, last 4, and expiry. We did not cite PCI DSS requirement numbers, because we did not check them against the standard itself

**[25] Claude Opus 5.5 (Claude Code)**  
2026-12-04, Donghyuk Kang. Used for: #44: README final and fresh-clone test

- *What we learned:* A `python -m queries` runner that reuses the perf recorder to print every query a task ran with its first 10 rows; a README ordered the way a grader reads it (quick start, setup, load, run, perf, where each deliverable is), with contributor conventions moved to CONTRIBUTING; running the fresh-clone test under a separate `COMPOSE_PROJECT_NAME` so it gets empty volumes and leaves the loaded dataset alone
- *Our take:* Adapted. We kept the runner and the README order. We kept the GUI client table, which the draft had marked optional to drop, because graders may want to look at the data directly

**[26] Claude Opus 5.5 (Claude Code)**  
2026-12-04, Donghyuk Kang. Used for: #42, #43, #45: report assembly, citations

- *What we learned:* `docs/report/build.py`, which joins the section files and generates Part 2 and the Part 3 plan excerpts from the saved perf runs so the report cannot drift from the measurements; `pdf.sh` (Mermaid diagrams rendered with mermaid-cli, PDF with md-to-pdf); first drafts of the one-paragraph reading of each task's result, checked against the query output; the revision log's PR numbers, taken from the commit that first added each entry
- *Our take:* Adapted. We checked every number in the task paragraphs against our own query output and corrected the contribution list against the commit history.
