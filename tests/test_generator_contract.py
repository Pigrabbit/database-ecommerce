import json
import re
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from generator import generate
from generator.config import MINIMUMS, volumes

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = (ROOT / "schema" / "mysql" / "schema.sql").read_text()
SAMPLES = ROOT / "generator" / "samples"
GENERATED_NOW = datetime(2026, 11, 28, tzinfo=UTC)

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


class Dataset:
    def __init__(self, root: Path):
        self.manifest = json.loads((root / "manifest.json").read_text())
        self.now = datetime.fromisoformat(self.manifest["now"])
        self.rows = {path.stem: read_jsonl(path) for path in (root / "mysql").glob("*.jsonl")}
        self.products = read_jsonl(root / "mongo" / "products.jsonl")
        self.events = read_jsonl(root / "mongo" / "events.jsonl")

    def in_window(self, value: str) -> bool:
        return self.now - timedelta(days=365) <= datetime.fromisoformat(value) <= self.now

    def ids(self, table: str, column: str) -> set:
        return {row[column] for row in self.rows[table]}


@pytest.fixture(scope="session")
def generated_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("generated")
    generate(out, GENERATED_NOW, 53001, 0.01)
    return out


@pytest.fixture(scope="session", params=["samples", "generated"])
def data(request: pytest.FixtureRequest) -> Dataset:
    return Dataset(SAMPLES if request.param == "samples" else request.getfixturevalue("generated_dir"))


def test_one_file_per_table(data: Dataset):
    assert set(data.rows) == set(TABLES)
    assert all(data.rows.values()), "every file has at least one line"


def test_manifest_counts(data: Dataset):
    counts = {f"mysql/{t}": len(r) for t, r in data.rows.items()} | {"mongo/products": len(data.products), "mongo/events": len(data.events)}
    assert data.manifest["counts"] == counts


@pytest.mark.parametrize("table", sorted(TABLES))
def test_rows_match_columns(data: Dataset, table: str):
    spec = TABLES[table]
    for row in data.rows[table]:
        assert list(row) == list(spec["columns"]), f"{table}: keys must be the columns in schema order"
        for column, column_type in spec["columns"].items():
            value = row[column]
            if value is None:
                continue
            if column in spec["enums"]:
                assert value in spec["enums"][column], f"{table}.{column}={value}"
            elif column_type == "DATETIME":
                assert DATETIME.match(value) and data.in_window(value), f"{table}.{column}={value}"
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
def test_foreign_keys_resolve(data: Dataset, table: str):
    for column, ref_table, ref_column in TABLES[table]["fks"]:
        targets = data.ids(ref_table, ref_column)
        for row in data.rows[table]:
            assert row[column] is None or row[column] in targets, f"{table}.{column}={row[column]}"


def test_sarah_is_the_only_sarah(data: Dataset):
    sarah = data.manifest["sarah_user_id"]
    assert sarah == 1
    assert [u["user_id"] for u in data.rows["users"] if u["name"].split()[0] == "Sarah"] == [sarah]


