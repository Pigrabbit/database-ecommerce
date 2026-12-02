import pytest

from db import mongo_db
from queries import task04


def is_blue_or_large(variant: dict) -> bool:
    return variant.get("color_family") == "blue" or variant["options"].get("size") == "L"


@pytest.mark.db
def test_fashion_products_in_blue_or_large() -> None:
    expected = [
        doc["_id"]
        for doc in mongo_db().products.find({"category": "fashion"}).sort("_id", 1)
        if any(is_blue_or_large(variant) for variant in doc["variants"])
    ]
    assert [row["_id"] for row in task04.run()] == expected


@pytest.mark.db
def test_rows_show_why_they_match() -> None:
    for row in task04.run():
        assert row["name"]
        assert any(is_blue_or_large(variant) for variant in row["variants"])
