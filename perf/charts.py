from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.axes import Axes  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
import math  # noqa: E402

from matplotlib.ticker import FuncFormatter, NullFormatter  # noqa: E402

from perf.measure import TaskResult  # noqa: E402
from perf.render import LIMIT_MS, Results, tasks_in  # noqa: E402

BEFORE = "#84b9f3"
AFTER = "#1b64be"
JOIN = "#c2c2c2"
INK = "#191919"
MUTED = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"
DPI = 200
ROW_INCHES = 0.38
SHORT: dict[int, str] = {
    1: "Fashion products",
    2: "Sarah's last 5 viewed",
    3: "Low-stock variants",
    4: "Fashion: blue or size L",
    5: "Views per product",
    6: "Sarah's searches by time of day",
    7: "Active carts",
    8: "Sarah's orders",
    9: "Sarah's returns",
    10: "Days between Sarah's purchases",
    11: "Unconverted carts, 30 days",
    12: "Co-purchased with headphones",
    13: "Recency per user",
}
UNITS: dict[str, str] = {
    "MySQL": "rows read",
    "MongoDB": "docs examined (buckets for events)",
    "Neo4j": "db hits",
}

plt.rcParams.update({"font.family": "sans-serif", "font.size": 9, "text.color": INK, "axes.labelcolor": MUTED})


def label(task: int) -> str:
    return f"Task {task}: {SHORT.get(task, '')}"


def runtime_chart(results: Results, path: Path) -> Figure:
    tasks: list[int] = tasks_in(results)
    rows: list[tuple[int, float | None, float | None]] = [
        (task, _median(results, "before", task), _median(results, "after", task)) for task in tasks
    ]
    figure, ax = plt.subplots(figsize=(8, 1.2 + ROW_INCHES * len(tasks)), layout="constrained")
    _dumbbells(ax, rows, label_all=True, suffix=" ms")
    ax.axvline(LIMIT_MS, color=MUTED, linestyle="--", linewidth=1)
    ax.text(LIMIT_MS, len(tasks) - 0.5, "2 s limit ", color=MUTED, ha="right", va="bottom", fontsize=8)
    ax.set_xlim(*_decades([v for _, b, a in rows for v in (b, a) if v is not None] + [LIMIT_MS * 2]))
    ax.set_xlabel("median runtime, ms (log scale)")
    _legend(figure)
    figure.suptitle("Task runtime, median of 3 runs", x=0.02, ha="left", fontsize=11, color=INK)
    return _save(figure, path)


def examined_chart(results: Results, path: Path) -> Figure:
    panels: dict[str, list[tuple[int, float | None, float | None]]] = {}
    for store in UNITS:
        rows = [
            (task, _examined(results, "before", task, store), _examined(results, "after", task, store))
            for task in tasks_in(results)
        ]
        rows = [row for row in rows if row[1] is not None or row[2] is not None]
        if rows:
            panels[store] = rows
    heights: list[int] = [len(rows) + 1 for rows in panels.values()] or [1]
    figure, axes = plt.subplots(
        len(heights),
        1,
        figsize=(8, 1.0 + ROW_INCHES * sum(heights) + 0.5 * len(heights)),
        gridspec_kw={"height_ratios": heights},
        squeeze=False,
        layout="constrained",
    )
    for ax, (store, rows) in zip(axes[:, 0], panels.items()):
        _dumbbells(ax, rows, label_all=False, suffix="")
        ax.set_title(store, loc="left", fontsize=10, color=INK)
        ax.set_xlabel(f"{UNITS[store]} (log scale)")
    _legend(figure)
    figure.suptitle("Work the plan reports, before and after", x=0.02, ha="left", fontsize=11, color=INK)
    return _save(figure, path)


def render_charts(results: Results, out_dir: Path = Path("perf/charts")) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = [out_dir / "runtime.png", out_dir / "examined.png"]
    plt.close(runtime_chart(results, paths[0]))
    plt.close(examined_chart(results, paths[1]))
    return paths


def _median(results: Results, label_name: str, task: int) -> float | None:
    result: TaskResult | None = results.get(label_name, {}).get(task)
    return result.median_ms if result else None


def _examined(results: Results, label_name: str, task: int, store: str) -> float | None:
    result: TaskResult | None = results.get(label_name, {}).get(task)
    if result is None:
        return None
    counts: list[int] = [q.examined for q in result.queries if q.store == store and q.examined is not None]
    return float(sum(counts)) if sum(counts) > 0 else None


def _dumbbells(ax: Axes, rows: list[tuple[int, float | None, float | None]], label_all: bool, suffix: str) -> None:
    ys: list[int] = list(range(len(rows)))
    for y, (_, before, after) in zip(ys, rows):
        if before is not None and after is not None:
            ax.hlines(y, min(before, after), max(before, after), color=JOIN, linewidth=2, zorder=1)
    before_points = [(b, y) for y, (_, b, _) in zip(ys, rows) if b is not None]
    after_points = [(a, y) for y, (_, _, a) in zip(ys, rows) if a is not None]
    for points, color in ((before_points, BEFORE), (after_points, AFTER)):
        if points:
            ax.scatter([x for x, _ in points], [y for _, y in points], s=64, color=color, zorder=2, linewidths=0)
    for y, (_, before, after) in zip(ys, rows):
        value: float | None = after if after is not None else before
        changed: bool = before is not None and after is not None and round(before) != round(after)
        if value is not None and (label_all or changed):
            right: float = max(v for v in (before, after) if v is not None)
            ax.annotate(_number(value) + suffix, (right, y), xytext=(8, 0), textcoords="offset points", va="center", fontsize=8, color=INK)
    ax.set_xscale("log")
    ax.set_yticks(ys, [label(task) for task, _, _ in rows])
    ax.set_ylim(len(rows) - 0.4, -0.6)
    ax.xaxis.set_major_formatter(FuncFormatter(lambda x, _: _number(x)))
    ax.xaxis.set_minor_formatter(NullFormatter())
    ax.grid(axis="x", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    ax.tick_params(colors=MUTED, length=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(AXIS)
    if rows and not label_all:
        ax.set_xlim(*_decades([v for _, b, a in rows for v in (b, a) if v is not None]))


def _decades(values: list[float]) -> tuple[float, float]:
    positive: list[float] = [v for v in values if v > 0] or [1.0]
    low: int = math.floor(math.log10(min(positive)))
    high: int = max(math.ceil(math.log10(max(positive) * 3)), low + 1)
    return 10.0**low, 10.0**high


def _number(value: float) -> str:
    if value >= 100 or value == int(value):
        return f"{value:,.0f}"
    return f"{value:,.1f}"


def _legend(figure: Figure) -> None:
    handles = [
        Line2D([], [], marker="o", linestyle="", markersize=8, color=BEFORE, label="Before"),
        Line2D([], [], marker="o", linestyle="", markersize=8, color=AFTER, label="After"),
    ]
    figure.legend(handles=handles, loc="outside upper right", ncol=2, frameon=False, fontsize=9, labelcolor=MUTED)


def _save(figure: Figure, path: Path) -> Figure:
    figure.savefig(path, dpi=DPI, facecolor="white")
    return figure
