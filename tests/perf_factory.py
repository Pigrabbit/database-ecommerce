from perf.measure import QueryResult, TaskResult


def query_result(store: str = "MySQL", full_scan: bool = False, examined: int | None = 100) -> QueryResult:
    language: str = {"MySQL": "sql", "MongoDB": "javascript", "Neo4j": "cypher", "Redis": "text"}[store]
    unit: str = {"MySQL": "rows read", "MongoDB": "docs examined", "Neo4j": "db hits", "Redis": ""}[store]
    return QueryResult(store, language, f"{store} source", f"{store} plan", full_scan, examined, unit)


def task_result(
    task: int = 1,
    label: str = "before",
    median_ms: float = 10.0,
    queries: list[QueryResult] | None = None,
    row_count: int = 1,
) -> TaskResult:
    return TaskResult(
        task=task,
        label=label,
        measured_at="2026-12-03T10:00:00+00:00",
        index_state={},
        runs_ms=[median_ms, median_ms, median_ms],
        median_ms=median_ms,
        row_count=row_count,
        preview=[{"id": str(i), "name": f"n|{i}"} for i in range(min(row_count, 10))],
        queries=queries if queries is not None else [query_result()],
    )
