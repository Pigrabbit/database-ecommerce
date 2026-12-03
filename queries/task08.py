"""Orders, items, payments, and shipping options are all in MySQL, the system of record for purchases, so one SQL query joins them."""

from queries.base import Sql

SARAH_ORDERS = Sql("""
WITH latest_payment AS (
    SELECT order_id,
           payment_method_id,
           status,
           ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY created_at DESC, payment_id DESC) AS rn
    FROM payment
    WHERE order_id IN (SELECT order_id FROM orders WHERE user_id = 1)
)
SELECT o.order_id,
       o.order_type,
       o.status        AS order_status,
       o.ordered_at,
       o.total         AS order_total,
       oi.order_item_id,
       p.product_id,
       p.name          AS product_name,
       pv.variant_id,
       pv.sku,
       oi.quantity,
       oi.unit_price,
       pm.type         AS payment_type,
       pm.brand        AS payment_brand,
       pm.last4        AS payment_last4,
       lp.status       AS payment_status,
       so.name         AS shipping_option
FROM orders o
JOIN order_item oi       ON oi.order_id = o.order_id
JOIN product_variant pv  ON pv.variant_id = oi.variant_id
JOIN product p           ON p.product_id = pv.product_id
JOIN shipping_option so  ON so.shipping_option_id = o.shipping_option_id
LEFT JOIN latest_payment lp ON lp.order_id = o.order_id AND lp.rn = 1
LEFT JOIN payment_method pm ON pm.payment_method_id = lp.payment_method_id
WHERE o.user_id = 1
ORDER BY o.ordered_at DESC, o.order_id, oi.order_item_id
""")


def run() -> list[dict]:
    return SARAH_ORDERS.run()
