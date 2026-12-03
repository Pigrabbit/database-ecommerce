import re

import pytest

from queries import task12
from queries.base import Cypher


@pytest.mark.db
def test_top_three_co_purchased() -> None:
    rows = task12.run()
    if not rows:
        pytest.skip("no data loaded")
    assert len(rows) == 3
    keys = [(-row["orders"], row["product_id"]) for row in rows]
    assert keys == sorted(keys)
    assert all(row["category"] != "headphones" and row["orders"] > 0 for row in rows)


ORIGINAL = """
MATCH (:Category {name: 'headphones'})<-[:IN_CATEGORY]-(:Product)<-[:CONTAINS]-(o:Order {order_type: 'PURCHASE'})
WHERE o.status <> 'CANCELLED'
MATCH (o)-[:CONTAINS]->(p:Product)-[:IN_CATEGORY]->(c:Category)
WHERE c.name <> 'headphones'
RETURN p.product_id AS product_id, p.name AS name, c.name AS category, count(DISTINCT o) AS orders
ORDER BY orders DESC, product_id
LIMIT 3
"""


def db_hits(plan: str) -> int:
    return int(re.search(r"Total database accesses: (\d+)", plan).group(1))


@pytest.mark.db
def test_rewrite_matches_original() -> None:
    rows = task12.run()
    if not rows:
        pytest.skip("no data loaded")
    assert rows == Cypher(ORIGINAL).run()


@pytest.mark.db
def test_fewer_db_hits() -> None:
    if not task12.run():
        pytest.skip("no data loaded")
    assert db_hits(task12.CO_PURCHASED.explain()) < db_hits(Cypher(ORIGINAL).explain())
