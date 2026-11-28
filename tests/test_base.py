import pytest

from queries.base import Cypher, MongoAggregate, MongoFind, RedisCommands, Sql


@pytest.mark.db
def test_sql() -> None:
    query = Sql("SELECT 1 AS one")
    assert query.run() == [{"one": 1}]
    assert "->" in query.explain()


@pytest.mark.db
def test_cypher() -> None:
    query = Cypher("RETURN 1 AS one")
    assert query.run() == [{"one": 1}]
    assert "ProduceResults" in query.explain()


@pytest.mark.db
def test_redis_commands() -> None:
    query = RedisCommands(["ECHO hi"])
    assert query.run() == ["hi"]
    assert query.explain() == "ECHO hi → O(1)"


@pytest.mark.db
def test_mongo_find() -> None:
    query = MongoFind("_smoke", {})
    assert query.run() == []
    assert "queryPlanner" in query.explain()


@pytest.mark.db
def test_mongo_aggregate() -> None:
    query = MongoAggregate("_smoke", [{"$match": {}}])
    assert query.run() == []
    assert query.explain()


def test_source_renders_store_syntax() -> None:
    assert Sql("\n SELECT 1\n").source() == "SELECT 1"
    assert Cypher("RETURN 1").source() == "RETURN 1"
    assert RedisCommands(["GET a", "GET b"]).source() == "GET a\nGET b"
    assert (
        MongoFind("products", {"active": True, "tag": None}, {"name": 1}, sort=[("name", 1)], limit=5).source()
        == 'db.products.find({"active": true, "tag": null}, {"name": 1}).sort({"name": 1}).limit(5)'
    )
    assert MongoFind("products", {}).source() == "db.products.find({})"
    assert MongoAggregate("events", [{"$match": {}}]).source().startswith('db.events.aggregate([\n  {\n    "$match"')
