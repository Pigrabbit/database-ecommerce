# 1.1 Choosing a database for each feature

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

## What we did not split out

- **Prices** stay in MySQL as the source of truth. MongoDB keeps a copy for display only (1.5), and checkout reads the MySQL price.
- **Stock** is never copied to MongoDB or Neo4j. It changes on every order, so the only copy is the Redis display cache, which has a short TTL.
- **The cart** is not in Redis, although sessions are. A cart must outlive sessions and devices and turns into an order in a MySQL transaction (1.4).
