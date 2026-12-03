import statistics
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from bson import Decimal128, json_util

from perf import measure as measure_module
from perf.measure import examined, is_full_scan, measure, prune_mongo_plan, shorten, stringify
from queries.base import Cypher, MongoFind, RedisCommands, Sql

SQL = Sql("SELECT 1")
MONGO = MongoFind("c", {})
CYPHER = Cypher("RETURN 1")
REDIS = RedisCommands(["TIME"])

MYSQL_PLAN = """-> Sort: c.cart_id  (actual time=23.9..24 rows=3001 loops=1)
    -> Table scan on <temporary>  (actual time=23..23.1 rows=3001 loops=1)
        -> Nested loop left join  (cost=142166 rows=97065) (actual time=0.27..19.5 rows=8440 loops=1)
            -> Table scan on c  (cost=13563 rows=134429) (actual time=0.257..10.5 rows=138008 loops=1)
            -> Index lookup on ci using PRIMARY (cart_id=c.cart_id)  (cost=1.9 rows=2.17) (actual time=456e-6..599e-6 rows=2.81 loops=3001)"""

CTE_PLAN = """-> Table scan on purchases  (cost=1.07..3.29 rows=7) (actual time=0.551..0.551 rows=6 loops=1)
    -> Materialize CTE purchases  (cost=0.7..0.7 rows=7) (actual time=0.55..0.55 rows=6 loops=1)
        -> Index lookup on orders using fk_orders_user (user_id=1)  (cost=2.04 rows=7) (actual time=0.0113..0.0122 rows=7 loops=1)"""


def test_shorten_number_list() -> None:
    assert shorten("[" + ", ".join(map(str, range(1, 1338))) + "]") == "[1, 2, 3, 4, 5, … 1,332 more]"
    twenty = "[" + ", ".join(map(str, range(20))) + "]"
    assert shorten(twenty) == twenty


def test_shorten_string_list() -> None:
    bounds = "[\n" + ",\n".join(f'  "[{i}, {i}]"' for i in range(1, 31)) + "\n]"
    assert shorten(f'"_id": {bounds}') == '"_id": ["[1, 1]", "[2, 2]", "[3, 3]", "[4, 4]", "[5, 5]", … 25 more]'


def test_prune_mongo_plan() -> None:
    plan = {
        "serverInfo": {"host": "x"},
        "queryPlanner": {"winningPlan": {"stage": "IXSCAN"}, "inner": {"rejectedPlans": [1]}},
        "executionStats": {"totalDocsExamined": 7},
    }
    pruned = json_util.loads(prune_mongo_plan(json_util.dumps(plan)))
    assert "serverInfo" not in pruned
    assert "rejectedPlans" not in pruned["queryPlanner"]["inner"]
    assert pruned["executionStats"]["totalDocsExamined"] == 7


def test_full_scan_mysql() -> None:
    assert is_full_scan(SQL, "-> Table scan on c  (cost=1)")
    assert not is_full_scan(SQL, "-> Table scan on <temporary>  (cost=1)")
    assert not is_full_scan(SQL, "-> Index lookup on o using fk_orders_user (user_id=1)")
    assert is_full_scan(SQL, "-> Covering index scan on u using PRIMARY  (cost=1)")


def test_full_scan_skips_materialized_cte() -> None:
    assert not is_full_scan(SQL, CTE_PLAN)


def test_full_scan_mongo_neo4j_redis() -> None:
    assert is_full_scan(MONGO, '{"stage": "COLLSCAN"}')
    assert not is_full_scan(MONGO, '{"stage": "IXSCAN"}')
    assert is_full_scan(CYPHER, "| +NodeByLabelScan | 3 |")
    assert not is_full_scan(CYPHER, "| +NodeUniqueIndexSeek | 12 |")
    assert not is_full_scan(REDIS, "COLLSCAN Table scan on x")


def test_examined_mysql() -> None:
    assert examined(SQL, MYSQL_PLAN) == (138008 + round(2.81 * 3001), "rows read")
    assert examined(SQL, CTE_PLAN) == (7, "rows read")


def test_examined_mongo_neo4j_redis() -> None:
    plan = json_util.dumps({"stages": [{"$cursor": {"executionStats": {"totalDocsExamined": 168260}}}, {"$unionWith": {"executionStats": {"totalDocsExamined": 5500}}}]})
    assert examined(MONGO, plan) == (173760, "docs examined")
    assert examined(CYPHER, "Total database accesses: 2552825, total allocated memory: 1") == (2552825, "db hits")
    assert examined(REDIS, "TIME → O(1)") == (None, "")


def test_examined_mongo_counts_each_cursor_once() -> None:
    stats = {"totalDocsExamined": 65630, "executionStages": {"inputStage": {"totalDocsExamined": 65630}}}
    plan = json_util.dumps({"stages": [{"$cursor": {"executionStats": stats}}, {"$unionWith": {"pipeline": [{"$cursor": {"executionStats": {"totalDocsExamined": 5500}}}]}}]})
    assert examined(MONGO, plan) == (71130, "docs examined")


def test_preview_stringifies_values() -> None:
    assert stringify(Decimal("1.50")) == "1.50"
    assert stringify(datetime(2026, 12, 2, 1, 2, 3)) == "2026-12-02 01:02:03"
    assert stringify(Decimal128("2.00")) == "2.00"
    assert stringify({"size": "L"}) == '{"size": "L"}'
    assert stringify(None) == ""
    assert stringify([{"unit_price": Decimal("9.99")}]) == '[{"unit_price": "9.99"}]'


def test_measure_fake_task(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [{"id": i} for i in range(12)]
    monkeypatch.setattr(Sql, "run", lambda self: rows)
    monkeypatch.setattr(Sql, "explain", lambda self: "-> Table scan on t  (actual time=0..1 rows=12 loops=1)")
    calls: list[int] = []
    fake = SimpleNamespace(run=lambda: calls.append(1) or SQL.run())
    monkeypatch.setattr(measure_module.importlib, "import_module", lambda name: fake)

    result = measure(7, "before", {"idx": False})

    assert len(result.runs_ms) == 3 and len(calls) == 4  # one untimed warm-up
    assert result.median_ms == statistics.median(result.runs_ms)
    assert result.row_count == 12
    assert len(result.preview) == 10 and result.preview[0] == {"id": "0"}
    assert [(q.store, q.full_scan, q.examined) for q in result.queries] == [("MySQL", True, 12)]
    assert result.task == 7 and result.label == "before" and result.index_state == {"idx": False}


@pytest.mark.db
def test_measure_task03() -> None:
    result = measure(3, "t", {}, runs=1)
    if not result.row_count:
        pytest.skip("no data loaded")
    assert [q.store for q in result.queries] == ["MySQL", "MongoDB"]
    assert "… " in result.queries[1].source and "more]" in result.queries[1].source
