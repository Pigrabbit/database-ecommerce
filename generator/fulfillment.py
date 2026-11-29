from datetime import datetime, timedelta

from generator.commerce import Commerce
from generator.config import CARRIERS, SARAH_ID, SHIPPING_OPTIONS
from generator.context import Ctx

ORDER_SAMPLE = 0.01
RETURN_SAMPLE = 0.10
RETURN_PATH = ["REQUESTED", "APPROVED", "IN_TRANSIT", "RECEIVED", "COMPLETED"]
TABLES = ["shipment", "shipment_item", "order_status_history", "shipment_status_history", "return_status_history", "notification"]


def tracking_number(carrier: str, shipment_id: int) -> str:
    if carrier == "UPS":
        return f"1Z999AA1{shipment_id:010d}"
    if carrier == "FEDEX":
        return f"77{shipment_id:010d}"
    return f"9400{shipment_id:018d}"


def build_fulfillment(ctx: Ctx, commerce: Commerce) -> dict[str, list[dict]]:
    rng = ctx.rng
    rows = {table: [] for table in TABLES}

    def history(table: str, key: str, ref: int, status: str, at: datetime) -> None:
        rows[table].append({"id": len(rows[table]) + 1, key: ref, "status": status, "changed_at": ctx.clamp(at)})

    def notify(user_id: int, order_id: int | None, return_id: int | None, kind: str, ref: int, status: str, channel: str, at: datetime) -> None:
        created_at = ctx.clamp(at + timedelta(seconds=5))
        sent = rng.random() < 0.95
        rows["notification"].append({
            "notification_id": len(rows["notification"]) + 1, "user_id": user_id, "order_id": order_id, "return_id": return_id,
            "idempotency_key": f"{kind}:{ref}:{status}:{channel}", "channel": channel, "type": kind,
            "status": "SENT" if sent else "FAILED", "created_at": created_at, "sent_at": ctx.clamp(created_at + timedelta(seconds=1)) if sent else None,
        })

    shipped = [o for o in commerce.orders if o.status in ("PARTIALLY_SHIPPED", "SHIPPED", "DELIVERED")]
    story = [o for o in shipped if o.user_id == SARAH_ID]
    eligible = [o for o in shipped if o.user_id != SARAH_ID]
    sample = sorted(story + rng.sample(eligible, min(len(eligible), max(5, round(len(commerce.orders) * ORDER_SAMPLE)))), key=lambda o: o.order_id)
    for order in sample:
        _, _, min_days, max_days, _ = SHIPPING_OPTIONS[order.shipping_option_id]
        shipment_id = len(rows["shipment"]) + 1
        carrier = rng.choice(CARRIERS)
        shipped_at = max(order.ordered_at, min(order.ordered_at + timedelta(seconds=rng.randint(12 * 3600, 36 * 3600)), ctx.now - timedelta(minutes=2)))
        delivered_at = None
        if order.status == "DELIVERED":
            delivered_at = max(shipped_at, min(shipped_at + timedelta(days=rng.randint(min_days, max_days), seconds=rng.randint(0, 36000)), ctx.now - timedelta(minutes=1)))
        expected_ship = (order.ordered_at + timedelta(days=1)).date()
        status = "DELIVERED" if delivered_at else "IN_TRANSIT"
        rows["shipment"].append({
            "shipment_id": shipment_id, "order_id": order.order_id, "carrier": carrier, "tracking_number": tracking_number(carrier, shipment_id),
            "status": status, "expected_ship_date": expected_ship, "expected_delivery_date": expected_ship + timedelta(days=max_days),
            "shipped_at": shipped_at, "delivered_at": delivered_at,
        })
        shipped = order.items[: max(1, len(order.items) // 2)] if order.status == "PARTIALLY_SHIPPED" else order.items
        for order_item_id, quantity in shipped:
            rows["shipment_item"].append({"shipment_id": shipment_id, "order_item_id": order_item_id, "quantity": quantity})

        history("order_status_history", "order_id", order.order_id, "PENDING", order.ordered_at)
        history("order_status_history", "order_id", order.order_id, "PAID", order.ordered_at + timedelta(seconds=3))
        history("order_status_history", "order_id", order.order_id, "PARTIALLY_SHIPPED" if order.status == "PARTIALLY_SHIPPED" else "SHIPPED", shipped_at)
        label_at = min(shipped_at, order.ordered_at + timedelta(seconds=rng.randint(7200, 36000)))
        history("shipment_status_history", "shipment_id", shipment_id, "PENDING", order.ordered_at + timedelta(seconds=3))
        history("shipment_status_history", "shipment_id", shipment_id, "LABEL_CREATED", label_at)
        history("shipment_status_history", "shipment_id", shipment_id, "IN_TRANSIT", shipped_at)
        if delivered_at:
            history("order_status_history", "order_id", order.order_id, "DELIVERED", delivered_at)
            history("shipment_status_history", "shipment_id", shipment_id, "DELIVERED", delivered_at)
        notify(order.user_id, order.order_id, None, "ORDER_STATUS", order.order_id, "PAID", "EMAIL", order.ordered_at + timedelta(seconds=3))
        notify(order.user_id, order.order_id, None, "SHIPMENT_STATUS", shipment_id, status, "PUSH", delivered_at or shipped_at)

    story = [r for r in commerce.returns if r.user_id == SARAH_ID]
    returns = [r for r in commerce.returns if r.user_id != SARAH_ID]
    for ret in sorted(story + rng.sample(returns, min(len(returns), max(3, round(len(returns) * RETURN_SAMPLE)))), key=lambda r: r.return_id):
        path = ["REQUESTED", "REJECTED"] if ret.status == "REJECTED" else RETURN_PATH[: RETURN_PATH.index(ret.status) + 1]
        end = ret.completed_at or ctx.now
        times = sorted(ctx.between(ret.requested_at, end) for _ in path[1:])
        times = [ret.requested_at] + times[:-1] + [end] if ret.completed_at and len(path) > 1 else [ret.requested_at] + times
        for status, at in zip(path, times):
            history("return_status_history", "return_id", ret.return_id, status, at)
        notify(ret.user_id, None, ret.return_id, "RETURN_STATUS", ret.return_id, path[-1], "EMAIL", times[-1])
    return rows
