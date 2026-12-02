"""MongoDB owns variant options (color, size), so one find there answers the task. "Available in" means the product is offered in that color or size, not that it is in stock, so MySQL is not needed."""

from queries.base import MongoFind

FASHION_BLUE_OR_LARGE = MongoFind(
    "products",
    {
        "category": "fashion",
        "$or": [
            {"variants.color_family": "blue"},
            {"variants.options.size": "L"},
        ],
    },
    projection={
        "name": 1,
        "subcategory": 1,
        "base_price": 1,
        "variants.sku": 1,
        "variants.color_family": 1,
        "variants.options": 1,
    },
    sort=[("_id", 1)],
)


def run() -> list[dict]:
    return FASHION_BLUE_OR_LARGE.run()
