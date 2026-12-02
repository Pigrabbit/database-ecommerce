"""Orders are in MySQL, the system of record for purchases, and a window function gives the gaps between Sarah's orders in one query."""

from queries.base import Sql

PURCHASE_INTERVAL = Sql("""
WITH purchases AS (
    SELECT user_id,
           ordered_at,
           LAG(ordered_at) OVER (ORDER BY ordered_at) AS prev_at
    FROM orders
    WHERE user_id = 1
      AND order_type = 'PURCHASE'
      AND status <> 'CANCELLED'
)
SELECT user_id,
       COUNT(*)                                                         AS purchase_count,
       MIN(ordered_at)                                                  AS first_purchase_at,
       MAX(ordered_at)                                                  AS last_purchase_at,
       ROUND(AVG(TIMESTAMPDIFF(SECOND, prev_at, ordered_at)) / 86400, 2) AS avg_days_between
FROM purchases
GROUP BY user_id
""")


def run() -> list[dict]:
    return PURCHASE_INTERVAL.run()
