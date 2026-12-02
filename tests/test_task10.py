import pytest

from queries import task10


def sarah_row() -> dict:
    rows = task10.run()
    if not rows or rows[0]["purchase_count"] == 0:
        pytest.skip("no data loaded")
    return rows[0]


@pytest.mark.db
def test_sarah_average_days_between_purchases() -> None:
    row = sarah_row()
    assert row["user_id"] == 1
    # Orders 1-6; the exchange order 7 is a replacement, not a purchase.
    assert row["purchase_count"] == 6
    assert float(row["avg_days_between"]) == pytest.approx(64.7, abs=0.2)


@pytest.mark.db
def test_average_equals_span_over_gaps() -> None:
    row = sarah_row()
    span_days = (row["last_purchase_at"] - row["first_purchase_at"]).total_seconds() / 86400
    assert float(row["avg_days_between"]) == pytest.approx(span_days / (row["purchase_count"] - 1), abs=0.01)
