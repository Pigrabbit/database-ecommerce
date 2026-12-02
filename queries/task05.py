"""View events are in MongoDB, so the count is one aggregation there. Products with no views come in through $unionWith with 0, so every product page is listed."""

from queries.base import MongoAggregate

VIEW_COUNTS = MongoAggregate(
    "events",
    [
        {"$match": {"meta.type": "view"}},
        {"$group": {"_id": "$product_id", "views": {"$sum": 1}}},
        {"$unionWith": {"coll": "products", "pipeline": [{"$project": {"_id": 1, "name": 1, "views": {"$literal": 0}}}]}},
        {"$group": {"_id": "$_id", "views": {"$sum": "$views"}, "name": {"$max": "$name"}}},
        {"$sort": {"views": -1, "_id": 1}},
        {"$project": {"_id": 0, "product_id": "$_id", "name": 1, "views": 1}},
    ],
)


def run() -> list[dict]:
    return VIEW_COUNTS.run()
