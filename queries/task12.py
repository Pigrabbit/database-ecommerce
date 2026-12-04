"""Neo4j stores orders as nodes linked to their products, so "bought in the same order as headphones" is a two-hop traversal from the headphones category instead of a self-join on order_item."""

from queries.base import Cypher

CO_PURCHASED = Cypher("""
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
""")


def run() -> list[dict]:
    return CO_PURCHASED.run()
