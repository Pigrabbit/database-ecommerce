import json
import re
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = (ROOT / "schema" / "mysql" / "schema.sql").read_text()
DATA = ROOT / "generator" / "samples"

DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
EVENT_FIELDS = {
    "view": {"product_id", "duration_sec"},
    "search": {"term", "results_count"},
    "click": {"product_id", "source", "position"},
    "cart_add": {"cart_id", "product_id", "variant_id", "quantity"},
    "cart_remove": {"cart_id", "product_id", "variant_id", "quantity"},
    "cart_update": {"cart_id", "product_id", "variant_id", "quantity"},
}
CLICK_SOURCES = {"search", "category", "recently_viewed", "recommendation"}


def parse_schema() -> dict[str, dict]:
    tables = {}
    for name, body in re.findall(r"CREATE TABLE (\w+) \((.*?)\n\);", SCHEMA, re.S):
        columns, enums, scales, fks = {}, {}, {}, []
        for line in body.strip().splitlines():
            line = line.strip().rstrip(",")
            if fk := re.search(r"FOREIGN KEY \((\w+)\) REFERENCES (\w+) \((\w+)\)", line):
                fks.append(fk.groups())
            elif not line.startswith(("PRIMARY", "UNIQUE", "CONSTRAINT")):
                column, column_type = line.split(None, 1)
                columns[column] = re.match(r"\w+", column_type).group().upper()
                if decimal := re.match(r"DECIMAL\s*\(\d+,\s*(\d+)\)", column_type):
                    scales[column] = int(decimal.group(1))
                if enum := re.match(r"ENUM \(([^)]*)\)", column_type):
                    enums[column] = set(re.findall(r"'(\w+)'", enum.group(1)))
        tables[name] = {"columns": columns, "enums": enums, "scales": scales, "fks": fks}
    return tables


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


TABLES = parse_schema()
MANIFEST = json.loads((DATA / "manifest.json").read_text())
NOW = datetime.fromisoformat(MANIFEST["now"])
ROWS = {path.stem: read_jsonl(path) for path in (DATA / "mysql").glob("*.jsonl")}
PRODUCTS = read_jsonl(DATA / "mongo" / "products.jsonl")
EVENTS = read_jsonl(DATA / "mongo" / "events.jsonl")


def in_window(value: str) -> bool:
    return NOW - timedelta(days=365) <= datetime.fromisoformat(value) <= NOW


def ids(table: str, column: str) -> set:
    return {row[column] for row in ROWS[table]}


def test_one_file_per_table():
    assert set(ROWS) == set(TABLES)
    assert all(ROWS.values()), "every file has at least one line"


def test_manifest_counts():
    counts = {f"mysql/{t}": len(r) for t, r in ROWS.items()} | {"mongo/products": len(PRODUCTS), "mongo/events": len(EVENTS)}
    assert MANIFEST["counts"] == counts


@pytest.mark.parametrize("table", sorted(TABLES))
def test_rows_match_columns(table: str):
    spec = TABLES[table]
    for row in ROWS[table]:
        assert list(row) == list(spec["columns"]), f"{table}: keys must be the columns in schema order"
        for column, column_type in spec["columns"].items():
            value = row[column]
            if value is None:
                continue
            if column in spec["enums"]:
                assert value in spec["enums"][column], f"{table}.{column}={value}"
            elif column_type == "DATETIME":
                assert DATETIME.match(value) and in_window(value), f"{table}.{column}={value}"
            elif column_type == "DATE":
                assert DATE.match(value), f"{table}.{column}={value}"
            elif column_type == "DECIMAL":
                assert re.match(rf"^\d+\.\d{{{spec['scales'][column]}}}$", value), f"{table}.{column}={value}"
            elif column_type in ("BIGINT", "INT", "TINYINT", "SMALLINT"):
                assert type(value) is int, f"{table}.{column}={value!r}"
            elif column_type == "BOOLEAN":
                assert type(value) is bool, f"{table}.{column}={value!r}"
            else:
                assert type(value) is str, f"{table}.{column}={value!r}"


@pytest.mark.parametrize("table", sorted(t for t in TABLES if TABLES[t]["fks"]))
def test_foreign_keys_resolve(table: str):
    for column, ref_table, ref_column in TABLES[table]["fks"]:
        targets = ids(ref_table, ref_column)
        for row in ROWS[table]:
            assert row[column] is None or row[column] in targets, f"{table}.{column}={row[column]}"


def test_sarah_is_the_only_sarah():
    sarah = MANIFEST["sarah_user_id"]
    assert sarah == 1
    assert [u["user_id"] for u in ROWS["users"] if u["name"].split()[0] == "Sarah"] == [sarah]


def test_category_tree():
    parent = {c["category_id"]: c["parent_id"] for c in ROWS["category"]}
    top = {c for c, p in parent.items() if p is None}
    assert all(p is None or p in top for p in parent.values()), "two levels only"
    assert all(parent[p["category_id"]] in top for p in ROWS["product"]), "products sit in a sub category"
    assert ids("return_policy", "category_id") == top


