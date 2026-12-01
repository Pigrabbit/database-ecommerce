"""Search events are in the MongoDB events time series, so one aggregation filters, buckets, and counts them there. Hours are America/Chicago local time; events are stored in UTC."""

from queries.base import MongoAggregate


def searches_between(start: int, end: int) -> dict:
    return {"$sum": {"$cond": [{"$and": [{"$gte": ["$hour", start]}, {"$lt": ["$hour", end]}]}, 1, 0]}}


SEARCH_TERMS = MongoAggregate(
    "events",
    [
        {
            "$match": {
                "meta.user_id": 1,
                "meta.type": "search",
                "$expr": {"$gte": ["$ts", {"$dateSubtract": {"startDate": "$$NOW", "unit": "day", "amount": 30}}]},
            }
        },
        {"$set": {"hour": {"$hour": {"date": "$ts", "timezone": "America/Chicago"}}}},
        {
            "$group": {
                "_id": "$term",
                "frequency": {"$sum": 1},
                "night": searches_between(0, 6),
                "morning": searches_between(6, 12),
                "afternoon": searches_between(12, 18),
                "evening": searches_between(18, 24),
            }
        },
        {"$sort": {"frequency": -1, "_id": 1}},
        {
            "$replaceWith": {
                "term": "$_id",
                "frequency": "$frequency",
                "night": "$night",
                "morning": "$morning",
                "afternoon": "$afternoon",
                "evening": "$evening",
            }
        },
    ],
)


def run() -> list[dict]:
    return SEARCH_TERMS.run()
