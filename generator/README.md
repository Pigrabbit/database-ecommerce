# Generator contract

What `python -m generator` writes, and what loaders and queries can rely on. The generator (#11) and Sarah's history (#12) produce exactly this. Loaders (#13–#16) and queries can be written from this page and [`samples/`](samples/) before the generator runs.

## Run

```bash
python -m generator                         # full dataset into data/
python -m generator --scale 0.01            # small dataset to develop against
python -m generator --now 2026-11-30T00:00:00Z --seed 7 --out /tmp/data
```

| Flag | Default | Meaning |
|---|---|---|
| `--scale` | `1.0` | Multiplies every volume (users, products, carts, orders, events, ...). Fixed tables (`category`, `return_policy`, `shipping_option`, `tax_rate`) and Sarah are not scaled |
| `--seed` | `53001` | Random seed. Same seed + same `--now` + same scale = same files |
| `--now` | generation time | The `NOW` anchor, UTC, ISO 8601 with `Z` |
| `--out` | `data/` | Output directory (gitignored) |

Volumes at `--scale 1.0` are about 10% above the spec minimums: 11k users, 5.5k products, 110k orders, 550k events. `--scale 0.01` gives about 110 users, 55 products, 1.1k orders, 5.5k events.

## Output

```
data/
  manifest.json            now, seed, scale, sarah_user_id, row count per file
  mysql/<table>.jsonl      one file per MySQL table, file name = table name (23 files)
  mongo/products.jsonl     one line per products document
  mongo/events.jsonl       one line per behavior event
```

[`samples/`](samples/) has the same layout, so a loader only changes the root path to run on it.

```json
{"now": "2026-11-28T00:00:00Z", "seed": 53001, "scale": 1.0, "sarah_user_id": 1,
 "counts": {"mysql/users": 11000, "...": 0, "mongo/events": 550000}}
```

### Who reads what

| Loader | Reads | Builds |
|---|---|---|
| MySQL (#13) | `mysql/*.jsonl` | Every table. Load in the order of `CREATE TABLE` in [`schema.sql`](../schema/mysql/schema.sql), which is FK order |
| MongoDB (#14) | `mongo/products.jsonl`, `mongo/events.jsonl` | `products`, `events` |
| Redis (#15) | `mongo/events.jsonl` | `recent:{user_id}` from `view` events (score = `ts` as epoch seconds, member = `product_id`), `session:{session_id}` from the events of one `session_id` (`user_id`, `device`, first and last `ts`) |
| | `mysql/product_variant.jsonl` | `stock:{variant_id}` from `stock_qty` |
| Neo4j (#16) | `mysql/users.jsonl`, `category.jsonl`, `product.jsonl` | Nodes. `category.parent_id` gives the sub category → top-level link |
| | `mysql/orders.jsonl`, `order_item.jsonl`, `product_variant.jsonl` | `Order` nodes and order → product edges. `order_item` holds `variant_id`; map it to `product_id` with `product_variant` |
| Data checks (#17) | `manifest.json` | `now` for the time window checks |

Redis key formats and the graph model are decided in #7 and #8. Everything they need is in the files above, so neither adds a file.

## Encoding

Every line is one JSON object, UTF-8 (`home décor` is written as is, not `é`).

| MySQL type | JSON | Example |
|---|---|---|
| `BIGINT`, `INT`, `SMALLINT`, `TINYINT` | number | `42` |
| `DECIMAL(10, 2)`, `DECIMAL(5, 4)` | string with exactly that many decimals | `"59.90"`, `"0.0625"` |
| `DATETIME` | string, UTC, `YYYY-MM-DDTHH:MM:SSZ` | `"2026-11-20T19:42:10Z"` |
| `DATE` | string, `YYYY-MM-DD` | `"2026-11-26"` |
| `BOOLEAN` | `true` / `false` | `true` |
| `ENUM`, `VARCHAR`, `CHAR` | string, ENUM values spelled exactly as in `schema.sql` | `"ACTIVE"` |
| `NULL` | `null` | |

- MySQL files: keys are the table's columns in `schema.sql` order, and every key is present on every line (`null` when empty), so a loader can take the column list from the first line.
- MySQL `DATETIME` has no time zone. Strip the `Z` and write the UTC value: `"2026-11-20T19:42:10Z"` → `'2026-11-20 19:42:10'`.
- Money is a string so no float rounding sneaks in. Use `Decimal` in Python.
- MongoDB files use the same plain JSON. The MongoDB loader converts these fields; everything else is stored as parsed (small ints stay Int32):

| Field | In JSON | Stored as |
|---|---|---|
| `_id`, `category_id`, `variants[].variant_id`, `meta.user_id`, `product_id`, `variant_id`, `cart_id` | number | Int64 (`bson.Int64`) |
| `base_price`, `variants[].price` | string | Decimal128 (`bson.Decimal128(Decimal(s))`) |
| `created_at`, `ts` | string | date (`datetime.fromisoformat(s)`, UTC) |

## IDs

- The generator assigns every `BIGINT` ID. Each table counts from 1 with no gaps.
- Loaders insert IDs as they are. No loader lets AUTO_INCREMENT, MongoDB, or Neo4j pick an ID, so the same `user_id`, `product_id`, `variant_id`, `category_id`, `order_id`, and `cart_id` mean the same thing in every store.
- `AUTO_INCREMENT` stays in the DDL for rows the app would insert later. After a load MySQL moves the counter past the largest ID.
- `session_id` is a UUID v4 string, the only ID that is not a number.

## Time

- `NOW` is the generation time in UTC, cut to whole seconds, unless `--now` sets it. It is written to `manifest.json`.
- Every timestamp in every file is between `NOW` − 365 days and `NOW`, including `users.created_at` and `product.created_at`. The exceptions are `shipment.expected_ship_date` and `expected_delivery_date`: they are planned dates, so an order shipped yesterday can be expected to arrive after `NOW`. They are at most 30 days after `NOW`.
- Every store holds UTC: MySQL `DATETIME` values are UTC, and all four containers run with `TZ=UTC`, so `NOW()`, `$$NOW`, and Cypher `datetime()` are UTC too.
- Task 6 buckets search times by **America/Chicago** local time: night 00:00–05:59, morning 06:00–11:59, afternoon 12:00–17:59, evening 18:00–23:59. In MongoDB: `{$hour: {date: "$ts", timezone: "America/Chicago"}}`. This is the only place that converts time zones.
- Queries use the store's current time, not `NOW` from the manifest. Data generated today is a day older tomorrow, so regenerate and reload before the baseline run (#32) and before submission. A `--now` in the past is for debugging only: "past 30 days" queries would return less.

## Sarah

| Field | Value |
|---|---|
| `user_id` | `1` (also `sarah_user_id` in the manifest) |
| `name` | `Sarah Miller` |
| `email` | `sarah@example.com` |

No other user has the first name Sarah, so "the user named Sarah" is one row. Her history is written by hand in [`sarah.py`](sarah.py), not drawn at random, so it is the same at every `--scale` and seed. Only the clock moves: every time is "`NOW` − *d* days, at a fixed America/Chicago local time". The data checks (#17) verify it.

**Story products.** Products 1–5 are fixed rows, created in the first week of the window. Other users buy and view them too.

| `product_id` | `name` | Sub category | Variants (`sku`) |
|---|---|---|---|
| 1 | `Linen Summer Dress` | dresses | `DRS-1-AQU-{XS..XL}` `59.90`, `DRS-1-CRL-{S,M,L}` `64.90` (`CRL-M` out of stock) |
| 2 | `Aero ANC Wireless Headphones` | headphones | `HPH-2-BLK`, `HPH-2-NVY` `199.00` |
| 3 | `Glazed Ceramic Vase` | vases | `VAS-3` `48.00` |
| 4 | `Cast Iron Skillet` | cookware | `CKW-4-25` `34.50`, `CKW-4-30` `42.50` |
| 5 | `Designing Data Systems` | technology | `TEC-5-PB` `39.99`, `TEC-5-HC` `54.99` |

**Address and payment.** `address_id` 1 (Chicago, IL, tax `0.0625`). `payment_method_id` 1 is a VISA card ending in 4242, and 2 is a Chase bank account.

**Orders.** Sarah's carts and orders are written before anyone else's, so they have the lowest IDs.

| `order_id` | *d* | Cart (`cart_id`, `last_device`) | Shipping | Pays with | Items | `status` |
|---|---|---|---|---|---|---|
| 1 | 330 | 1, LAPTOP | Economy | card | `TEC-5-PB`, `CKW-4-25` | `DELIVERED` |
| 2 | 250 | 2, TABLET | Standard | card | `HPH-2-BLK` | `DELIVERED` |
| 3 | 170 | 3, MOBILE | Standard | bank | `VAS-3` | `DELIVERED` |
| 4 | 95 | 4, DESKTOP | Overnight | card | `CKW-4-30` | `DELIVERED` |
| 5 | 40 | 5, LAPTOP (headphones added on TABLET) | Expedited | card | `HPH-2-NVY`, `DRS-1-AQU-M`, `VAS-3` | `DELIVERED` |
| 6 | 6 | 6, MOBILE | Standard | bank | `TEC-5-HC` | `SHIPPED` |
| 7 | 26 | none (`EXCHANGE`) | Standard | none | `DRS-1-AQU-L` at `0.00` | `DELIVERED` |

Other carts: 7 is `ABANDONED` (*d* 18, MOBILE, `DRS-1-CRL-M`), and 8 is `ACTIVE` (*d* 1, LAPTOP, `VAS-3` added on TABLET a day earlier, then `CKW-4-25`). Every one of her orders has a shipment and status history, and every return has a return status history and a notification.

**Returns.**

| `return_id` | Order | `type` | `reason` | Item | `restocking_fee` | Refund / exchange |
|---|---|---|---|---|---|---|
| 1 | 2 | `REFUND` | `Changed my mind` | `HPH-2-BLK` | `29.85` (15%) | refund `181.59`, `COMPLETED` |
| 2 | 5 | `EXCHANGE` | `Too small` | `DRS-1-AQU-M` → `DRS-1-AQU-L` | `0.00` | `exchange_order_id` 7 |

Both returns are `COMPLETED`.

**Events.** Each cart has a `view` and a `cart_add` per item, on the device the item was added from. Each search is followed by a `click` and a `view` of a product in the same sub category.

| *d* | Chicago time | Bucket | `term` |
|---|---|---|---|
| 45, 42 | 14:00, 19:30 | (outside 30 days) | `summer dress`, `linen dress` |
| 28, 14 | 13:10, 15:45 | afternoon | `summer dress` |
| 25, 3 | 20:15, 21:05 | evening | `wireless headphones` |
| 12 | 01:40 | night | `wireless headphones` |
| 20 | 08:30 | morning | `noise cancelling headphones` |
| 9 | 02:50 | night | `noise cancelling headphones` |
| 7 | 10:20 | morning | `ceramic vase` |
| 5 | 16:30 | afternoon | `cast iron skillet` |

**What the Sarah tasks should return**

- Task 2: 5 products. She has viewed more than 5 distinct products in the past 6 months, and she also has views older than that.
- Task 6: 9 searches in all four buckets. `wireless headphones` ×3, `summer dress` ×2, `noise cancelling headphones` ×2, `ceramic vase` ×1, `cast iron skillet` ×1.
- Task 8: orders 1–7.
- Task 9: the two returns above.
- Task 10: about 64.7 days across the six `PURCHASE` orders, or 64.8 when counting calendar days ((330 − 6) / 5). The exact value moves a little with `NOW` because the checkout times differ and daylight saving time shifts them. Leave the `EXCHANGE` order out: it is a replacement, not a purchase.

## Value lists

Status and type values come from the `ENUM`s in [`schema.sql`](../schema/mysql/schema.sql), and MySQL (strict mode) rejects any other value. MongoDB has no validator for events, so the data checks (#17) compare event `meta.type`, `meta.device`, and click `source` against these lists.

| Column | Values |
|---|---|
| `cart.status` | `ACTIVE`, `CONVERTED`, `ABANDONED` |
| `cart.last_device`, event `meta.device` | `DESKTOP`, `LAPTOP`, `TABLET`, `MOBILE` |
| `orders.order_type` | `PURCHASE`, `EXCHANGE` |
| `orders.status`, `order_status_history.status` | `PENDING`, `PAID`, `PARTIALLY_SHIPPED`, `SHIPPED`, `DELIVERED`, `CANCELLED` |
| `payment_method.type` | `CARD`, `BANK_ACCOUNT` |
| `payment.status` | `PENDING`, `APPROVED`, `DECLINED` |
| `shipment.status`, `shipment_status_history.status` | `PENDING`, `LABEL_CREATED`, `IN_TRANSIT`, `DELIVERED`, `EXCEPTION` |
| `return_request.type` | `REFUND`, `EXCHANGE` |
| `return_request.status`, `return_status_history.status` | `REQUESTED`, `APPROVED`, `IN_TRANSIT`, `RECEIVED`, `COMPLETED`, `REJECTED` |
| `refund.status` | `PENDING`, `COMPLETED`, `FAILED` |
| `notification.channel` | `EMAIL`, `PUSH`, `SMS` |
| `notification.type` | `ORDER_STATUS`, `SHIPMENT_STATUS`, `RETURN_STATUS` |
| `notification.status` | `PENDING`, `SENT`, `FAILED` |
| event `meta.type` | `view`, `search`, `click`, `cart_add`, `cart_remove`, `cart_update` |
| event `source` (click) | `search`, `category`, `recently_viewed`, `recommendation` |

### Fixed rows

These tables have the same rows at every scale.

**`category`**: two levels. Top-level categories have `parent_id` `null`; each sub category points to one of them. Products only sit in sub categories.

| `category_id` | `name` | `parent_id` |
|---|---|---|
| 1 | `fashion` | `null` |
| 2 | `electronics` | `null` |
| 3 | `home décor` (with `é`, U+00E9) | `null` |
| 4 | `kitchen` | `null` |
| 5 | `books` | `null` |
| 6, 7, 8 | `dresses`, `tops`, `outerwear` | 1 |
| 9, 10 | `headphones`, `speakers` | 2 |
| 11, 12, 13 | `vases`, `wall art`, `lighting` | 3 |
| 14, 15 | `cookware`, `utensils` | 4 |
| 16, 17 | `fiction`, `technology` | 5 |

Names are unique across both levels, so queries can filter on a name: `fashion` (a top-level category, through `parent_id`) or `headphones` (a sub category, directly).

**`return_policy`**: one row per top-level category, `return_policy_id` = `category_id`. A product's policy is its sub category's parent's.

| Category | `return_window_days` | `restocking_fee_rate` |
|---|---|---|
| fashion | 30 | `0.0000` |
| electronics | 15 | `0.1500` |
| home décor | 30 | `0.1000` |
| kitchen | 30 | `0.0000` |
| books | 14 | `0.0000` |

**`shipping_option`**

| `shipping_option_id` | `name` | `fee` | Days | `is_active` |
|---|---|---|---|---|
| 1 | `Standard` | `5.99` | 5–7 | `true` |
| 2 | `Expedited` | `12.99` | 2–3 | `true` |
| 3 | `Overnight` | `24.99` | 1 | `true` |
| 4 | `Economy` | `3.99` | 7–10 | `false` (retired, only on old orders) |

**`tax_rate`**: the 50 states and DC, one row each.

### Other values

| Column | Values |
|---|---|
| `payment_method.provider` | `stripe` |
| `payment_method.brand` | `CARD`: `VISA`, `MASTERCARD`, `AMEX`, `DISCOVER`. `BANK_ACCOUNT`: the bank's name (e.g. `Chase`), with `exp_month` / `exp_year` `null` |
| `shipment.carrier` | `UPS`, `FEDEX`, `USPS` |
| `address.country` | `US` |
| Product `attributes`, `options`, and `color_family` | Per top-level category, as in [`schema/mongo/README.md`](../schema/mongo/README.md#attributes-and-options-per-category). `size`: `XS`, `S`, `M`, `L`, `XL` |

## Rules across files

Loaders and queries can rely on these. The generator keeps them and the data checks (#17) test them.

- Orders and carts
  - A `PURCHASE` order has a `cart_id`, and that cart is `CONVERTED`. Every `CONVERTED` cart has exactly one order.
  - An `EXCHANGE` order has no cart. It is the replacement for a returned item and is free: line prices, tax, shipping fee, and total are `0.00`, and it has no payment.
  - A user has at most one `ACTIVE` cart.
- Amounts
  - `order_item.tax_amount` = `unit_price` × `quantity` × the state's rate, rounded half up to cents.
  - `orders.subtotal` = Σ `unit_price` × `quantity`, `orders.tax_amount` = Σ `order_item.tax_amount`, `total` = `subtotal` + `tax_amount` + `shipping_fee`.
  - A `PURCHASE` order has exactly one `APPROVED` payment, and its `amount` = `total`.
  - For a `REFUND` return, `restocking_fee` = Σ returned `quantity` × `unit_price` × the top-level category's `restocking_fee_rate`, and `refund.amount` = Σ returned `quantity` × (`unit_price` + per-unit tax) − `restocking_fee`, each rounded half up to cents. An `EXCHANGE` return has `restocking_fee` `0.00` and no refund.
- Returns
  - `return_item.quantity` ≤ the order item's `quantity`.
  - An `EXCHANGE` return points to its `EXCHANGE` order with `exchange_order_id`, and each `return_item` has an `exchange_variant_id`.
- Products
  - `product.category_id` is always a sub category.
  - Every `product` has one `products` document with `_id` = `product_id`, and every `product_variant` appears once in that document's `variants[]`.
  - `category` in the document is the top-level name and `subcategory` the sub category name.
  - The copies in the document (`category_id`, `name`, `base_price`, `created_at`, variant `sku` and `price`) equal the MySQL values. `base_price` = the lowest variant price.
- Events
  - `view` and `click` `product_id`s exist. A cart event's `cart_id` belongs to the same user, and its `variant_id` belongs to its `product_id`.
  - Events with the same `session_id` share one user and one device.

## Files

[`samples/`](samples/) holds a few hand-written lines per file. They form a small dataset where every foreign key resolves, so they load into MySQL as is. `tests/test_generator_contract.py` checks them against `schema.sql` and the rules above. The examples below are taken from the samples.

### MongoDB

#### `mongo/products.jsonl`

Field meanings are in [`schema/mongo/README.md`](../schema/mongo/README.md#products).

| Field | JSON | Stored as | Example |
|---|---|---|---|
| `_id` | number | Int64 | `2` |
| `category_id` | number | Int64 | `9` |
| `category` | string | string | `"electronics"` |
| `subcategory` | string | string | `"headphones"` |
| `name` | string | string | `"Aero ANC Wireless Headphones"` |
| `description` | string | string | `"Over-ear wireless headphones with active noise cancelling."` |
| `base_price` | string | Decimal128 | `"199.00"` |
| `attributes` | object | object | `{"battery_life_h": 30, "connectivity": "bluetooth", "bluetooth_version": "5.3", "weight_g": 250, "noise_cancelling": true}` |
| `variants[].variant_id` | number | Int64 | `5` |
| `variants[].sku` | string | string | `"HPH-2-NVY"` |
| `variants[].price` | string | Decimal128 | `"199.00"` |
| `variants[].color_family` | string, only with a `color` option | string | `"blue"` |
| `variants[].options` | object | object | `{"color": "navy"}` |
| `created_at` | string (UTC) | date | `"2026-01-20T15:00:00Z"` |

#### `mongo/events.jsonl`

Field meanings are in [`schema/mongo/README.md`](../schema/mongo/README.md#events). Every event has the common fields plus the fields of its type.

| Event type | Field | JSON | Stored as | Example |
|---|---|---|---|---|
| all | `ts` | string (UTC) | date | `"2026-11-26T20:42:00Z"` |
| all | `meta.user_id` | number | Int64 | `1` |
| all | `meta.type` | string | string | `"search"` |
| all | `meta.device` | string | string | `"TABLET"` |
| all | `session_id` | string | string | `"6f1c2a9e-3b7d-4e1a-9c55-0d2e8f4b7a10"` |
| `view` | `product_id` | number | Int64 | `2` |
| `view` | `duration_sec` | number | Int32 | `95` |
| `search` | `term` | string | string | `"wireless headphones"` |
| `search` | `results_count` | number | Int32 | `38` |
| `click` | `product_id` | number | Int64 | `2` |
| `click` | `source` | string | string | `"search"` |
| `click` | `position` | number | Int32 | `2` |
| `cart_add`, `cart_remove`, `cart_update` | `cart_id` | number | Int64 | `4` |
| `cart_add`, `cart_remove`, `cart_update` | `product_id` | number | Int64 | `5` |
| `cart_add`, `cart_remove`, `cart_update` | `variant_id` | number | Int64 | `10` |
| `cart_add`, `cart_remove`, `cart_update` | `quantity` | number | Int32 | `2` |

### MySQL

One table per file, in load order. Types and keys are in [`schema.sql`](../schema/mysql/schema.sql).

#### `mysql/users.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `user_id` | BIGINT | number | `1` |
| `email` | VARCHAR(255) | string | `"sarah@example.com"` |
| `name` | VARCHAR(100) | string | `"Sarah Miller"` |
| `password_hash` | VARCHAR(255) | string | `"$2b$12$KIXQJ8vY1r0m3Zp6uYbH7eQ0w3n5x8Lr2c4d6f8h0j2l4n6p8r0tq"` |
| `created_at` | DATETIME | string (UTC) | `"2025-12-05T14:20:00Z"` |

#### `mysql/address.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `address_id` | BIGINT | number | `1` |
| `user_id` | BIGINT | number | `1` |
| `recipient_name` | VARCHAR(100) | string | `"Sarah Miller"` |
| `line1` | VARCHAR(255) | string | `"5801 S Ellis Ave"` |
| `line2` | VARCHAR(255) | string or null | `"Apt 2B"` |
| `city` | VARCHAR(100) | string | `"Chicago"` |
| `state` | CHAR(2) | string | `"IL"` |
| `postal_code` | VARCHAR(10) | string | `"60637"` |
| `country` | CHAR(2) | string | `"US"` |
| `is_default` | BOOLEAN | boolean | `true` |

#### `mysql/payment_method.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `payment_method_id` | BIGINT | number | `1` |
| `user_id` | BIGINT | number | `1` |
| `type` | ENUM | string | `"CARD"` |
| `provider` | VARCHAR(50) | string | `"stripe"` |
| `provider_token` | VARCHAR(255) | string | `"pm_1QsarahVisa4242"` |
| `brand` | VARCHAR(50) | string | `"VISA"` |
| `last4` | CHAR(4) | string | `"4242"` |
| `exp_month` | TINYINT | number or null | `8` |
| `exp_year` | SMALLINT | number or null | `2029` |
| `created_at` | DATETIME | string (UTC) | `"2025-12-05T14:30:00Z"` |

#### `mysql/category.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `category_id` | BIGINT | number | `1` |
| `parent_id` | BIGINT | number or null | `1` |
| `name` | VARCHAR(100) | string | `"fashion"` |

#### `mysql/return_policy.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `return_policy_id` | BIGINT | number | `1` |
| `category_id` | BIGINT | number | `1` |
| `return_window_days` | SMALLINT | number | `30` |
| `restocking_fee_rate` | DECIMAL(5, 4) | string | `"0.0000"` |

#### `mysql/product.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `product_id` | BIGINT | number | `1` |
| `category_id` | BIGINT | number | `6` |
| `name` | VARCHAR(255) | string | `"Linen Summer Dress"` |
| `base_price` | DECIMAL(10, 2) | string | `"59.90"` |
| `created_at` | DATETIME | string (UTC) | `"2026-03-14T09:30:00Z"` |

#### `mysql/product_variant.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `variant_id` | BIGINT | number | `1` |
| `product_id` | BIGINT | number | `1` |
| `sku` | VARCHAR(64) | string | `"DRS-1-AQU-M"` |
| `price` | DECIMAL(10, 2) | string | `"59.90"` |
| `stock_qty` | INT | number | `3` |

#### `mysql/cart.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `cart_id` | BIGINT | number | `1` |
| `user_id` | BIGINT | number | `1` |
| `status` | ENUM | string | `"CONVERTED"` |
| `last_device` | ENUM | string | `"TABLET"` |
| `created_at` | DATETIME | string (UTC) | `"2026-06-14T17:40:00Z"` |
| `updated_at` | DATETIME | string (UTC) | `"2026-06-14T18:05:00Z"` |

#### `mysql/cart_item.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `cart_id` | BIGINT | number | `1` |
| `variant_id` | BIGINT | number | `4` |
| `quantity` | INT | number | `1` |
| `added_at` | DATETIME | string (UTC) | `"2026-06-14T17:41:00Z"` |

#### `mysql/shipping_option.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `shipping_option_id` | BIGINT | number | `1` |
| `name` | VARCHAR(50) | string | `"Standard"` |
| `fee` | DECIMAL(10, 2) | string | `"5.99"` |
| `min_days` | TINYINT | number | `5` |
| `max_days` | TINYINT | number | `7` |
| `is_active` | BOOLEAN | boolean | `true` |

#### `mysql/tax_rate.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `state` | CHAR(2) | string | `"CA"` |
| `rate` | DECIMAL(5, 4) | string | `"0.0725"` |

#### `mysql/orders.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `order_id` | BIGINT | number | `1` |
| `user_id` | BIGINT | number | `1` |
| `cart_id` | BIGINT | number or null | `1` |
| `address_id` | BIGINT | number | `1` |
| `shipping_option_id` | BIGINT | number | `2` |
| `order_type` | ENUM | string | `"PURCHASE"` |
| `status` | ENUM | string | `"DELIVERED"` |
| `subtotal` | DECIMAL(10, 2) | string | `"258.90"` |
| `tax_amount` | DECIMAL(10, 2) | string | `"16.18"` |
| `shipping_fee` | DECIMAL(10, 2) | string | `"12.99"` |
| `total` | DECIMAL(10, 2) | string | `"288.07"` |
| `ordered_at` | DATETIME | string (UTC) | `"2026-06-14T18:05:00Z"` |

#### `mysql/order_item.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `order_item_id` | BIGINT | number | `1` |
| `order_id` | BIGINT | number | `1` |
| `variant_id` | BIGINT | number | `4` |
| `quantity` | INT | number | `1` |
| `unit_price` | DECIMAL(10, 2) | string | `"199.00"` |
| `tax_amount` | DECIMAL(10, 2) | string | `"12.44"` |

#### `mysql/payment.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `payment_id` | BIGINT | number | `1` |
| `order_id` | BIGINT | number | `1` |
| `payment_method_id` | BIGINT | number | `1` |
| `amount` | DECIMAL(10, 2) | string | `"288.07"` |
| `status` | ENUM | string | `"APPROVED"` |
| `provider_tx_id` | VARCHAR(100) | string or null | `"pi_3Qa1sarah0001"` |
| `idempotency_key` | VARCHAR(100) | string | `"order-1-payment-1"` |
| `created_at` | DATETIME | string (UTC) | `"2026-06-14T18:05:00Z"` |
| `approved_at` | DATETIME | string (UTC) or null | `"2026-06-14T18:05:03Z"` |

#### `mysql/shipment.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `shipment_id` | BIGINT | number | `1` |
| `order_id` | BIGINT | number | `1` |
| `carrier` | VARCHAR(50) | string | `"UPS"` |
| `tracking_number` | VARCHAR(64) | string or null | `"1Z999AA10000000001"` |
| `status` | ENUM | string | `"DELIVERED"` |
| `expected_ship_date` | DATE | string | `"2026-06-15"` |
| `expected_delivery_date` | DATE | string | `"2026-06-17"` |
| `shipped_at` | DATETIME | string (UTC) or null | `"2026-06-15T15:00:00Z"` |
| `delivered_at` | DATETIME | string (UTC) or null | `"2026-06-17T19:30:00Z"` |

#### `mysql/shipment_item.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `shipment_id` | BIGINT | number | `1` |
| `order_item_id` | BIGINT | number | `1` |
| `quantity` | INT | number | `1` |

#### `mysql/order_status_history.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `id` | BIGINT | number | `1` |
| `order_id` | BIGINT | number | `1` |
| `status` | ENUM | string | `"PENDING"` |
| `changed_at` | DATETIME | string (UTC) | `"2026-06-14T18:05:00Z"` |

#### `mysql/shipment_status_history.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `id` | BIGINT | number | `1` |
| `shipment_id` | BIGINT | number | `1` |
| `status` | ENUM | string | `"PENDING"` |
| `changed_at` | DATETIME | string (UTC) | `"2026-06-14T18:05:03Z"` |

#### `mysql/return_request.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `return_id` | BIGINT | number | `1` |
| `order_id` | BIGINT | number | `1` |
| `type` | ENUM | string | `"EXCHANGE"` |
| `status` | ENUM | string | `"COMPLETED"` |
| `reason` | VARCHAR(255) | string | `"Too small"` |
| `return_shipping_option_id` | BIGINT | number or null | `1` |
| `return_tracking_number` | VARCHAR(64) | string or null | `"1Z999AA10000000101"` |
| `restocking_fee` | DECIMAL(10, 2) | string | `"0.00"` |
| `exchange_order_id` | BIGINT | number or null | `4` |
| `requested_at` | DATETIME | string (UTC) | `"2026-06-20T20:10:00Z"` |
| `completed_at` | DATETIME | string (UTC) or null | `"2026-06-28T10:00:00Z"` |

#### `mysql/return_item.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `return_item_id` | BIGINT | number | `1` |
| `return_id` | BIGINT | number | `1` |
| `order_item_id` | BIGINT | number | `2` |
| `quantity` | INT | number | `1` |
| `exchange_variant_id` | BIGINT | number or null | `2` |

#### `mysql/refund.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `refund_id` | BIGINT | number | `1` |
| `return_id` | BIGINT | number | `2` |
| `payment_id` | BIGINT | number | `2` |
| `amount` | DECIMAL(10, 2) | string | `"46.20"` |
| `status` | ENUM | string | `"COMPLETED"` |
| `provider_refund_id` | VARCHAR(100) | string or null | `"re_3Qa1sarah0001"` |
| `created_at` | DATETIME | string (UTC) | `"2026-09-18T09:00:00Z"` |
| `completed_at` | DATETIME | string (UTC) or null | `"2026-09-20T12:00:00Z"` |

#### `mysql/return_status_history.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `id` | BIGINT | number | `1` |
| `return_id` | BIGINT | number | `1` |
| `status` | ENUM | string | `"REQUESTED"` |
| `changed_at` | DATETIME | string (UTC) | `"2026-06-20T20:10:00Z"` |

#### `mysql/notification.jsonl`

| Field | MySQL type | JSON | Example |
|---|---|---|---|
| `notification_id` | BIGINT | number | `1` |
| `user_id` | BIGINT | number | `1` |
| `order_id` | BIGINT | number or null | `1` |
| `return_id` | BIGINT | number or null | `2` |
| `idempotency_key` | VARCHAR(100) | string | `"ORDER_STATUS:1:PAID:EMAIL"` |
| `channel` | ENUM | string | `"EMAIL"` |
| `type` | ENUM | string | `"ORDER_STATUS"` |
| `status` | ENUM | string | `"SENT"` |
| `created_at` | DATETIME | string (UTC) | `"2026-06-14T18:05:05Z"` |
| `sent_at` | DATETIME | string (UTC) or null | `"2026-06-14T18:05:06Z"` |
