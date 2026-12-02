import sys
import time
from collections.abc import Iterable
from itertools import batched
from pathlib import Path

from neo4j import Driver

from db import neo4j_driver
from loaders.common import BATCH_SIZE, parse_args, read_jsonl, report

# The graph model is specified in schema/neo4j/README.md.
CONSTRAINTS = Path(__file__).resolve().parent.parent / "schema" / "neo4j" / "constraints.cypher"

CLEAR = "MATCH (n) CALL (n) { DETACH DELETE n } IN TRANSACTIONS OF 10000 ROWS"

CATEGORIES = "UNWIND $rows AS row MERGE (c:Category {category_id: row.category_id}) SET c.name = row.name"
SUBCATEGORY_OF = """
UNWIND $rows AS row
MATCH (c:Category {category_id: row.category_id}), (parent:Category {category_id: row.parent_id})
MERGE (c)-[:SUBCATEGORY_OF]->(parent)
"""
PRODUCTS = """
UNWIND $rows AS row
MATCH (c:Category {category_id: row.category_id})
MERGE (p:Product {product_id: row.product_id}) SET p.name = row.name
MERGE (p)-[:IN_CATEGORY]->(c)
"""
USERS = "UNWIND $rows AS row MERGE (u:User {user_id: row.user_id}) SET u.name = row.name"
ORDERS = """
UNWIND $rows AS row
MATCH (u:User {user_id: row.user_id})
MERGE (o:Order {order_id: row.order_id}) SET o.ordered_at = datetime(row.ordered_at), o.order_type = row.order_type, o.status = row.status
MERGE (u)-[:PLACED]->(o)
"""
CONTAINS = """
UNWIND $rows AS row
MATCH (o:Order {order_id: row.order_id}), (p:Product {product_id: row.product_id})
MERGE (o)-[r:CONTAINS {order_item_id: row.order_item_id}]->(p)
SET r.variant_id = row.variant_id, r.quantity = row.quantity
"""

LABELS = ("User", "Order", "Product", "Category")
RELATIONSHIPS = ("PLACED", "CONTAINS", "IN_CATEGORY", "SUBCATEGORY_OF")
NODE_COUNT ="MATCH (n:{label}) RETURN count(n) AS n"
REL_COUNT = "MATCH ()-[r:{type}]->() RETURN count(r) AS n"


def constraint_statements() -> list[str]:
    lines = [line for line in CONSTRAINTS.read_text().splitlines() if not line.lstrip().startswith("//")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]


def clear(driver: Driver) -> None:
    # CALL ... IN TRANSACTIONS needs an auto-commit transaction, which session.run gives.
    with driver.session() as session:
        session.run(CLEAR).consume()


def write(driver: Driver, query: str, rows: Iterable[dict]) -> int:
    count = 0
    for batch in batched(rows, BATCH_SIZE):
        driver.execute_query(query, rows=list(batch))
        count += len(batch)
    return count


def contains_rows(root: Path) -> Iterable[dict]:
    product_of = {v["variant_id"]: v["product_id"] for v in read_jsonl(root / "mysql" / "product_variant.jsonl")}
    for item in read_jsonl(root / "mysql" / "order_item.jsonl"):
        yield {**item, "product_id": product_of[item["variant_id"]]}


def load(driver: Driver, root: Path) -> list[tuple[str, int, int]]:
    mysql = root / "mysql"
    clear(driver)
    for statement in constraint_statements():
        driver.execute_query(statement)

    categories = list(read_jsonl(mysql / "category.jsonl"))
    expected = {
        "Category": write(driver, CATEGORIES, categories),
        "SUBCATEGORY_OF": write(driver, SUBCATEGORY_OF, (c for c in categories if c["parent_id"] is not None)),
    }
    expected["Product"] = expected["IN_CATEGORY"] = write(driver, PRODUCTS, read_jsonl(mysql / "product.jsonl"))
    expected["User"] = write(driver, USERS, read_jsonl(mysql / "users.jsonl"))
    expected["Order"] = expected["PLACED"] = write(driver, ORDERS, read_jsonl(mysql / "orders.jsonl"))
    expected["CONTAINS"] = write(driver, CONTAINS, contains_rows(root))

    queries = {label: NODE_COUNT.format(label=label) for label in LABELS} | {t: REL_COUNT.format(type=t) for t in RELATIONSHIPS}
    return [(name, expected[name], driver.execute_query(query)[0][0]["n"]) for name, query in queries.items()]


def main() -> int:
    args = parse_args("neo4j")
    started = time.perf_counter()
    counts = load(neo4j_driver(), args.data)
    return report(counts, time.perf_counter() - started)


if __name__ == "__main__":
    sys.exit(main())
