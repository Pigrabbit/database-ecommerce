import pytest

from queries import task01


@pytest.mark.db
def test_fashion_products_with_attributes() -> None:
    rows = task01.run()
    if not rows:
        pytest.skip("no data loaded")
    ids = [row["product_id"] for row in rows]
    assert ids == sorted(ids) and len(set(ids)) == len(ids)
    assert rows[0]["product_id"] == 1 and rows[0]["name"] == "Linen Summer Dress"
    for row in rows:
        assert {"material", "care", "fit", "season"} <= set(row["attributes"])
        assert row["variants"]
        assert all({"color", "size"} <= set(v["options"]) for v in row["variants"])
