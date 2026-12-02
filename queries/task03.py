"""MySQL owns stock, so the low-stock filter runs there. Variant options (size, color) live only in MongoDB."""

from queries.base import MongoFind, Sql

LOW_STOCK_SQL = Sql("""
SELECT v.variant_id, v.product_id, p.name, v.sku, v.stock_qty
FROM product_variant v
JOIN product p ON p.product_id = v.product_id
WHERE v.stock_qty < 5
ORDER BY v.stock_qty, v.variant_id
""")


def run() -> list[dict]:
    rows = LOW_STOCK_SQL.run()
    product_ids = sorted({row["product_id"] for row in rows})
    docs = MongoFind(
        "products",
        {"_id": {"$in": product_ids}},
        {"variants.variant_id": 1, "variants.options": 1},
    ).run()
    options = {v["variant_id"]: v["options"] for doc in docs for v in doc["variants"]}
    return [{**row, "options": options.get(row["variant_id"])} for row in rows]