def test_order_amounts():
    items = ROWS["order_item"]
    approved = {p["order_id"]: Decimal(p["amount"]) for p in ROWS["payment"] if p["status"] == "APPROVED"}
    for order in ROWS["orders"]:
        lines = [i for i in items if i["order_id"] == order["order_id"]]
        assert Decimal(order["subtotal"]) == sum(Decimal(i["unit_price"]) * i["quantity"] for i in lines)
        assert Decimal(order["tax_amount"]) == sum(Decimal(i["tax_amount"]) for i in lines)
        assert Decimal(order["total"]) == Decimal(order["subtotal"]) + Decimal(order["tax_amount"]) + Decimal(order["shipping_fee"])
        if order["order_type"] == "PURCHASE":
            assert approved[order["order_id"]] == Decimal(order["total"])
        else:
            assert Decimal(order["total"]) == 0 and order["order_id"] not in approved


def test_carts_and_orders():
    order_carts = {o["cart_id"] for o in ROWS["orders"] if o["cart_id"] is not None}
    for cart in ROWS["cart"]:
        assert (cart["status"] == "CONVERTED") == (cart["cart_id"] in order_carts)
    active = [c["user_id"] for c in ROWS["cart"] if c["status"] == "ACTIVE"]
    assert len(active) == len(set(active))


def test_products_match_mysql():
    categories = {c["category_id"]: c for c in ROWS["category"]}
    mysql_products = {p["product_id"]: p for p in ROWS["product"]}
    mysql_variants = {v["variant_id"]: v for v in ROWS["product_variant"]}
    assert {p["_id"] for p in PRODUCTS} == set(mysql_products)
    seen = set()
    for doc in PRODUCTS:
        product = mysql_products[doc["_id"]]
        assert doc["category_id"] == product["category_id"]
        leaf = categories[product["category_id"]]
        assert (doc["category"], doc["subcategory"]) == (categories[leaf["parent_id"]]["name"], leaf["name"])
        assert (doc["name"], doc["base_price"], doc["created_at"]) == (product["name"], product["base_price"], product["created_at"])
        assert Decimal(doc["base_price"]) == min(Decimal(v["price"]) for v in doc["variants"])
        for variant in doc["variants"]:
            row = mysql_variants[variant["variant_id"]]
            assert (row["product_id"], row["sku"], row["price"]) == (doc["_id"], variant["sku"], variant["price"])
            seen.add(variant["variant_id"])
    assert seen == set(mysql_variants)


def test_events():
    users = ids("users", "user_id")
    products = ids("product", "product_id")
    carts = {c["cart_id"]: c["user_id"] for c in ROWS["cart"]}
    devices = TABLES["cart"]["enums"]["last_device"]
    variant_product = {v["variant_id"]: v["product_id"] for v in ROWS["product_variant"]}
    sessions = {}
    for event in EVENTS:
        meta = event["meta"]
        assert DATETIME.match(event["ts"]) and in_window(event["ts"])
        assert meta["user_id"] in users and meta["device"] in devices
        assert set(event) - {"ts", "meta", "session_id"} == EVENT_FIELDS[meta["type"]]
        if "product_id" in event:
            assert event["product_id"] in products
        if "cart_id" in event:
            assert carts[event["cart_id"]] == meta["user_id"]
            assert variant_product[event["variant_id"]] == event["product_id"]
        assert sessions.setdefault(event["session_id"], (meta["user_id"], meta["device"])) == (meta["user_id"], meta["device"])
        if meta["type"] == "click":
            assert event["source"] in CLICK_SOURCES
    assert {e["meta"]["type"] for e in EVENTS} == set(EVENT_FIELDS)


def test_returns():
    order_items = {i["order_item_id"]: i for i in ROWS["order_item"]}
    orders = {o["order_id"]: o for o in ROWS["orders"]}
    parent = {c["category_id"]: c["parent_id"] for c in ROWS["category"]}
    category_of = {v["variant_id"]: parent[p["category_id"]] for v in ROWS["product_variant"] for p in ROWS["product"] if p["product_id"] == v["product_id"]}
    rates = {r["category_id"]: Decimal(r["restocking_fee_rate"]) for r in ROWS["return_policy"]}
    refunds = {r["return_id"]: r for r in ROWS["refund"]}
    for ret in ROWS["return_request"]:
        lines = [r for r in ROWS["return_item"] if r["return_id"] == ret["return_id"]]
        for line in lines:
            assert line["quantity"] <= order_items[line["order_item_id"]]["quantity"]
            assert (line["exchange_variant_id"] is not None) == (ret["type"] == "EXCHANGE")
        if ret["type"] == "EXCHANGE":
            assert orders[ret["exchange_order_id"]]["order_type"] == "EXCHANGE"
            assert Decimal(ret["restocking_fee"]) == 0 and ret["return_id"] not in refunds
            continue
        fee = sum(
            (line["quantity"] * Decimal(order_items[line["order_item_id"]]["unit_price"]) * rates[category_of[order_items[line["order_item_id"]]["variant_id"]]] for line in lines),
            Decimal(0),
        )
        assert Decimal(ret["restocking_fee"]) == fee.quantize(Decimal("0.01"))
        if ret["return_id"] in refunds:
            gross = sum(
                line["quantity"] * (Decimal(item["unit_price"]) + Decimal(item["tax_amount"]) / item["quantity"])
                for line in lines
                for item in [order_items[line["order_item_id"]]]
            )
            assert Decimal(refunds[ret["return_id"]]["amount"]) == (gross - fee).quantize(Decimal("0.01"))
