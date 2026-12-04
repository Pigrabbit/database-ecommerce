from pathlib import Path

import pytest

import matplotlib

matplotlib.use("Agg")

from matplotlib.collections import PathCollection  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from perf.charts import examined_chart, render_charts, runtime_chart  # noqa: E402
from tests.perf_factory import query_result, task_result  # noqa: E402

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def dots(figure: Figure) -> int:
    return sum(len(c.get_offsets()) for ax in figure.axes for c in ax.collections if isinstance(c, PathCollection))


def labels(ax) -> list[str]:
    return [label.get_text() for label in ax.get_yticklabels()]


def test_runtime_chart_writes_png(tmp_path: Path) -> None:
    results = {label: {t: task_result(t, label, 10.0 * t) for t in range(1, 14)} for label in ("before", "after")}
    path = tmp_path / "runtime.png"
    figure = runtime_chart(results, path)
    assert path.read_bytes().startswith(PNG_SIGNATURE)
    ticks = labels(figure.axes[0])
    assert len(ticks) == 13 and ticks[0].startswith("Task 1: ") and ticks[-1].startswith("Task 13: ")
    assert dots(figure) == 26


def test_runtime_chart_before_only(tmp_path: Path) -> None:
    results = {"before": {t: task_result(t, "before", 5.0) for t in (1, 2, 3)}}
    figure = runtime_chart(results, tmp_path / "runtime.png")
    assert dots(figure) == 3


def test_examined_chart_skips_redis(tmp_path: Path) -> None:
    two_store = [query_result("MySQL", examined=14804), query_result("MongoDB", examined=1146)]
    redis_only = [query_result("Redis", examined=None)]
    results = {
        "before": {3: task_result(3, queries=two_store), 9: task_result(9, queries=redis_only)},
        "after": {3: task_result(3, "after", queries=two_store), 9: task_result(9, "after", queries=redis_only)},
    }
    figure = examined_chart(results, tmp_path / "examined.png")
    panels = {ax.get_title(loc="left"): labels(ax) for ax in figure.axes}
    assert set(panels) == {"MySQL", "MongoDB"}
    assert all(ticks == [ticks[0]] and ticks[0].startswith("Task 3: ") for ticks in panels.values())


def test_render_charts(tmp_path: Path) -> None:
    results = {"before": {1: task_result(1, queries=[query_result("MongoDB")])}}
    paths = render_charts(results, tmp_path)
    assert [p.name for p in paths] == ["runtime.png", "examined.png"]
    assert all(p.read_bytes().startswith(PNG_SIGNATURE) for p in paths)


@pytest.mark.filterwarnings("error")
def test_examined_chart_zero_value(tmp_path: Path) -> None:
    empty = [query_result("MongoDB", examined=0)]
    results = {"before": {1: task_result(1, queries=empty)}, "after": {1: task_result(1, "after", queries=empty)}}
    examined_chart(results, tmp_path / "examined.png")
    assert (tmp_path / "examined.png").exists()


def test_runtime_chart_fits_slow_and_fast_tasks(tmp_path: Path) -> None:
    results = {"before": {1: task_result(1, "before", 12000.0)}, "after": {1: task_result(1, "after", 0.05)}}
    low, high = runtime_chart(results, tmp_path / "runtime.png").axes[0].get_xlim()
    assert low <= 0.05 and high >= 12000.0
