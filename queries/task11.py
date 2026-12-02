"""Carts are in MySQL so every device shares one cart, and cart.status already records whether a cart became an order. One scan of the carts created in the past 30 days gives the answer; still-active carts count as not converted."""

from queries.base import Sql

UNCONVERTED_CARTS = Sql("""
SELECT COUNT(*)                                                              AS carts_created,
       COUNT(CASE WHEN status = 'CONVERTED' THEN 1 END)                      AS converted,
       COUNT(CASE WHEN status = 'ABANDONED' THEN 1 END)                      AS abandoned,
       COUNT(CASE WHEN status = 'ACTIVE' THEN 1 END)                         AS active,
       COUNT(CASE WHEN status <> 'CONVERTED' THEN 1 END)                     AS never_converted,
       ROUND(100 * COUNT(CASE WHEN status <> 'CONVERTED' THEN 1 END) / NULLIF(COUNT(*), 0), 2) AS pct_never_converted
FROM cart
WHERE created_at >= NOW() - INTERVAL 30 DAY
""")


def run() -> list[dict]:
    return UNCONVERTED_CARTS.run()
