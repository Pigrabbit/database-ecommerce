from decimal import Decimal

import pytest

from queries import task09


def sarah_returns() -> dict[int, dict]:
    rows = task09.run()
    if not rows:
        pytest.skip("no data loaded")
    return {row["return_id"]: row for row in rows}


@pytest.mark.db
def test_sarah_returned_items() -> None:
    rows = sarah_returns()
    assert sorted((row["return_id"], row["order_id"], row["return_item_id"], row["sku"]) for row in rows.values()) == [
        (1, 2, 1, "HPH-2-BLK"),
        (2, 5, 2, "DRS-1-AQU-M"),
    ]
    assert all(row["return_status"] == "COMPLETED" for row in rows.values())


@pytest.mark.db
def test_sarah_refund() -> None:
    refund = sarah_returns()[1]
    assert (refund["return_type"], refund["refund_status"]) == ("REFUND", "COMPLETED")
    # 15% electronics restocking fee on 199.00; refund = 199.00 + 12.44 tax - 29.85.
    assert (refund["return_refund_amount"], refund["return_restocking_fee"]) == (Decimal("181.59"), Decimal("29.85"))
    assert (refund["exchange_order_id"], refund["exchange_order_status"]) == (None, None)


@pytest.mark.db
def test_sarah_exchange() -> None:
    exchange = sarah_returns()[2]
    assert exchange["return_type"] == "EXCHANGE"
    # No refund at all, which is not the same as a refund of 0.00.
    assert (exchange["refund_status"], exchange["return_refund_amount"]) == (None, None)
    assert exchange["return_restocking_fee"] == Decimal("0.00")
    assert (exchange["exchange_order_id"], exchange["exchange_order_status"], exchange["exchange_sku"]) == (7, "DELIVERED", "DRS-1-AQU-L")