def test_sarah_history(generated_dir: Path):
    data = Dataset(generated_dir)
    sarah = data.manifest["sarah_user_id"]
    ago = lambda value: data.now - datetime.fromisoformat(value)
    assert [p["name"] for p in data.rows["product"][:5]] == [
        "Linen Summer Dress", "Aero ANC Wireless Headphones", "Glazed Ceramic Vase", "Cast Iron Skillet", "Designing Data Systems",
    ]

    orders = {o["order_id"]: o for o in data.rows["orders"] if o["user_id"] == sarah}
    purchases = [o for o in orders.values() if o["order_type"] == "PURCHASE" and ago(o["ordered_at"]) <= timedelta(days=365)]
    assert len(purchases) >= 5
    product_of = {v["variant_id"]: v["product_id"] for v in data.rows["product_variant"]}
    headphones = {p["product_id"] for p in data.rows["product"] if p["category_id"] == 9}
    assert any(product_of[i["variant_id"]] in headphones for i in data.rows["order_item"] if i["order_id"] in orders)

    returns = [r for r in data.rows["return_request"] if r["order_id"] in orders]
    assert {r["type"] for r in returns} == {"REFUND", "EXCHANGE"}
    assert {s["order_id"] for s in data.rows["shipment"]} >= {o["order_id"] for o in orders.values() if o["status"] in ("SHIPPED", "DELIVERED")}
    assert {h["return_id"] for h in data.rows["return_status_history"]} >= {r["return_id"] for r in returns}

    events = [e for e in data.events if e["meta"]["user_id"] == sarah]
    viewed = {e["product_id"] for e in events if e["meta"]["type"] == "view" and ago(e["ts"]) <= timedelta(days=182)}
    assert len(viewed) >= 5
    chicago = ZoneInfo("America/Chicago")
    buckets = {datetime.fromisoformat(e["ts"]).astimezone(chicago).hour // 6 for e in events if e["meta"]["type"] == "search" and ago(e["ts"]) <= timedelta(days=30)}
    assert buckets == {0, 1, 2, 3}

    carts = [c for c in data.rows["cart"] if c["user_id"] == sarah]
    assert len({c["last_device"] for c in carts}) >= 2
    assert [c["status"] for c in carts].count("ACTIVE") == 1


def test_category_tree(data: Dataset):
    parent = {c["category_id"]: c["parent_id"] for c in data.rows["category"]}
    top = {c for c, p in parent.items() if p is None}
    assert all(p is None or p in top for p in parent.values()), "two levels only"
    assert all(parent[p["category_id"]] in top for p in data.rows["product"]), "products sit in a sub category"
    assert data.ids("return_policy", "category_id") == top


def test_order_amounts(data: Dataset):
    items = data.rows["order_item"]
    approved = {p["order_id"]: Decimal(p["amount"]) for p in data.rows["payment"] if p["status"] == "APPROVED"}
    for order in data.rows["orders"]:
        lines = [i for i in items if i["order_id"] == order["order_id"]]
        assert Decimal(order["subtotal"]) == sum(Decimal(i["unit_price"]) * i["quantity"] for i in lines)
        assert Decimal(order["tax_amount"]) == sum(Decimal(i["tax_amount"]) for i in lines)
        assert Decimal(order["total"]) == Decimal(order["subtotal"]) + Decimal(order["tax_amount"]) + Decimal(order["shipping_fee"])
        if order["order_type"] == "PURCHASE":
            assert approved[order["order_id"]] == Decimal(order["total"])
        else:
            assert Decimal(order["total"]) == 0 and order["order_id"] not in approved


def test_carts_and_orders(data: Dataset):
    order_carts = {o["cart_id"] for o in data.rows["orders"] if o["cart_id"] is not None}
    for cart in data.rows["cart"]:
        assert (cart["status"] == "CONVERTED") == (cart["cart_id"] in order_carts)
    active = [c["user_id"] for c in data.rows["cart"] if c["status"] == "ACTIVE"]
    assert len(active) == len(set(active))


def test_products_match_mysql(data: Dataset):
    categories = {c["category_id"]: c for c in data.rows["category"]}
    mysql_products = {p["product_id"]: p for p in data.rows["product"]}
    mysql_variants = {v["variant_id"]: v for v in data.rows["product_variant"]}
    assert {p["_id"] for p in data.products} == set(mysql_products)
    seen = set()
    for doc in data.products:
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


def test_events(data: Dataset):
    users = data.ids("users", "user_id")
    products = data.ids("product", "product_id")
    carts = {c["cart_id"]: c["user_id"] for c in data.rows["cart"]}
    devices = TABLES["cart"]["enums"]["last_device"]
    variant_product = {v["variant_id"]: v["product_id"] for v in data.rows["product_variant"]}
    sessions = {}
    for event in data.events:
        meta = event["meta"]
        assert DATETIME.match(event["ts"]) and data.in_window(event["ts"])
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
    assert {e["meta"]["type"] for e in data.events} == set(EVENT_FIELDS)


def test_returns(data: Dataset):
    order_items = {i["order_item_id"]: i for i in data.rows["order_item"]}
    orders = {o["order_id"]: o for o in data.rows["orders"]}
    parent = {c["category_id"]: c["parent_id"] for c in data.rows["category"]}
    category_of = {v["variant_id"]: parent[p["category_id"]] for v in data.rows["product_variant"] for p in data.rows["product"] if p["product_id"] == v["product_id"]}
    rates = {r["category_id"]: Decimal(r["restocking_fee_rate"]) for r in data.rows["return_policy"]}
    refunds = {r["return_id"]: r for r in data.rows["refund"]}
    for ret in data.rows["return_request"]:
        lines = [r for r in data.rows["return_item"] if r["return_id"] == ret["return_id"]]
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
        assert Decimal(ret["restocking_fee"]) == fee.quantize(Decimal("0.01"), ROUND_HALF_UP)
        if ret["return_id"] in refunds:
            gross = sum(
                line["quantity"] * (Decimal(item["unit_price"]) + Decimal(item["tax_amount"]) / item["quantity"])
                for line in lines
                for item in [order_items[line["order_item_id"]]]
            )
            assert Decimal(refunds[ret["return_id"]]["amount"]) == (gross - Decimal(ret["restocking_fee"])).quantize(Decimal("0.01"), ROUND_HALF_UP)


def test_unique_keys(data: Dataset):
    for table, column in [("users", "email"), ("product_variant", "sku"), ("payment_method", "provider_token"), ("payment", "provider_tx_id"),
                          ("payment", "idempotency_key"), ("shipment", "tracking_number"), ("notification", "idempotency_key")]:
        values = [row[column] for row in data.rows[table] if row[column] is not None]
        assert len(values) == len(set(values)), f"{table}.{column}"
    for table, columns in [("order_item", ("order_id", "variant_id")), ("cart_item", ("cart_id", "variant_id")), ("return_item", ("return_id", "order_item_id"))]:
        keys = [tuple(row[c] for c in columns) for row in data.rows[table]]
        assert len(keys) == len(set(keys)), f"{table}{columns}"


def test_ids_count_from_one(data: Dataset):
    for table in set(TABLES) - {"cart_item", "shipment_item", "tax_rate"}:
        key = next(iter(TABLES[table]["columns"]))
        assert [row[key] for row in data.rows[table]] == list(range(1, len(data.rows[table]) + 1)), table


def test_deterministic(generated_dir: Path, tmp_path: Path):
    generate(tmp_path, GENERATED_NOW, 53001, 0.01)
    for path in sorted(generated_dir.rglob("*.jsonl")) + [generated_dir / "manifest.json"]:
        assert (tmp_path / path.relative_to(generated_dir)).read_bytes() == path.read_bytes(), path.name


def test_full_volumes_meet_minimums():
    planned = volumes(1.0)
    assert all(planned[name] >= minimum for name, minimum in MINIMUMS.items())
