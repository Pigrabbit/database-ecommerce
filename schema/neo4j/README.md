# Neo4j graph model

Neo4j holds a read-only copy of who bought what, for "bought together" questions (Task 12, Part 1.10). Everything in it is derived from MySQL. Nothing is written here first.

[`constraints.cypher`](constraints.cypher) creates the uniqueness constraints. Run it before loading.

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

## Nodes

IDs are the shared IDs from the generator, stored as integers, so `Product {product_id: 2}` is MySQL `product` 2 and MongoDB `products._id` 2.

| Label | Properties | From | Unique |
|---|---|---|---|
| `User` | `user_id`, `name` | `users` | `user_id` |
| `Order` | `order_id`, `ordered_at` (datetime, UTC), `order_type` (`PURCHASE`, `EXCHANGE`), `status` (MySQL `orders.status`) | `orders` | `order_id` |
| `Product` | `product_id`, `name` | `product` | `product_id` |
| `Category` | `category_id`, `name` | `category` (both levels) | `category_id`, `name` |

Prices, stock, and attributes are left out. The graph only answers who bought what together, and every extra property would be one more thing to keep in sync. `status` is the one exception: a cancelled order was never bought, so co-purchase queries need to leave it out.

## Relationships

| Pattern | Properties | From |
|---|---|---|
| `(:User)-[:PLACED]->(:Order)` | | `orders.user_id` |
| `(:Order)-[:CONTAINS]->(:Product)` | `order_item_id`, `variant_id`, `quantity` | `order_item`, with `variant_id` → `product_id` through `product_variant` |
| `(:Product)-[:IN_CATEGORY]->(:Category)` | | `product.category_id` (always a sub category) |
| `(:Category)-[:SUBCATEGORY_OF]->(:Category)` | | `category.parent_id` |

- **One `CONTAINS` per order item**, unique on `order_item_id`. An order with a black and a white pair of the same headphones has two `CONTAINS` edges to one `Product`. That keeps the `CONTAINS` count equal to MySQL `order_item` (a check in #16), and keeps `variant_id` and `quantity` for questions like "how many units". Co-purchase queries count `DISTINCT` orders, so the two edges do not count twice.
- **Exchange orders are kept**, with `order_type` on the node, so the `Order` count equals MySQL `orders`. They are replacements, not purchases, so co-purchase queries filter `order_type = 'PURCHASE'`.
- **Cancelled orders are kept**, with `status` on the node, for the same reason. Co-purchase queries filter `status <> 'CANCELLED'`.
- **Edges point the way they read** ("user placed order", "order contains product"). Cypher can traverse either way at the same cost.

## Open Question 3: `User` and `Category` nodes

The design draft asked whether to keep only `Order` and `Product`. We keep all four.

- `Category` nodes: Task 12 starts from "products in the headphones category". As a node with a unique `name`, that start point is one index lookup, and `SUBCATEGORY_OF` lets the same pattern work for a top-level category such as `electronics`. A `category` string on every `Product` would work for Task 12 but repeat the name on thousands of nodes.
- `User` nodes: about 10k extra nodes and one `PLACED` edge per order. They allow "customers who bought X also bought Y" and "users with similar purchases", the multi-hop questions that Part 1.10 is about.

## Task 12: top 3 co-purchased with headphones

```cypher
MATCH (:Category {name: 'headphones'})<-[:IN_CATEGORY]-(:Product)<-[:CONTAINS]-(o:Order {order_type: 'PURCHASE'})
WHERE o.status <> 'CANCELLED'
MATCH (o)-[:CONTAINS]->(p:Product)-[:IN_CATEGORY]->(c:Category)
WHERE c.name <> 'headphones'
RETURN p.product_id AS product_id, p.name AS name, count(DISTINCT o) AS orders
ORDER BY orders DESC, product_id
LIMIT 3;
```

1. Find the `headphones` category through the `category_name` index.
2. Walk to its products, then to the purchase orders that contain them, leaving out cancelled orders.
3. From each of those orders, walk to every other product in it, leaving out other headphones (the question is what is bought *with* headphones).
4. Count orders per product, highest first. `product_id` breaks ties so the output is the same every run.

The query only touches orders that contain headphones and their items, not the whole `order_item` table.

## Why a graph instead of joins (notes for 1.10)

In MySQL, Task 12 is a self-join: `order_item` joined to itself on `order_id`, plus `product_variant`, `product`, and `category` on both sides. The join size grows with items per order squared, and each hop of "customers who bought this also bought…" adds two more joins. In Neo4j each hop is following stored pointers from the nodes already found, so cost depends on the part of the graph the query touches, not on table size. Questions a graph answers well here:

- Products bought together with X (Task 12).
- Customers who bought X also bought Y: `Product ← Order ← User → Order → Product`.
- Users similar to Sarah by shared purchases, for recommendations.
- Paths of any length, such as categories connected through shared customers.

## Keeping it in sync

From the design draft (1.6): a nightly batch reads from MySQL what changed since the last run and `MERGE`s it in, in this order:

1. `Category`, `Product` (`product.created_at`), and `User` (`users.created_at`) rows created since the last run, whether or not an order refers to them yet, so every product is in the graph as in MySQL and MongoDB.
2. Orders and order items created since the last run, with `PLACED` and `CONTAINS`.
3. `status` of orders with an `order_status_history` row since the last run, so an order cancelled after it was loaded drops out of co-purchase results.

"Bought together" is fine up to a day stale, and the graph can be rebuilt from MySQL at any time.

## Loading (#16)

1. Clear the graph: `MATCH (n) CALL (n) { DETACH DELETE n } IN TRANSACTIONS OF 10000 ROWS`.
2. Run `constraints.cypher`.
3. Load in this order, each as `UNWIND $rows AS row MERGE ...` in batches of about 5k rows:
   1. `Category` nodes, then `SUBCATEGORY_OF` from `parent_id`
   2. `Product` nodes with `IN_CATEGORY`
   3. `User` nodes
   4. `Order` nodes (with `order_type` and `status`) and `PLACED`
   5. `CONTAINS`, `MERGE`d on `order_item_id`, with `variant_id` mapped to `product_id` in Python from `product_variant.jsonl`
4. Print node and relationship counts. `Order` must equal MySQL `orders`, and `CONTAINS` must equal `order_item`.
