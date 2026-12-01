"""Check that the loaded dataset meets the project spec: python -m generator.check.

Each check prints PASS or FAIL with what it saw. Time windows are measured from NOW in the
generator's manifest.json, so the result does not drift as the data ages.
"""

import argparse
import json
import random
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from db import mongo_db, mysql_conn, neo4j_driver, redis_client

MIN_VOLUMES = {"users": 10_000, "product": 5_000, "orders": 100_000}
MIN_EVENTS = 500_000
SAMPLE_SIZE = 200
# Planned dates, not events: an order shipped yesterday is expected to arrive after NOW.
FORECAST_COLUMNS = {"expected_ship_date", "expected_delivery_date"}
FORECAST_DAYS = 30
CHICAGO_BUCKETS = {"night": range(0, 6), "morning": range(6, 12), "afternoon": range(12, 18), "evening": range(18, 24)}

Check = Callable[[], tuple[bool, str]]


def sql(query: str, *args: object) -> list[dict]:
    with mysql_conn() as conn, conn.cursor() as cur:
        cur.execute(query, args)
        return list(cur.fetchall())


def sql_one(query: str, *args: object) -> object:
    return next(iter(sql(query, *args)[0].values()))


class Checks:
    def __init__(self, now: datetime, sarah: int) -> None:
        self.now = now
        self.start = now - timedelta(days=365)
        self.sarah = sarah

    # Volumes

    def volumes(self) -> tuple[bool, str]:
        counts = {table: sql_one(f"SELECT COUNT(*) FROM {table}") for table in MIN_VOLUMES}
        counts["events"] = mongo_db().events.estimated_document_count()
        minimum = MIN_VOLUMES | {"events": MIN_EVENTS}
        return all(counts[k] >= minimum[k] for k in minimum), ", ".join(f"{k} {v:,} (≥ {minimum[k]:,})" for k, v in counts.items())

    # Time window

    def mysql_timestamps(self) -> tuple[bool, str]:
        columns = sql(
            "SELECT table_name AS t, column_name AS c, data_type AS d FROM information_schema.columns "
            "WHERE table_schema = DATABASE() AND data_type IN ('datetime', 'date') ORDER BY table_name, column_name"
        )
        bad = []
        for col in columns:
            lo, hi = sql(f"SELECT MIN({col['c']}) AS lo, MAX({col['c']}) AS hi FROM {col['t']}")[0].values()
            if lo is None:
                continue
            if col["d"] == "datetime":  # MySQL DATETIME is naive UTC
                start, end, lo, hi = self.start, self.now, lo.replace(tzinfo=UTC), hi.replace(tzinfo=UTC)
            else:
                start, end = self.start.date(), self.now.date()
            if col["c"] in FORECAST_COLUMNS:
                end += timedelta(days=FORECAST_DAYS)
            if lo < start or hi > end:
                bad.append(f"{col['t']}.{col['c']} {lo}..{hi}")
        return not bad, f"{len(columns)} columns in [{self.start:%Y-%m-%d}, {self.now:%Y-%m-%d}] ({', '.join(sorted(FORECAST_COLUMNS))} up to +{FORECAST_DAYS} days)" if not bad else "; ".join(bad)

    def mongo_timestamps(self) -> tuple[bool, str]:
        bad = []
        for collection, field in (("events", "ts"), ("products", "created_at")):
            [r] = mongo_db()[collection].aggregate([{"$group": {"_id": None, "lo": {"$min": f"${field}"}, "hi": {"$max": f"${field}"}}}])
            lo, hi = r["lo"].replace(tzinfo=UTC), r["hi"].replace(tzinfo=UTC)
            if lo < self.start or hi > self.now:
                bad.append(f"{collection}.{field} {lo}..{hi}")
        return not bad, "events.ts, products.created_at in window" if not bad else "; ".join(bad)

    def other_timestamps(self) -> tuple[bool, str]:
        records, _, _ = neo4j_driver().execute_query("MATCH (o:Order) RETURN min(o.ordered_at) AS lo, max(o.ordered_at) AS hi")
        lo, hi = records[0]["lo"].to_native(), records[0]["hi"].to_native()
        r = redis_client()
        scores = [s for key in r.scan_iter(match="recent:*", count=1000) for _, s in r.zrange(key, 0, -1, withscores=True)]
        bad = []
        if lo < self.start or hi > self.now:
            bad.append(f"Neo4j Order.ordered_at {lo}..{hi}")
        if scores and (min(scores) < self.start.timestamp() or max(scores) > self.now.timestamp()):
            bad.append(f"Redis recent: scores {min(scores):.0f}..{max(scores):.0f}")
        return not bad, f"Neo4j orders and {len(scores):,} Redis view scores in window" if not bad else "; ".join(bad)

    # Sarah

    def sarah_orders(self) -> tuple[bool, str]:
        n = sql_one(
            "SELECT COUNT(*) FROM orders WHERE user_id = %s AND order_type = 'PURCHASE' AND ordered_at >= %s",
            self.sarah, self.start.replace(tzinfo=None),
        )
        return n >= 5, f"{n} purchase orders in the past 12 months (≥ 5)"

    def sarah_headphones(self) -> tuple[bool, str]:
        orders = sql(
            "SELECT DISTINCT o.order_id FROM orders o JOIN order_item oi ON oi.order_id = o.order_id "
            "JOIN product_variant pv ON pv.variant_id = oi.variant_id JOIN product p ON p.product_id = pv.product_id "
            "JOIN category c ON c.category_id = p.category_id WHERE o.user_id = %s AND c.name = 'headphones'",
            self.sarah,
        )
        return bool(orders), f"orders with headphones: {[o['order_id'] for o in orders]}"

    def sarah_returns(self) -> tuple[bool, str]:
        n = sql_one("SELECT COUNT(*) FROM return_request r JOIN orders o ON o.order_id = r.order_id WHERE o.user_id = %s", self.sarah)
        return n >= 1, f"{n} returns (≥ 1)"

    def sarah_views(self) -> tuple[bool, str]:
        since = self.now - timedelta(days=180)
        products = mongo_db().events.distinct("product_id", {"meta.user_id": self.sarah, "meta.type": "view", "ts": {"$gte": since, "$lte": self.now}})
        older = mongo_db().events.count_documents({"meta.user_id": self.sarah, "meta.type": "view", "ts": {"$lt": since}})
        in_redis = redis_client().zcard(f"recent:{self.sarah}")
        ok = len(products) >= 5 and in_redis >= 5
        return ok, f"{len(products)} distinct products viewed in 180 days (≥ 5), {older} older views, {in_redis} in Redis recent:{self.sarah}"

    def sarah_searches(self) -> tuple[bool, str]:
        rows = mongo_db().events.aggregate([
            {"$match": {"meta.user_id": self.sarah, "meta.type": "search", "ts": {"$gte": self.now - timedelta(days=30), "$lte": self.now}}},
            {"$project": {"hour": {"$hour": {"date": "$ts", "timezone": "America/Chicago"}}}},
        ])
        hours = [r["hour"] for r in rows]
        buckets = {name for name, span in CHICAGO_BUCKETS.items() for h in hours if h in span}
        missing = set(CHICAGO_BUCKETS) - buckets
        return not missing, f"{len(hours)} searches in 30 days, buckets {sorted(buckets)}" + (f", missing {sorted(missing)}" if missing else "")

    def sarah_devices(self) -> tuple[bool, str]:
        devices = [r["last_device"] for r in sql("SELECT DISTINCT last_device FROM cart WHERE user_id = %s ORDER BY last_device", self.sarah)]
        return len(devices) >= 2, f"carts on {devices} (≥ 2 devices)"

    # IDs across stores

    def product_ids(self) -> tuple[bool, str]:
        total = sql_one("SELECT MAX(product_id) FROM product")
        sample = sorted(random.Random(0).sample(range(1, total + 1), min(SAMPLE_SIZE, total)))
        in_mysql = {r["product_id"] for r in sql(f"SELECT product_id FROM product WHERE product_id IN ({', '.join(['%s'] * len(sample))})", *sample)}
        in_mongo = set(mongo_db().products.distinct("_id", {"_id": {"$in": sample}}))
        records, _, _ = neo4j_driver().execute_query("MATCH (p:Product) WHERE p.product_id IN $ids RETURN p.product_id AS id", ids=sample)
        in_neo4j = {r["id"] for r in records}
        missing = {name: len(set(sample) - found) for name, found in (("MySQL", in_mysql), ("MongoDB", in_mongo), ("Neo4j", in_neo4j)) if set(sample) - found}
        return not missing, f"{len(sample)} sampled product_ids in all three stores" if not missing else f"missing: {missing}"

    def variant_ids(self) -> tuple[bool, str]:
        mongo = set(mongo_db().products.distinct("variants.variant_id"))
        mysql = {r["variant_id"] for r in sql("SELECT variant_id FROM product_variant")}
        missing = mongo - mysql
        return not missing, f"{len(mongo):,} MongoDB variant_ids, all in MySQL" if not missing else f"{len(missing)} not in MySQL, e.g. {sorted(missing)[:5]}"

    def recent_ids(self) -> tuple[bool, str]:
        members = [int(m) for m in redis_client().zrange(f"recent:{self.sarah}", 0, -1)]
        if not members:
            return False, f"recent:{self.sarah} is empty"
        found = {r["product_id"] for r in sql(f"SELECT product_id FROM product WHERE product_id IN ({', '.join(['%s'] * len(members))})", *members)}
        missing = set(members) - found
        return not missing, f"{len(members)} members of recent:{self.sarah}, all in MySQL" if not missing else f"not in MySQL: {sorted(missing)}"

    def all(self) -> list[tuple[str, Check]]:
        return [
            ("Volumes", self.volumes),
            ("Timestamps: MySQL", self.mysql_timestamps),
            ("Timestamps: MongoDB", self.mongo_timestamps),
            ("Timestamps: Neo4j, Redis", self.other_timestamps),
            ("Sarah: 5+ orders in 12 months", self.sarah_orders),
            ("Sarah: an order with headphones", self.sarah_headphones),
            ("Sarah: a return", self.sarah_returns),
            ("Sarah: views in 6 months", self.sarah_views),
            ("Sarah: searches in 30 days, all buckets", self.sarah_searches),
            ("Sarah: carts on 2+ devices", self.sarah_devices),
            ("IDs: product_id in MySQL, MongoDB, Neo4j", self.product_ids),
            ("IDs: MongoDB variant_id in MySQL", self.variant_ids),
            ("IDs: Sarah's recent: in MySQL", self.recent_ids),
        ]


def run(checks: list[tuple[str, Check]]) -> int:
    failed = 0
    width = max(len(name) for name, _ in checks)
    for name, check in checks:
        try:
            ok, detail = check()
        except Exception as e:  # a store that is down or empty is a failed check, not a crash
            ok, detail = False, f"{type(e).__name__}: {e}"
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {name:<{width}}  {detail}")
    print(f"\n{len(checks) - failed} passed, {failed} failed")
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m generator.check", description="Check the loaded dataset against the spec.")
    parser.add_argument("--data", type=Path, default=Path("data"), help="generator output with manifest.json (default: data/)")
    args = parser.parse_args()
    manifest = json.loads((args.data / "manifest.json").read_text())
    now = datetime.fromisoformat(manifest["now"])
    print(f"NOW = {now:%Y-%m-%dT%H:%M:%SZ} (from {args.data / 'manifest.json'})\n")
    return run(Checks(now, manifest["sarah_user_id"]).all())


if __name__ == "__main__":
    sys.exit(main())
