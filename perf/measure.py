import gc
import importlib
import json
import re
import statistics
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from types import ModuleType

from bson import Decimal128, json_util

from perf.recorder import recording
from queries.base import Cypher, MongoAggregate, MongoFind, Query, RedisCommands, Sql

STORES: dict[type[Query], tuple[str, str]] = {
    Sql: ("MySQL", "sql"),
    MongoFind: ("MongoDB", "javascript"),
    MongoAggregate: ("MongoDB", "javascript"),
    Cypher: ("Neo4j", "cypher"),
    RedisCommands: ("Redis", "text"),
}
PRUNED_KEYS = {
    "serverInfo",
    "serverParameters",
    "command",
    "rejectedPlans",
    "allPlansExecution",
    "queryShapeHash",
    "planCacheKey",
    "planCacheShapeHash",
}
PREVIEW_ROWS = 10

_ITEM = r'(?:"[^"\n]*"|-?\d+(?:\.\d+)?)'
_LONG_LIST = re.compile(rf"\[(?:\s*{_ITEM}\s*,){{20,}}\s*{_ITEM}\s*\]")
_MYSQL_ACCESS = re.compile(
    r"-> (?:Table scan|(?:Single-row )?(?:[Cc]overing )?[Ii]ndex (?:range scan|scan|lookup)) on (\S+)"
    r".*\(actual time=\S+ rows=([\d.e+-]+) loops=(\d+)\)"
)
_MYSQL_FULL_SCAN = re.compile(r"-> (?:Table scan|(?:[Cc]overing )?[Ii]ndex scan) on (\S+)")


@dataclass
class QueryResult:
    store: str
    language: str
    source: str
    plan: str
    full_scan: bool
    examined: int | None
    examined_unit: str


@dataclass
class TaskResult:
    task: int
    label: str
    measured_at: str
    index_state: dict[str, bool]
    runs_ms: list[float]
    median_ms: float
    row_count: int
    preview: list[dict[str, str]]
    queries: list[QueryResult]


def measure(task: int, label: str, index_state: dict[str, bool], runs: int = 3) -> TaskResult:
    module: ModuleType = importlib.import_module(f"queries.task{task:02d}")
    runs_ms: list[float] = []
    rows: list[dict] = []
    recorded: list[Query] = []
    # Untimed warm-up: the first call in a process pays for connections and plan compilation, and recording patches Query.run.
    with recording() as recorded:
        module.run()
    for _ in range(runs):
        rows, elapsed = _timed(module)
        runs_ms.append(elapsed)
    return TaskResult(
        task=task,
        label=label,
        measured_at=datetime.now(UTC).isoformat(timespec="seconds"),
        index_state=index_state,
        runs_ms=runs_ms,
        median_ms=statistics.median(runs_ms),
        row_count=len(rows),
        preview=[{key: stringify(value) for key, value in row.items()} for row in rows[:PREVIEW_ROWS]],
        queries=[_explain(query) for query in _unique(recorded)],
    )


def _timed(module: ModuleType) -> tuple[list[dict], float]:
    # Like timeit: collect first and keep the collector off while timing, so a full collection of the
    # harness's own objects (about 100,000 with matplotlib loaded, ~18 ms) does not land inside one run.
    gc.collect()
    gc.disable()
    try:
        start: float = time.perf_counter()
        rows: list[dict] = module.run()
        return rows, (time.perf_counter() - start) * 1000
    finally:
        gc.enable()


def _unique(queries: list[Query]) -> list[Query]:
    seen: dict[str, Query] = {}
    for query in queries:
        seen.setdefault(query.source(), query)
    return list(seen.values())


def _explain(query: Query) -> QueryResult:
    store, language = STORES[type(query)]
    raw: str = query.explain()
    plan: str = prune_mongo_plan(raw) if store == "MongoDB" else raw
    count, unit = examined(query, raw)
    return QueryResult(store, language, shorten(query.source()), shorten(plan), is_full_scan(query, raw), count, unit)


def shorten(text: str, keep: int = 5) -> str:
    def collapse(match: re.Match) -> str:
        items: list[str] = re.findall(_ITEM, match.group(0))
        return "[" + ", ".join(items[:keep]) + f", … {len(items) - keep:,} more]"

    return _LONG_LIST.sub(collapse, text)


def prune_mongo_plan(plan: str) -> str:
    def prune(value: object) -> object:
        if isinstance(value, dict):
            return {key: prune(item) for key, item in value.items() if key not in PRUNED_KEYS}
        if isinstance(value, list):
            return [prune(item) for item in value]
        return value

    return json_util.dumps(prune(json_util.loads(plan)), indent=2)


def is_full_scan(query: Query, plan: str) -> bool:
    if isinstance(query, Sql):
        lines: list[str] = plan.splitlines()
        return any(
            (match := _MYSQL_FULL_SCAN.search(line)) and match.group(1) != "<temporary>" and not _materialized(lines, i)
            for i, line in enumerate(lines)
        )
    if isinstance(query, (MongoFind, MongoAggregate)):
        return "COLLSCAN" in plan
    if isinstance(query, Cypher):
        return "AllNodesScan" in plan or "NodeByLabelScan" in plan
    return False


def examined(query: Query, plan: str) -> tuple[int | None, str]:
    if isinstance(query, Sql):
        lines: list[str] = plan.splitlines()
        total: float = 0
        for i, line in enumerate(lines):
            match = _MYSQL_ACCESS.search(line)
            if match and match.group(1) != "<temporary>" and not _materialized(lines, i):
                total += float(match.group(2)) * int(match.group(3))
        return round(total), "rows read"
    if isinstance(query, (MongoFind, MongoAggregate)):
        return sum(_docs_examined(json_util.loads(plan))), "docs examined"
    if isinstance(query, Cypher):
        match = re.search(r"Total database accesses: (\d+)", plan)
        return (int(match.group(1)) if match else None), "db hits"
    return None, ""


def _materialized(lines: list[str], i: int) -> bool:
    return i + 1 < len(lines) and lines[i + 1].strip().startswith("-> Materialize")


def _docs_examined(value: object) -> list[int]:
    if isinstance(value, dict):
        own: list[int] = [int(value["executionStats"].get("totalDocsExamined", 0))] if isinstance(value.get("executionStats"), dict) else []
        return own + [n for key, item in value.items() if key != "executionStats" for n in _docs_examined(item)]
    if isinstance(value, list):
        return [n for item in value for n in _docs_examined(item)]
    return []


def stringify(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, Decimal128):
        return str(value.to_decimal())
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, (Decimal, date)):
        return str(value)
    if isinstance(value, (dict, list)):
        return json.dumps(value, default=_json_default, ensure_ascii=False)
    return str(value)


def _json_default(value: object) -> str:
    return stringify(value)
