import pytest

from queries import task03
from queries.base import MongoFind, Sql


def low_stock_row(variant_id: int, product_id: int) -> dict:
    return {
        "variant_id": variant_id,
        "product_id": product_id,
        "name": "n",
        "sku": f"S-{variant_id}",
        "stock_qty": 1,
    }


def test_options_join_on_variant_id(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [low_stock_row(30, 3), low_stock_row(12, 1), low_stock_row(11, 1)]
    docs = [
        {
            "_id": 1,
            "variants": [
                {"variant_id": 10, "options": {"size": "S"}},
                {"variant_id": 11, "options": {"size": "M"}},
                {"variant_id": 12, "options": {"size": "L"}},
            ],
        }
    ]
    finds: list[MongoFind] = []

    def find(query: MongoFind) -> list[dict]:
        finds.append(query)
        return docs

    monkeypatch.setattr(Sql, "run", lambda self: rows)
    monkeypatch.setattr(MongoFind, "run", find)

    assert task03.run() == [
        {**rows[0], "options": None},
        {**rows[1], "options": {"size": "L"}},
        {**rows[2], "options": {"size": "M"}},
    ]
    assert [(q.collection, q.filter) for q in finds] == [
        ("products", {"_id": {"$in": [1, 3]}})
    ]


@pytest.mark.db
def test_low_stock_variants() -> None:
    rows = task03.run()
    assert all(row["stock_qty"] < 5 for row in rows)
    assert all(isinstance(row["options"], dict) for row in rows)
    keys = [(row["stock_qty"], row["variant_id"]) for row in rows]
    assert keys == sorted(keys)
    assert len({row["variant_id"] for row in rows}) == len(rows)
