# 1.5 Denormalization

## What we denormalized

Product name and prices belong to MySQL: `product.name`, `product.base_price`, and `product_variant.price`. Orders, carts, and returns reference those rows, and checkout reads the price there. We **copy them into each MongoDB `products` document** (REVISIONS 8):

| MongoDB field | Copied from MySQL | Rule |
|---|---|---|
| `name` | `product.name` | Same value |
| `base_price` | `product.base_price` | Always the lowest variant price, shown as "from $X" on listings |
| `variants[].price` | `product_variant.price` | Same value, Decimal128 like MySQL `DECIMAL(10,2)` |
| `category`, `subcategory` | `category.name` of the parent and of `category_id` | Names of the two category levels (REVISIONS 7, 13) |

Without the copy, the catalog document would only hold what MySQL lacks (attributes, options), and every listing would be a cross-store join done in the app: query MongoDB for matching products, then `SELECT … FROM product JOIN product_variant WHERE product_id IN (…)` in MySQL, then merge the results.

Stock is **not** copied. It changes on every order, so a copy in the document would be wrong most of the time. The stock shown on a page comes from the Redis cache (1.8).

## Why this part

Browsing, search, and the product page are the most frequent reads in the story, and each shows name and price for every product it lists. Prices change rarely, set by a merchant. The data is read on every page view but written a few times per product, which is the case where a copy pays off.

## Trade-offs

**Reads.** A listing or product page is one MongoDB query, with no second round trip to MySQL and no merge in the app. Tasks 1 and 4 read only MongoDB (7.9 ms and 12.2 ms in `perf/results.md`). The category names let them filter on `{category: "fashion"}` without looking up category IDs in MySQL first.

**Writes.** A price or name change becomes two writes: the MySQL update (source of truth), then an update of the MongoDB document, the same path that upserts a new product's variant IDs (1.6). The app has to recompute `base_price` whenever a variant price changes, because it must stay the minimum. A change of category name touches every document in that category; that is a rare admin action, run as one `updateMany`. Order writes are not affected, because nothing on an order is copied.

**Consistency.** The two stores are not updated atomically. If the app fails after the MySQL write, the document shows the old price until the retry succeeds. We keep that safe in three ways:

- MySQL is the only source for money. Checkout reads `product_variant.price` in its transaction and stores it in `order_item.unit_price`. A stale price in MongoDB can mislead a shopper for a moment, but it is never charged, and the cart can show "price changed" at checkout.
- The copies can be rebuilt from MySQL at any time.
- Our data checks (`generator/check.py`) compare every product and variant across the two stores (name, `base_price`, each variant's SKU and price) and check that `base_price` is the lowest variant price. They pass on the loaded data.

In production, change data capture on the MySQL tables would update the documents instead of the app, so a crash between the two writes could not lose an update (1.7).

**Storage.** Measured on the loaded dataset (5,500 products, 13,467 variants), with `$bsonSize` over the copied fields: about 0.72 MB of the collection's 3.6 MB of uncompressed BSON, about 20%. `$bsonSize` counts a small wrapper for each value, so the real share is a little lower. The extra cost is mostly 16 bytes of Decimal128 per variant plus the name. The same data in MySQL (`product` and `product_variant`, with indexes) takes 3.9 MB, so the copy is small next to the data it saves a join on.

## Other denormalization in the design

| Where | What | Why it is acceptable |
|---|---|---|
| MySQL `orders` | `subtotal`, `tax_amount`, `shipping_fee`, `total` stored, not summed from items | A snapshot of what was charged. `CHECK (total = subtotal + tax_amount + shipping_fee)` keeps it internally consistent (REVISIONS 1, 2, 4) |
| MySQL `order_item` | `unit_price`, `tax_amount` | A snapshot: later price changes must not change past orders, and partial refunds need tax per line |
| Redis | `stock:*`, `recent:*` | Copies for fast reads, with a TTL or rebuild path (1.8) |
| Neo4j | The whole graph | A copy of orders and products, rebuilt nightly (1.10) |

One we chose not to add: a stored view count per product for Task 5 (193 ms, the slowest task). It would make every view event also update a counter, and the task is an analytics read that can run in the background (REVISIONS 22, 24).
