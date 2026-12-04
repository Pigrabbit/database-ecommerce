# 1.10 Graph model

## Questions a graph answers better than joins

A relational database answers "what is related to X" by joining tables on keys. Each hop of the relationship is another join, often a self-join on a large table, and the optimizer has to plan it before it knows how many rows each step will touch. A graph database stores each relationship as a direct pointer between two records. A query starts from a few indexed nodes and follows pointers outward, so its cost depends on **how much of the graph it touches, not how big the tables are**.

That fits questions shaped like paths:

| Question | Pattern | In SQL |
|---|---|---|
| Products bought together with headphones (Task 12) | `Category ← Product ← Order → Product` | `order_item` self-join on `order_id`, plus variant, product, and category on both sides |
| Customers who bought X also bought Y | `Product ← Order ← User → Order → Product` | Four joins through `order_item` and `orders` |
| Users similar to Sarah by shared purchases, and what they bought that she has not | `User → Order → Product ← Order ← User → Order → Product` | Two CTEs, a `GROUP BY`, and a `NOT IN` |
| How two users or categories are connected, at any depth | `shortestPath((a)-[*..6]-(b))` | Recursive CTE that is hard to write and to bound |

The last row is the clearest difference. SQL needs to know the number of hops when the query is written, unless it uses a recursive CTE. Cypher states variable depth in the pattern (`[*1..4]`).

## Our model

Neo4j holds a read-only copy of who bought what, derived entirely from MySQL. Full spec: [`schema/neo4j/README.md`](../../schema/neo4j/README.md). Constraints: [`schema/neo4j/constraints.cypher`](../../schema/neo4j/constraints.cypher).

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

**Sync:** a nightly batch `MERGE`s new categories, products, and users, then orders and items created since the last run, then the `status` of orders with new status history. "Bought together" can be up to a day stale, and the graph can be rebuilt from MySQL at any time ([`loaders/neo4j.py`](../../loaders/neo4j.py)).

## Task 12 in the graph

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

## What we measured, honestly

Measured as in Part 3 ([`perf/results.md`](../../perf/results.md)): one warm-up run, then the median of 3, on one laptop with local Docker (seed 53001, scale 1.0). The Neo4j numbers are from `python -m perf`. The MySQL query above was timed the same way, with the Part 3 indexes applied. Its plan uses none of them: every join is a primary-key, unique-key, or foreign-key lookup.

| Query | Neo4j (Cypher) | MySQL (joins) |
|---|---:|---:|
| Task 12, original Cypher (before Revision 23) | 209.8 ms | n/a |
| Task 12, current Cypher / SQL above | 65.3 ms | about 285 ms |

At our size (112k orders), **Neo4j is about 4x faster on Task 12**, though both finish well under a second. The tables fit in memory and the `(order_id, variant_id)` index covers the self-join. Task 12 is also a broad question. Headphones are 835 of 5,500 products and appear in about a third of purchase orders (36,561 of 107,799), so both stores have to read a large part of `order_item` either way. Most of Neo4j's lead came from writing the query to aggregate before expanding (209.8 → 65.3 ms), not from the storage model alone.

The graph's advantage is in how cost grows. A traversal from one user or product touches only that node's neighborhood. A join's cost grows with the tables, and it grows multiplicatively with each added hop. The graph also wins on how easy the queries are to write: patterns of any depth read as the question, and adding a hop adds one arrow instead of two joins. So we use Neo4j for the questions that are about relationships (Task 12 and recommendations), and MySQL stays the source of truth.
