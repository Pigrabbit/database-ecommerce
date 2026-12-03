"""Returns, refunds, and restocking fees are all in MySQL, the system of record for purchases, so one SQL query joins them. The refund amount and restocking fee are stored per return, so they repeat on each item of a multi-item return."""

from queries.base import Sql

SARAH_RETURNS = Sql("""
SELECT rr.return_id,
       rr.order_id,
       rr.type          AS return_type,
       rr.status        AS return_status,
       rr.reason,
       rr.requested_at,
       rr.completed_at,
       ri.return_item_id,
       p.name           AS product_name,
       pv.sku,
       ri.quantity      AS quantity_returned,
       xv.sku           AS exchange_sku,
       rr.exchange_order_id,
       xo.status        AS exchange_order_status,
       rf.status        AS refund_status,
       rf.amount        AS return_refund_amount,
       rr.restocking_fee AS return_restocking_fee
FROM return_request rr
JOIN orders o               ON o.order_id = rr.order_id
JOIN return_item ri         ON ri.return_id = rr.return_id
JOIN order_item oi          ON oi.order_item_id = ri.order_item_id
JOIN product_variant pv     ON pv.variant_id = oi.variant_id
JOIN product p              ON p.product_id = pv.product_id
LEFT JOIN product_variant xv ON xv.variant_id = ri.exchange_variant_id
LEFT JOIN refund rf         ON rf.return_id = rr.return_id
LEFT JOIN orders xo         ON xo.order_id = rr.exchange_order_id
WHERE o.user_id = 1
ORDER BY rr.requested_at DESC, rr.return_id, ri.return_item_id
""")


def run() -> list[dict]:
    return SARAH_RETURNS.run()
