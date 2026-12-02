"""Carts are in MySQL so every device sees the same cart, and prices come from product_variant there, so one join gives device, item count, and total."""

from queries.base import Sql

ACTIVE_CARTS = Sql("""
SELECT c.cart_id,
       c.user_id,
       c.last_device,
       COUNT(ci.variant_id)                            AS line_count,
       CAST(COALESCE(SUM(ci.quantity), 0) AS UNSIGNED) AS item_count,
       COALESCE(SUM(ci.quantity * pv.price), 0.00)     AS total,
       c.updated_at
FROM cart c
LEFT JOIN cart_item ci       ON ci.cart_id = c.cart_id
LEFT JOIN product_variant pv ON pv.variant_id = ci.variant_id
WHERE c.status = 'ACTIVE'
GROUP BY c.cart_id, c.user_id, c.last_device, c.updated_at
ORDER BY c.cart_id
""")


def run() -> list[dict]:
    return ACTIVE_CARTS.run()
