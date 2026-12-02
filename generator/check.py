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
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from db import mongo_db, mysql_conn, neo4j_driver, redis_client

MIN_VOLUMES = {"users": 10_000, "product": 5_000, "orders": 100_000}
MIN_EVENTS = 500_000
SAMPLE_SIZE = 200
# Planned dates, not events: an order shipped yesterday is expected to arrive after NOW.
FORECAST_COLUMNS = {"expected_ship_date", "expected_delivery_date"}
FORECAST_DAYS = 30
# Event fields besides ts, meta, and session_id, with their BSON types (schema/mongo/README.md).
EVENT_FIELDS = {
    "view": {"product_id": "long", "duration_sec": "int"},
    "search": {"term": "string", "results_count": "int"},
    "click": {"product_id": "long", "source": "string", "position": "int"},
} | {t: {"cart_id": "long", "product_id": "long", "variant_id": "long", "quantity": "int"} for t in ("cart_add", "cart_remove", "cart_update")}
COMMON_EVENT_FIELDS = {"ts": "date", "meta.user_id": "long", "meta.type": "string", "meta.device": "string", "session_id": "string"}
CLICK_SOURCES = {"search", "category", "recently_viewed", "recommendation"}
CENT = Decimal("0.01")
CHICAGO_BUCKETS = {"night": range(0, 6), "morning": range(6, 12), "afternoon": range(12, 18), "evening": range(18, 24)}

Check = Callable[[], tuple[bool, str]]


def sql(query: str, *args: object) -> list[dict]:
    with mysql_conn() as conn, conn.cursor() as cur:
        cur.execute(query, args)
        return list(cur.fetchall())


def sql_one(query: str, *args: object) -> object:
    return next(iter(sql(query, *args)[0].values()))


def violations(queries: dict[str, str]) -> tuple[bool, str]:
    """Run COUNT(*) queries that each count rows breaking one rule; pass when all are 0."""
    counts = {rule: sql_one(query) for rule, query in queries.items()}
    bad = {rule: n for rule, n in counts.items() if n}
    return not bad, f"{len(counts)} rules hold" if not bad else "; ".join(f"{rule}: {n:,}" for rule, n in bad.items())


