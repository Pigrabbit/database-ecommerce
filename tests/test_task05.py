import pytest

from db import mongo_db
from queries import task05


@pytest.mark.db
def test_view_counts() -> None:
    rows = task05.run()
    db = mongo_db()
    assert len(rows) == db.products.count_documents({})
    assert sum(row["views"] for row in rows) == db.events.count_documents({"meta.type": "view"})
    keys = [(-row["views"], row["product_id"]) for row in rows]
    assert keys == sorted(keys)
    assert all(row["name"] for row in rows)
