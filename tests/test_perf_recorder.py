import pytest

from perf.recorder import recording
from queries.base import Cypher, MongoAggregate, MongoFind, Query, RedisCommands, Sql

CLASSES = [Sql, Cypher, RedisCommands, MongoFind, MongoAggregate]


@pytest.fixture(autouse=True)
def stub_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    for cls in CLASSES:
        monkeypatch.setattr(cls, "run", lambda self: [])


def fake_task() -> list:
    Sql("A").run()
    return MongoFind("c", {"_id": {"$in": [1]}}).run()


def test_records_queries_built_in_run() -> None:
    with recording() as recorded:
        fake_task()
    assert [q.source() for q in recorded] == ["A", 'db.c.find({"_id": {"$in": [1]}})']


def test_records_first_run_only() -> None:
    with recording() as recorded:
        fake_task()
    fake_task()
    fake_task()
    assert len(recorded) == 2


def test_restores_run_on_error() -> None:
    stub = Sql.run

    def failing_task() -> None:
        Sql("A").run()
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError), recording():
        failing_task()
    assert Sql.run is stub


def test_recorded_items_are_queries() -> None:
    with recording() as recorded:
        Cypher("RETURN 1").run()
        RedisCommands(["TIME"]).run()
        MongoAggregate("e", []).run()
    assert all(isinstance(q, Query) for q in recorded) and len(recorded) == 3
