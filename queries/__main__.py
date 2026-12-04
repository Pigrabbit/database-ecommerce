import argparse
import importlib
import time
from types import ModuleType

from perf.measure import STORES, shorten, stringify
from perf.recorder import recording
from queries.base import Query

TASKS: list[int] = list(range(1, 14))
PREVIEW_ROWS = 10


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m queries",
        description="Run Part 2 tasks against the loaded databases and print each task's queries and results.",
    )
    parser.add_argument("tasks", nargs="*", type=int, choices=TASKS, metavar="TASK", help="task numbers 1-13, default all")
    parser.add_argument("--all", action="store_true", help=f"print every result row, not only the first {PREVIEW_ROWS}")
    args = parser.parse_args(argv)
    for task in args.tasks or TASKS:
        print(render(task, show_all=args.all))


def render(task: int, show_all: bool = False) -> str:
    module: ModuleType = importlib.import_module(f"queries.task{task:02d}")
    started: float = time.perf_counter()
    with recording() as recorded:
        rows: list[dict] = module.run()
    elapsed_ms: float = (time.perf_counter() - started) * 1000

    lines: list[str] = [f"=== Task {task} ===", (module.__doc__ or "").strip()]
    for query in unique(recorded):
        lines += ["", f"{STORES[type(query)][0]}:", query.source() if show_all else shorten(query.source())]
    shown: list[dict] = rows if show_all else rows[:PREVIEW_ROWS]
    lines += ["", *table(shown), "", f"{len(rows):,} {'row' if len(rows) == 1 else 'rows'} in {elapsed_ms:,.1f} ms", ""]
    return "\n".join(lines)


def unique(queries: list[Query]) -> list[Query]:
    seen: dict[str, Query] = {}
    for query in queries:
        seen.setdefault(query.source(), query)
    return list(seen.values())


def table(rows: list[dict]) -> list[str]:
    if not rows:
        return ["No rows."]
    headers: list[str] = list(rows[0])
    lines: list[str] = [" | ".join(headers)]
    for row in rows:
        lines.append(" | ".join(stringify(row.get(header)).replace("\n", " ") for header in headers))
    return lines


if __name__ == "__main__":
    main()
