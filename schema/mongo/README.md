# MongoDB schema

[`init.js`](init.js) runs on the first start of `ecom-mongo` (empty volume) and creates two collections in the `MONGO_DATABASE` database (`ecommerce`):

| Collection | Kind | Holds | Indexes created here |
|---|---|---|---|
| `products` | regular, with a `$jsonSchema` validator | Category attributes and variant options for each MySQL product, plus copies of name, category names, and prices for browsing | `_id`, text index `products_text` |
| `events` | time series (`timeField: ts`, `metaField: meta`, `granularity: hours`) | Behavior events: views, searches, clicks, cart actions | `meta_1_ts_1` (created by MongoDB for time series) |

Query indexes (e.g. on `meta.user_id`, `meta.type`, `ts`) come in #33.

Example documents: [`examples/products.json`](examples/products.json) (one per top-level category) and [`examples/events.json`](examples/events.json) (one per event type), in Extended JSON so the types are explicit. Load them into a scratch database with `mongoimport --jsonArray`.

## Types

- Shared IDs (`_id` of `products`, `category_id`, `variant_id`, `user_id`, `cart_id`, `product_id` in events) are **Int64**, issued by MySQL. pymongo writes small Python ints as int32, so wrap them with `bson.Int64`.
- Money is **Decimal128**, matching MySQL `DECIMAL(10, 2)`. Wrap with `bson.Decimal128(Decimal("59.90"))`.
- Timestamps are BSON dates in UTC.
- Values shared with MySQL keep MySQL's spelling (`device`: `DESKTOP`, `LAPTOP`, `TABLET`, `MOBILE`). Values only MongoDB uses are lowercase (`view`, `fashion`).

## `products`

One document per MySQL `product` row, `_id` = `product_id`. Stock is not here; it stays in MySQL `product_variant.stock_qty` (cached in Redis).

| Field | Type | Example | Notes |
|---|---|---|---|
| `_id` | Int64 | `1001` | MySQL `product_id` |
| `category_id` | Int64 | `6` | Copy of MySQL `product.category_id`, always a sub category |
| `category` | string | `"fashion"` | Name of the top-level category (the parent of `category_id`) |
| `subcategory` | string | `"dresses"` | Name of the sub category (`category_id`) |
| `name` | string | `"Linen Summer Dress"` | Copy of MySQL `product.name` |
| `description` | string | `"Lightweight A-line ..."` | MongoDB only. In the text index |
| `base_price` | Decimal128 | `59.90` | Copy of MySQL `product.base_price`. Always the lowest variant price, shown as "from $X" on listings |
| `attributes` | object | `{material: "linen", care: "hand wash cold"}` | Descriptive attributes, same for every variant. Keys differ per category |
| `variants[]` | array (≥ 1) | | One element per MySQL `product_variant` row |
| `variants[].variant_id` | Int64 | `5001` | MySQL `variant_id` |
| `variants[].sku` | string | `"DRS-1001-AQU-M"` | Copy of MySQL `sku` |
| `variants[].price` | Decimal128 | `59.90` | Copy of MySQL `product_variant.price` |
| `variants[].color_family` | string | `"blue"` | Only on variants with a `color` option. Base color for filtering (`aqua-blue` → `blue`) |
| `variants[].options` | object | `{color: "aqua-blue", size: "M"}` | Option axes that split the product into SKUs. `{}` for a product with no options |
| `created_at` | date | `2026-03-14T09:30:00Z` | Copy of MySQL `product.created_at` |

The validator requires every field above except `description` and `color_family`, and checks the types of IDs, prices, and dates. It does not check category names, which are rows in MySQL `category`. `category` and `subcategory` are both in the text index, so a search for "headphones" matches the sub category name.

The DB cannot check that `base_price` = min(`variants[].price`), or that copies match MySQL. The generator follows those rules and the data checks (#17) verify them.

### Attributes and options per category

Per top-level category. Units are in the key name (`_g`, `_h`, `_cm`, `_l`), so values stay numbers.

| Category | `attributes` | `options` |
|---|---|---|
| `fashion` | `material`, `care`, `fit`, `season` | `color`, `size` (`XS`, `S`, `M`, `L`, `XL`) |
| `electronics` | `battery_life_h`, `connectivity` (`bluetooth`, `wired`), `bluetooth_version`, `weight_g`, `noise_cancelling` (headphones only) | `color` |
| `home décor` | `dimensions_cm` (`{h, w, d}`), `material`, `ceramic_type` (vases only), `weight_g`, `care` | none |
| `kitchen` | `material`, `capacity_l` (cookware only), `dishwasher_safe`, `weight_g` | `diameter_cm` (cookware only) |
| `books` | `author`, `isbn`, `pages`, `language` | `format` (`paperback`, `hardcover`) |

`color_family` values: `black`, `white`, `gray`, `blue`, `red`, `green`, `yellow`, `pink`, `purple`, `brown`, `beige`. The final category list and spelling are in the generator contract (#10).

## `events`

A time-series collection: MongoDB groups events with the same `meta` into buckets by time and compresses them. `meta` holds what queries filter on and what stays the same for a user over time (`user_id`, `type`, `device`). `session_id` is a regular field. Putting it in `meta` would give each visit its own tiny bucket.

Events have no shared ID. `_id` is an ObjectId that MongoDB adds.

### Common fields

| Field | Type | Example | Notes |
|---|---|---|---|
| `ts` | date | `2026-11-20T19:42:10Z` | When the event happened (UTC). Required by the time-series collection |
| `meta.user_id` | Int64 | `42` | MySQL `user_id` |
| `meta.type` | string | `"search"` | `view`, `search`, `click`, `cart_add`, `cart_remove`, `cart_update` |
| `meta.device` | string | `"TABLET"` | `DESKTOP`, `LAPTOP`, `TABLET`, `MOBILE` (MySQL `cart.last_device` list) |
| `session_id` | string | `"6f1c2a9e-..."` | UUID v4 from the Redis session, groups one visit |

### `view`: a product page view

| Field | Type | Example | Notes |
|---|---|---|---|
| `product_id` | Int64 | `2001` | |
| `duration_sec` | Int32 | `95` | Time on the page, sent when the page is left |

### `search`

| Field | Type | Example | Notes |
|---|---|---|---|
| `term` | string | `"wireless headphones"` | Lowercase, trimmed |
| `results_count` | Int32 | `38` | |

### `click`: a click on a product link

| Field | Type | Example | Notes |
|---|---|---|---|
| `product_id` | Int64 | `2001` | |
| `source` | string | `"search"` | `search`, `category`, `recently_viewed`, `recommendation` |
| `position` | Int32 | `2` | 1-based position in the list |

### `cart_add`, `cart_remove`, `cart_update`

| Field | Type | Example | Notes |
|---|---|---|---|
| `cart_id` | Int64 | `880` | MySQL `cart_id` |
| `product_id` | Int64 | `2001` | |
| `variant_id` | Int64 | `6001` | |
| `quantity` | Int32 | `1` | `cart_add` / `cart_remove`: units added or removed. `cart_update`: the new quantity |

### Limits of a time-series collection

- No schema validator. Time-series collections in MongoDB 8.0 do not support one, so the data checks (#17) cover event shapes. MongoDB still rejects an event whose `ts` is not a date.
- Loaders clear it with `delete_many({})`, never `drop()`: dropping removes the time-series options, and the init script does not run again.
- No TTL. With `--now` in the past, a TTL could delete generated data. In production, `expireAfterSeconds` would cap retention.
