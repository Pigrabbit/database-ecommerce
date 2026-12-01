import pytest

from queries import task12


@pytest.mark.db
def test_top_three_co_purchased() -> None:
    rows = task12.run()
    if not rows:
        pytest.skip("no data loaded")
    assert len(rows) == 3
    keys = [(-row["orders"], row["product_id"]) for row in rows]
    assert keys == sorted(keys)
    assert all(row["category"] != "headphones" and row["orders"] > 0 for row in rows)
