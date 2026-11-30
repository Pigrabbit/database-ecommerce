import json
import subprocess
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from bson import Decimal128, Int64
from pymongo.database import Database

from db import env, mongo_db
from loaders.mongo import load, to_event, to_product

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "generator" / "samples"
SCHEMA = ROOT / "schema" / "mongo" / "init.js"
TEST_DB = "ecommerce_test"


def read_samples(name: str) -> list[dict]:
    return [json.loads(line) for line in (SAMPLES / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()]


def sample_event(event_type: str) -> dict:
    return next(e for e in read_samples("mongo/events") if e["meta"]["type"] == event_type)


@pytest.fixture(scope="module")
def database() -> Iterator[Database]:
    client = mongo_db().client
    client.drop_database(TEST_DB)
    subprocess.run(
        [
            "docker", "exec", "-e", f"MONGO_INITDB_DATABASE={TEST_DB}", "ecom-mongo", "mongosh", "--quiet",
            "-u", env("MONGO_ROOT_USERNAME", "root"), "-p", env("MONGO_ROOT_PASSWORD", "root"),
            "--authenticationDatabase", "admin", "--eval", SCHEMA.read_text(),
        ],
        check=True,
        capture_output=True,
    )
    yield client[TEST_DB]
    client.drop_database(TEST_DB)


@pytest.fixture
def loaded(database: Database) -> Database:
    load(database, SAMPLES)
    return database


def test_to_product() -> None:
    doc = read_samples("mongo/products")[1]
    product = to_product(doc)
    assert list(product) == list(doc)
    assert type(product["_id"]) is Int64
    assert type(product["category_id"]) is Int64
    assert product["base_price"] == Decimal128("199.00")
    assert product["created_at"] == datetime(2026, 1, 20, 15, tzinfo=UTC)
    assert product["attributes"] == doc["attributes"]
    assert type(product["attributes"]["weight_g"]) is int
    for variant, original in zip(product["variants"], doc["variants"], strict=True):
        assert type(variant["variant_id"]) is Int64
        assert variant["price"] == Decimal128(original["price"])
        assert variant["options"] == original["options"]


@pytest.mark.parametrize(
    ("event_type", "ids", "ints"),
    [
        ("view", {"product_id"}, {"duration_sec"}),
        ("search", set(), {"results_count"}),
        ("click", {"product_id"}, {"position"}),
        ("cart_add", {"cart_id", "product_id", "variant_id"}, {"quantity"}),
    ],
)
def test_to_event(event_type: str, ids: set[str], ints: set[str]) -> None:
    doc = sample_event(event_type)
    event = to_event(doc)
    assert list(event) == list(doc)
    assert event["ts"] == datetime.fromisoformat(doc["ts"])
    assert type(event["meta"]["user_id"]) is Int64
    assert {key for key, value in event.items() if type(value) is Int64} == ids
    assert {key for key, value in event.items() if type(value) is int} == ints


@pytest.mark.db
def test_load_samples_twice(database: Database) -> None:
    manifest = json.loads((SAMPLES / "manifest.json").read_text())["counts"]
    for _ in range(2):
        counts = load(database, SAMPLES)
        assert [(n, e, a) for n, e, a in counts if e != a] == []
        assert {f"mongo/{n}": a for n, _, a in counts} == {k: v for k, v in manifest.items() if k.startswith("mongo/")}


@pytest.mark.db
def test_ids_match_mysql(loaded: Database) -> None:
    assert set(loaded.products.distinct("_id")) == {row["product_id"] for row in read_samples("mysql/product")}


@pytest.mark.db
@pytest.mark.parametrize(
    ("collection", "field", "bson_type"),
    [
        ("products", "_id", "long"),
        ("products", "category_id", "long"),
        ("products", "variants.variant_id", "long"),
        ("products", "base_price", "decimal"),
        ("products", "variants.price", "decimal"),
        ("products", "created_at", "date"),
        ("events", "_id", "objectId"),
        ("events", "ts", "date"),
        ("events", "meta.user_id", "long"),
        ("events", "product_id", "long"),
        ("events", "variant_id", "long"),
        ("events", "cart_id", "long"),
        ("events", "duration_sec", "int"),
        ("events", "quantity", "int"),
    ],
)
def test_stored_types(loaded: Database, collection: str, field: str, bson_type: str) -> None:
    present = loaded[collection].count_documents({field: {"$exists": True}})
    assert present > 0
    assert loaded[collection].count_documents({field: {"$type": bson_type}}) == present


@pytest.mark.db
def test_load_keeps_schema(loaded: Database) -> None:
    assert "validator" in loaded.products.options()
    assert "products_text" in loaded.products.index_information()
    assert "timeseries" in loaded.events.options()


@pytest.mark.db
def test_missing_schema_is_rejected() -> None:
    empty = mongo_db().client[f"{TEST_DB}_empty"]
    with pytest.raises(SystemExit, match="init.js"):
        load(empty, SAMPLES)
    assert empty.list_collection_names() == []
