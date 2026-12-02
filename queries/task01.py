"""MongoDB holds the category-specific attributes and variant options (size, color) in one product document, so one find answers the task with no joins."""

from queries.base import MongoFind

FASHION = MongoFind(
    "products",
    {"category": "fashion"},
    projection={"name": 1, "subcategory": 1, "attributes": 1, "variants.variant_id": 1, "variants.sku": 1, "variants.options": 1},
    sort=[("_id", 1)],
)


def run() -> list[dict]:
    return [
        {
            "product_id": doc["_id"],
            "name": doc["name"],
            "subcategory": doc["subcategory"],
            "attributes": doc["attributes"],
            "variants": doc["variants"],
        }
        for doc in FASHION.run()
    ]
