# Design draft: DH

## 1.1 Database choice per feature

| Feature | DB type | Product | Why |
|---|---|---|---|
| User accounts + shipping addresses | Relational | MySQL | Fixed schema. Orders, carts, and addresses reference users by FK, and auth needs strong consistency |
| Category browsing + product search | Document | MongoDB | Text index for full text search, indexes on category and attributes for browsing by properties of item. Production would use a search engine (Elasticsearch), but MongoDB covers tasks |
| Product master (id, name, base price) | Relational | MySQL | Source of truth. Variants and order items reference it by FK |
| Product catalog (category-specific attributes) | Document | MongoDB | Different fields needed for each category |
| Product variants + stock (source of truth) | Relational | MySQL | Transaction and lock needed for stock |
| Size visualization (compare against household items) | Document | MongoDB | Product dimensions live in the product document, household reference items in a separate collection. Image files would sit in object storage (e.g. Amazon S3) with only the URL kept in the document |
| Real-time stock counter (display) | Key-value | Redis | Use it as cache to support high read operations with low latency. Relational DB is source of truth |
| Session (cross-device) | Key-value | Redis | Need to support high traffic, key: session id, val: serialized user info |
| Cart (active + history for conversion rate, Task 11) | Relational | MySQL | To be shared across devices. Active and past carts share the same table |
| Recently viewed | Key-value | Redis | Sorted set per user, score = view timestamp. Trim entries older than 6 months by score, read the latest 5 (Task 2). Derived from behavior events in MongoDB |
| Orders, payments, shipping (incl. tax and shipping fees) | Relational | MySQL | Consistency, Integrity matters. Need Transaction support |
| Payment methods (tokenized, PCI DSS) | Relational | MySQL | Store only the payment provider's token, card brand, and last 4 digits. Never the full card number |
| Returns / refunds / exchanges (incl. status notifications) | Relational | MySQL | Tied to order items and payments by FK. Refund amount and restocking fee must stay consistent with the original payment, so updates need transactions |
| Behavior events (views, searches, clicks, cart actions) | Document | MongoDB | Handle heavy write operations. Fields differ per event type (search term, product, cart action), so a flexible schema fits |
| Co-purchase / recommendations | Graph | Neo4j | `(:Order)-[:CONTAINS]->(:Product)` relations answer "bought together" by traversal instead of self-joins on order items |


## 1.2 ERD (rough)

Tables, key columns, PK/FK, and relationships with cardinality. Data types not needed yet.
Mermaid, dbdiagram.io screenshot, or a photo of a sketch are all fine.
Include the supporting MySQL tables left out of 1.1, e.g. category tree, shipping options, tax rates, return policy, order/return status history.

## 1.3 Varying product attributes + variants

- Approach A:
- Approach B:
- Pick and why:
- How variants and per-variant stock are stored:

## 1.6 Data flow

Boxes and arrows between MySQL / MongoDB / Redis / Neo4j (a photo is fine).
What syncs where, and how fresh each copy needs to be.

## Shared IDs

List the IDs you think must be shared across stores, and their type.

| ID | Type | Used in |
|---|---|---|
| `user_id` | | |
| `product_id` | | |

## Open questions

Anything you weren't sure about and want to discuss on 11/23.
