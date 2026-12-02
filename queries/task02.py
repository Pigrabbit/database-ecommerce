"""Redis keeps each user's recently viewed products in a sorted set scored by view time, so the last five in six months is one range read. Names come from MongoDB."""

from datetime import UTC, datetime

from queries.base import MongoFind, RedisCommands

SIX_MONTHS_S = 180 * 86400  # schema/redis/README.md: "past six months" = 180 days
NOW = RedisCommands(["TIME"])


def run() -> list[dict]:
    now = int(NOW.run()[0][0])
    recent = RedisCommands([f"ZRANGE recent:1 +inf ({now - SIX_MONTHS_S} BYSCORE REV LIMIT 0 5 WITHSCORES"]).run()[0]
    viewed = [(int(member), int(score)) for member, score in recent]  # redis-py returns [member, score] pairs
    docs = MongoFind("products", {"_id": {"$in": [pid for pid, _ in viewed]}}, {"name": 1}).run()
    names = {doc["_id"]: doc["name"] for doc in docs}
    return [{"product_id": pid, "name": names.get(pid), "viewed_at": datetime.fromtimestamp(ts, UTC)} for pid, ts in viewed]
