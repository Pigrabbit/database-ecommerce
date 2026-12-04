from pathlib import Path

from perf.store import load_all, save
from tests.perf_factory import query_result, task_result


def test_roundtrip(tmp_path: Path) -> None:
    result = task_result(task=3, queries=[query_result("MySQL", True), query_result("MongoDB")])
    save(result, tmp_path)
    assert load_all(tmp_path) == {"before": {3: result}}


def test_partial_run_keeps_other_tasks(tmp_path: Path) -> None:
    save(task_result(task=1), tmp_path)
    save(task_result(task=3, median_ms=10.0), tmp_path)
    save(task_result(task=3, median_ms=4.0), tmp_path)
    before = load_all(tmp_path)["before"]
    assert sorted(before) == [1, 3]
    assert before[3].median_ms == 4.0


def test_load_all_empty(tmp_path: Path) -> None:
    assert load_all(tmp_path / "missing") == {}