def enum_values(table: str, column: str) -> set[str]:
    column_type = sql_one(
        "SELECT column_type FROM information_schema.columns WHERE table_schema = DATABASE() AND table_name = %s AND column_name = %s",
        table, column,
    )
    return {v.strip("'") for v in column_type.removeprefix("enum(").removesuffix(")").split(",")}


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

    # Rules across files (generator/README.md)

    def orders_and_carts(self) -> tuple[bool, str]:
        return violations({
            "PURCHASE order without a CONVERTED cart": "SELECT COUNT(*) FROM orders o LEFT JOIN cart c ON c.cart_id = o.cart_id "
            "WHERE o.order_type = 'PURCHASE' AND (c.status IS NULL OR c.status <> 'CONVERTED')",
            "EXCHANGE order with a cart": "SELECT COUNT(*) FROM orders WHERE order_type = 'EXCHANGE' AND cart_id IS NOT NULL",
            "CONVERTED cart without an order": "SELECT COUNT(*) FROM cart c WHERE c.status = 'CONVERTED' "
            "AND NOT EXISTS (SELECT 1 FROM orders o WHERE o.cart_id = c.cart_id)",
            "order on a cart that is not CONVERTED": "SELECT COUNT(*) FROM orders o JOIN cart c ON c.cart_id = o.cart_id WHERE c.status <> 'CONVERTED'",
            "users with 2+ ACTIVE carts": "SELECT COUNT(*) FROM (SELECT user_id FROM cart WHERE status = 'ACTIVE' GROUP BY user_id HAVING COUNT(*) > 1) t",
        })

    def amounts(self) -> tuple[bool, str]:
        # DECIMAL arithmetic is exact here, and ROUND on DECIMAL rounds half away from zero (half up for amounts >= 0).
        return violations({
            "order_item.tax_amount != round(unit_price × quantity × state rate)": "SELECT COUNT(*) FROM order_item oi "
            "JOIN orders o ON o.order_id = oi.order_id JOIN address a ON a.address_id = o.address_id JOIN tax_rate t ON t.state = a.state "
            "WHERE oi.tax_amount <> ROUND(oi.unit_price * oi.quantity * t.rate, 2)",
            "orders.subtotal or tax_amount != sum of items": "SELECT COUNT(*) FROM orders o JOIN "
            "(SELECT order_id, SUM(unit_price * quantity) AS subtotal, SUM(tax_amount) AS tax FROM order_item GROUP BY order_id) i "
            "ON i.order_id = o.order_id WHERE o.subtotal <> i.subtotal OR o.tax_amount <> i.tax",
            "order without items": "SELECT COUNT(*) FROM orders o WHERE NOT EXISTS (SELECT 1 FROM order_item oi WHERE oi.order_id = o.order_id)",
            "total != subtotal + tax + shipping": "SELECT COUNT(*) FROM orders WHERE total <> subtotal + tax_amount + shipping_fee",
            "PURCHASE without exactly one APPROVED payment = total": "SELECT COUNT(*) FROM orders o WHERE o.order_type = 'PURCHASE' AND "
            "(SELECT COUNT(*) FROM payment p WHERE p.order_id = o.order_id AND p.status = 'APPROVED' AND p.amount = o.total) <> 1 "
            "OR o.order_type = 'PURCHASE' AND (SELECT COUNT(*) FROM payment p WHERE p.order_id = o.order_id AND p.status = 'APPROVED') <> 1",
            "EXCHANGE order with a non-zero amount": "SELECT COUNT(*) FROM orders o WHERE o.order_type = 'EXCHANGE' AND "
            "(o.subtotal <> 0 OR o.tax_amount <> 0 OR o.shipping_fee <> 0 OR o.total <> 0 "
            "OR EXISTS (SELECT 1 FROM order_item oi WHERE oi.order_id = o.order_id AND (oi.unit_price <> 0 OR oi.tax_amount <> 0)))",
            "EXCHANGE order with a payment": "SELECT COUNT(*) FROM orders o JOIN payment p ON p.order_id = o.order_id WHERE o.order_type = 'EXCHANGE'",
        })

    def returns(self) -> tuple[bool, str]:
        ok, detail = violations({
            "return_item.quantity > ordered quantity": "SELECT COUNT(*) FROM return_item ri JOIN order_item oi ON oi.order_item_id = ri.order_item_id "
            "WHERE ri.quantity > oi.quantity",
            "exchange_variant_id set iff EXCHANGE return": "SELECT COUNT(*) FROM return_item ri JOIN return_request r ON r.return_id = ri.return_id "
            "WHERE (ri.exchange_variant_id IS NOT NULL) <> (r.type = 'EXCHANGE')",
            "EXCHANGE return without an EXCHANGE order": "SELECT COUNT(*) FROM return_request r LEFT JOIN orders o ON o.order_id = r.exchange_order_id "
            "WHERE r.type = 'EXCHANGE' AND (o.order_type IS NULL OR o.order_type <> 'EXCHANGE')",
            "EXCHANGE return with a restocking fee or refund": "SELECT COUNT(*) FROM return_request r WHERE r.type = 'EXCHANGE' "
            "AND (r.restocking_fee <> 0 OR EXISTS (SELECT 1 FROM refund f WHERE f.return_id = r.return_id))",
            "REFUND restocking_fee != round(sum(quantity × unit_price × category rate))": "SELECT COUNT(*) FROM return_request r JOIN "
            "(SELECT ri.return_id, ROUND(SUM(ri.quantity * oi.unit_price * rp.restocking_fee_rate), 2) AS fee FROM return_item ri "
            "JOIN order_item oi ON oi.order_item_id = ri.order_item_id JOIN product_variant pv ON pv.variant_id = oi.variant_id "
            "JOIN product p ON p.product_id = pv.product_id JOIN category c ON c.category_id = p.category_id "
            "JOIN return_policy rp ON rp.category_id = c.parent_id GROUP BY ri.return_id) f ON f.return_id = r.return_id "
            "WHERE r.type = 'REFUND' AND r.restocking_fee <> f.fee",
        })
        # The refund adds back per-unit tax (tax_amount / quantity), which MySQL division would round, so compute it with Decimal.
        rows = sql(
            "SELECT f.return_id, f.amount, r.restocking_fee, ri.quantity, oi.unit_price, oi.tax_amount, oi.quantity AS ordered "
            "FROM refund f JOIN return_request r ON r.return_id = f.return_id JOIN return_item ri ON ri.return_id = r.return_id "
            "JOIN order_item oi ON oi.order_item_id = ri.order_item_id"
        )
        gross: dict[int, Decimal] = {}
        for r in rows:
            gross[r["return_id"]] = gross.get(r["return_id"], Decimal(0)) + r["quantity"] * (r["unit_price"] + r["tax_amount"] / r["ordered"])
        expected = {r["return_id"]: (gross[r["return_id"]] - r["restocking_fee"]).quantize(CENT, ROUND_HALF_UP) for r in rows}
        wrong = sorted({r["return_id"] for r in rows if r["amount"] != expected[r["return_id"]]})
        if wrong:
            return False, (detail + "; " if not ok else "") + f"refund.amount wrong for {len(wrong)} returns, e.g. {wrong[:5]}"
        return ok, detail if not ok else f"{detail}, {len(expected):,} refund amounts match"

    def product_copies(self) -> tuple[bool, str]:
        categories = {c["category_id"]: c for c in sql("SELECT category_id, parent_id, name FROM category")}
        products = {p["product_id"]: p for p in sql("SELECT product_id, category_id, name, base_price, created_at FROM product")}
        variants = {v["variant_id"]: v for v in sql("SELECT variant_id, product_id, sku, price FROM product_variant")}
        docs = {d["_id"]: d for d in mongo_db().products.find({}, {"category_id": 1, "category": 1, "subcategory": 1, "name": 1, "base_price": 1, "created_at": 1, "variants.variant_id": 1, "variants.sku": 1, "variants.price": 1})}
        bad: list[str] = []
        if top := sorted(pid for pid, p in products.items() if categories[p["category_id"]]["parent_id"] is None):
            bad.append(f"products in a top-level category: {top[:5]}")
        if missing := sorted(set(products) ^ set(docs)):
            bad.append(f"product_id in only one of MySQL/MongoDB: {missing[:5]}")
        seen: list[int] = []
        for pid in sorted(set(products) & set(docs)):
            product, doc = products[pid], docs[pid]
            leaf = categories[product["category_id"]]
            parent = categories.get(leaf["parent_id"], {"name": None})
            prices = [v["price"].to_decimal() for v in doc["variants"]]
            if (doc["category_id"], doc["category"], doc["subcategory"]) != (product["category_id"], parent["name"], leaf["name"]):
                bad.append(f"product {pid}: category")
            if (doc["name"], doc["base_price"].to_decimal(), doc["created_at"]) != (product["name"], product["base_price"], product["created_at"]):
                bad.append(f"product {pid}: name, base_price, or created_at differs from MySQL")
            if doc["base_price"].to_decimal() != min(prices):
                bad.append(f"product {pid}: base_price {doc['base_price']} != lowest variant price {min(prices)}")
            for v in doc["variants"]:
                row = variants.get(v["variant_id"])
                seen.append(v["variant_id"])
                if row is None or (row["product_id"], row["sku"], row["price"]) != (pid, v["sku"], v["price"].to_decimal()):
                    bad.append(f"variant {v['variant_id']}: differs from MySQL")
        if len(seen) != len(set(seen)) or set(seen) != set(variants):
            bad.append(f"variants: {len(seen):,} in documents ({len(set(seen)):,} distinct), {len(variants):,} in MySQL")
        detail = f"{len(products):,} products and {len(variants):,} variants: copies, base_price = lowest variant price, sub categories"
        return not bad, detail if not bad else f"{len(bad)} problems, e.g. " + "; ".join(bad[:5])

    def event_references(self) -> tuple[bool, str]:
        events = mongo_db().events
        users = {r["user_id"] for r in sql("SELECT user_id FROM users")}
        products = {r["product_id"] for r in sql("SELECT product_id FROM product")}
        cart_user = {r["cart_id"]: r["user_id"] for r in sql("SELECT cart_id, user_id FROM cart")}
        variant_product = {r["variant_id"]: r["product_id"] for r in sql("SELECT variant_id, product_id FROM product_variant")}
        cart_types = ["cart_add", "cart_remove", "cart_update"]
        event_users = set(events.distinct("meta.user_id"))
        viewed = set(events.distinct("product_id", {"meta.type": {"$in": ["view", "click"]}}))
        carts = [r["_id"] for r in events.aggregate([{"$match": {"meta.type": {"$in": cart_types}}}, {"$group": {"_id": {"c": "$cart_id", "u": "$meta.user_id"}}}], allowDiskUse=True)]
        items = [r["_id"] for r in events.aggregate([{"$match": {"meta.type": {"$in": cart_types}}}, {"$group": {"_id": {"v": "$variant_id", "p": "$product_id"}}}], allowDiskUse=True)]
        bad = {
            "meta.user_id not in MySQL": len(event_users - users),
            "view/click product_id not in MySQL": len(viewed - products),
            "cart event on another user's cart": sum(cart_user.get(c["c"]) != c["u"] for c in carts),
            "cart event variant_id not of its product_id": sum(variant_product.get(i["v"]) != i["p"] for i in items),
        }
        bad = {k: n for k, n in bad.items() if n}
        return not bad, f"{len(event_users):,} users, {len(viewed):,} products, {len(carts):,} (cart, user) and {len(items):,} (variant, product) pairs match MySQL" if not bad else "; ".join(f"{k}: {n:,}" for k, n in bad.items())

    def sessions(self) -> tuple[bool, str]:
        [r] = mongo_db().events.aggregate([
            {"$group": {"_id": "$session_id", "who": {"$addToSet": {"u": "$meta.user_id", "d": "$meta.device"}}}},
            {"$group": {"_id": None, "sessions": {"$sum": 1}, "mixed": {"$sum": {"$cond": [{"$gt": [{"$size": "$who"}, 1]}, 1, 0]}}}},
        ], allowDiskUse=True)
        return r["mixed"] == 0, f"{r['sessions']:,} sessions, {r['mixed']:,} with more than one user or device"

    # Value lists and event shapes

    def event_values(self) -> tuple[bool, str]:
        events = mongo_db().events
        # MySQL ENUM columns need no check: strict mode rejects a value outside the ENUM on insert.
        found = {
            "meta.type": (set(events.distinct("meta.type")), set(EVENT_FIELDS)),
            "meta.device": (set(events.distinct("meta.device")), enum_values("cart", "last_device")),
            "click source": (set(events.distinct("source", {"meta.type": "click"})), CLICK_SOURCES),
        }
        bad = {k: sorted(map(str, values - allowed)) for k, (values, allowed) in found.items() if values - allowed}
        missing_types = set(EVENT_FIELDS) - found["meta.type"][0]
        if missing_types:
            bad["event types with no events"] = sorted(missing_types)
        return not bad, "meta.type, meta.device (cart.last_device ENUM), click source in their lists" if not bad else "; ".join(f"{k}: {v}" for k, v in bad.items())

    def event_shapes(self) -> tuple[bool, str]:
        events = mongo_db().events
        # Field sets per type, ignoring the common fields.
        shapes = events.aggregate([
            {"$project": {"type": "$meta.type", "keys": {"$setDifference": [{"$map": {"input": {"$objectToArray": "$$ROOT"}, "in": "$$this.k"}}, ["_id", "ts", "meta", "session_id"]]}}},
            {"$group": {"_id": {"type": "$type", "keys": "$keys"}, "n": {"$sum": 1}}},
        ], allowDiskUse=True)
        bad = []
        for shape in shapes:
            event_type, keys = shape["_id"]["type"], set(shape["_id"]["keys"])
            if keys != set(EVENT_FIELDS.get(event_type, {})):
                bad.append(f"{shape['n']:,} {event_type} events with fields {sorted(keys)}")
        for event_type, fields in EVENT_FIELDS.items():
            wrong = events.count_documents({"meta.type": event_type, "$or": [{f: {"$not": {"$type": t}}} for f, t in (COMMON_EVENT_FIELDS | fields).items()]})
            if wrong:
                bad.append(f"{wrong:,} {event_type} events with a field of the wrong type")
        return not bad, f"{len(EVENT_FIELDS)} event types have their fields and BSON types" if not bad else "; ".join(bad[:5])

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
            ("Rules: orders and carts", self.orders_and_carts),
            ("Rules: amounts and payments", self.amounts),
            ("Rules: returns and refunds", self.returns),
            ("Rules: MongoDB product copies", self.product_copies),
            ("Rules: event references", self.event_references),
            ("Rules: one user and device per session", self.sessions),
            ("Values: event type, device, click source", self.event_values),
            ("Event shapes: fields and BSON types", self.event_shapes),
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
