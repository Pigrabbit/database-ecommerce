import sys
import time
from collections.abc import Callable
from datetime import datetime
from itertools import batched
from pathlib import Path

from bson import Decimal128, Int64
from pymongo.collection import Collection
from pymongo.database import Database

from db import mongo_db
from loaders.common import BATCH_SIZE, parse_args, read_jsonl, report

EVENT_IDS = ("product_id", "variant_id", "cart_id")
REQUIRED_OPTIONS = {"products": "validator", "events": "timeseries"}


def to_product(doc: dict) -> dict:
    return {
        **doc,
        "_id": Int64(doc["_id"]),
        "category_id": Int64(doc["category_id"]),
        "base_price": Decimal128(doc["base_price"]),
        "variants": [{**v, "variant_id": Int64(v["variant_id"]), "price": Decimal128(v["price"])} for v in doc["variants"]],
        "created_at": datetime.fromisoformat(doc["created_at"]),
    }


def to_event(doc: dict) -> dict:
    return {
        **doc,
        **{key: Int64(doc[key]) for key in EVENT_IDS if key in doc},
        "ts": datetime.fromisoformat(doc["ts"]),
        "meta": {**doc["meta"], "user_id": Int64(doc["meta"]["user_id"])},
    }


CONVERTERS: dict[str, Callable[[dict], dict]] = {"products": to_product, "events": to_event}


def check_schema(db: Database) -> None:
    # Inserting into a missing collection would silently create a plain one.
    for name, option in REQUIRED_OPTIONS.items():
        if option not in db[name].options():
            sys.exit(f"{db.name}.{name} has no {option}: run schema/mongo/init.js first (see README)")


def load_collection(collection: Collection, path: Path) -> int:
    convert = CONVERTERS[collection.name]
    count = 0
    for batch in batched(read_jsonl(path), BATCH_SIZE):
        collection.insert_many([convert(doc) for doc in batch])
        count += len(batch)
    return count


def load(db: Database, root: Path) -> list[tuple[str, int, int]]:
    check_schema(db)
    for name in CONVERTERS:
        db[name].delete_many({})
    loaded = [(name, load_collection(db[name], root / "mongo" / f"{name}.jsonl")) for name in CONVERTERS]
    return [(name, expected, db[name].count_documents({})) for name, expected in loaded]


def main() -> int:
    args = parse_args("mongo")
    started = time.perf_counter()
    counts = load(mongo_db(), args.data)
    return report(counts, time.perf_counter() - started)


if __name__ == "__main__":
    sys.exit(main())
