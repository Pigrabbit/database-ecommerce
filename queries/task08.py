"""Orders, payments, and shipping options are in MySQL, the system of record for purchases, so the joins give one row per order with its items as JSON. Exchange orders have no payment, so payment is a LEFT JOIN on the approved one."""

import json
from decimal import Decimal

from queries.base import Sql

SARAH_ORDERS = Sql("""
SELECT o.order_id,
       o.order_type,
       o.status,
       o.ordered_at,
       o.total,
       pm.type  AS payment_type,
       pm.brand AS payment_brand,
       pm.last4 AS payment_last4,
       so.name  AS shipping_option,
       (SELECT JSON_ARRAYAGG(JSON_OBJECT('order_item_id', oi.order_item_id,
                                         'sku',           pv.sku,
                                         'product',       p.name,
                                         'quantity',      oi.quantity,
                                         'unit_price',    oi.unit_price))
        FROM order_item oi
        JOIN product_variant pv ON pv.variant_id = oi.variant_id
        JOIN product p          ON p.product_id = pv.product_id
        WHERE oi.order_id = o.order_id) AS items
FROM orders o
JOIN shipping_option so     ON so.shipping_option_id = o.shipping_option_id
LEFT JOIN payment pay       ON pay.order_id = o.order_id AND pay.status = 'APPROVED'
LEFT JOIN payment_method pm ON pm.payment_method_id = pay.payment_method_id
WHERE o.user_id = 1
ORDER BY o.order_id
""")


def run() -> list[dict]:
    rows: list[dict] = SARAH_ORDERS.run()
    for row in rows:
        items: list[dict] = json.loads(row["items"], parse_float=Decimal)
        row["items"] = sorted(items, key=lambda item: item["order_item_id"])
    return rows
