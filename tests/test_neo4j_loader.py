import json
from pathlib import Path

import pytest
from neo4j import Driver

from db import neo4j_test_driver
from loaders.neo4j import constraint_statements, contains_rows, load

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "generator" / "samples"

# The db tests load the samples into the throwaway ecom-neo4j-test container, never the loaded graph.

TASK12 = """
MATCH (:Category {name: 'headphones'})<-[:IN_CATEGORY]-(:Product)<-[:CONTAINS]-(o:Order {order_type: 'PURCHASE'})
WHERE o.status <> 'CANCELLED'
MATCH (o)-[:CONTAINS]->(p:Product)-[:IN_CATEGORY]->(c:Category)
WHERE c.name <> 'headphones'
RETURN p.product_id AS product_id, count(DISTINCT o) AS orders
ORDER BY orders DESC, product_id
LIMIT 3
"""


@pytest.fixture(scope="module")
def driver() -> Driver:
    return neo4j_test_driver()


def test_constraint_statements() -> None:
    statements = constraint_statements()
    assert len(statements) == 6
    assert all(s.startswith("CREATE CONSTRAINT") and "IF NOT EXISTS" in s for s in statements)


def test_contains_maps_variant_to_product() -> None:
    rows = list(contains_rows(SAMPLES))
    assert len(rows) == 7
    assert {(r["order_item_id"], r["product_id"]) for r in rows if r["order_id"] == 1} == {(1, 2), (2, 1)}


@pytest.mark.db
def test_load_samples_twice(driver: Driver) -> None:
    manifest = json.loads((SAMPLES / "manifest.json").read_text())["counts"]
    for _ in range(2):
        counts = load(driver, SAMPLES)
        assert [(n, e, a) for n, e, a in counts if e != a] == []
    actual = {n: a for n, _, a in counts}
    assert actual["Order"] == manifest["mysql/orders"]
    assert actual["CONTAINS"] == manifest["mysql/order_item"]
    assert actual["User"] == manifest["mysql/users"]
    assert actual["Category"] == manifest["mysql/category"]


@pytest.mark.db
def test_task12_on_samples(driver: Driver) -> None:
    load(driver, SAMPLES)
    records, _, _ = driver.execute_query(TASK12)
    # Headphones (product 2) are in purchase orders 1 (with the dress) and 3 (with the skillet).
    assert [r["product_id"] for r in records] == [1, 4]


@pytest.mark.db
def test_task12_leaves_out_cancelled_orders(driver: Driver) -> None:
    load(driver, SAMPLES)
    driver.execute_query("MATCH (o:Order {order_id: 3}) SET o.status = 'CANCELLED'")
    records, _, _ = driver.execute_query(TASK12)
    # Order 3 (headphones with the skillet) no longer counts, so only the dress is left.
    assert [r["product_id"] for r in records] == [1]


@pytest.mark.db
def test_ordered_at_is_datetime(driver: Driver) -> None:
    load(driver, SAMPLES)
    records, _, _ = driver.execute_query("MATCH (o:Order {order_id: 1}) RETURN o.ordered_at.year AS y, o.order_type AS t, o.status AS s")
    assert (records[0]["y"], records[0]["t"], records[0]["s"]) == (2026, "PURCHASE", "DELIVERED")
