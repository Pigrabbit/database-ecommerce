"""Users and orders are in MySQL, and a LEFT JOIN with GROUP BY also returns users who have never bought anything. purchase_count is the "total number of orders": PURCHASE orders that are not CANCELLED."""

from queries.base import Sql

USER_RECENCY = Sql("""
SELECT u.user_id,
       COUNT(o.order_id)                            AS purchase_count,
       MAX(o.ordered_at)                            AS last_purchase_at,
       TIMESTAMPDIFF(DAY, MAX(o.ordered_at), NOW()) AS days_since_last_purchase
FROM users u
LEFT JOIN orders o ON o.user_id = u.user_id
                  AND o.order_type = 'PURCHASE'
                  AND o.status <> 'CANCELLED'
GROUP BY u.user_id
ORDER BY u.user_id
""")


def run() -> list[dict]:
    return USER_RECENCY.run()
