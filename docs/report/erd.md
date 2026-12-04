# 1.2 ERD: MySQL

Crow's foot ERD of the relational part of the design. It matches [`schema/mysql/schema.sql`](../../schema/mysql/schema.sql) table by table and column by column.

There is one overview of all 23 tables and their relationships, then one detailed diagram per domain with every column. In the domain diagrams, tables from another domain appear as empty boxes, so relationships that cross domains are still visible.

How to read the columns:
- `PK`, `FK`, `UK` = primary, foreign, unique key. `cart_item` and `shipment_item` have composite PKs. `order_item` and `return_item` have composite unique keys; see Keys and constraints.
- Mermaid types cannot contain a comma, so `decimal` precision is in the comment: `"10,2"` = `DECIMAL(10,2)`.
- `enum` columns list their values in the comment.
- `NULL` in the comment = nullable. Every other column is `NOT NULL`.
- Times are `datetime` in UTC.

## Overview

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

## 1. Users, catalog, cart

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

## 2. Orders, payment, shipping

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

## 3. Returns, notifications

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

## Cardinality notes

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

## Value lists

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

## Keys and constraints

- Composite keys: `cart_item` PK `(cart_id, variant_id)`, `shipment_item` PK `(shipment_id, order_item_id)`. Unique `order_item (order_id, variant_id)` and `return_item (return_id, order_item_id)`.
- CHECK constraints: quantities `> 0`; `stock_qty`, prices, fees, and amounts `>= 0`; rates between 0 and 1; `orders.total = subtotal + tax_amount + shipping_fee`; `cart_id` is set exactly when `order_type = PURCHASE`; `shipment.expected_ship_date <= expected_delivery_date`; `shipping_option.min_days <= max_days`; `exchange_order_id` only on `EXCHANGE` returns; a notification has exactly one of `order_id` / `return_id`.
- Foreign keys use the default `RESTRICT`. Nothing cascades, so orders, payments, and their history cannot be deleted by accident.
- Indexes in `schema.sql`: only the PK, the unique keys, and the index InnoDB creates on its own for each foreign key column. Three query indexes from the performance evaluation live in [`schema/mysql/perf-indexes.sql`](../../schema/mysql/perf-indexes.sql), so the baseline can be measured again: `cart (status)` for Task 7, `cart (created_at, status)` for Task 11, and `orders (user_id, order_type, status, ordered_at)` for Tasks 10 and 13 (REVISIONS 21, 24).
- Enforced by the app, not the DDL (rules across rows, which `CHECK` cannot express): one `ACTIVE` cart per user; `orders.tax_amount` = sum of `order_item.tax_amount`; per order item, the sum of `shipment_item.quantity` ≤ `order_item.quantity`.
