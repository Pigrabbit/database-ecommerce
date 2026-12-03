import argparse
import importlib
import json
import sys
from pathlib import Path
from types import ModuleType

from perf.charts import render_charts
from perf.indexes import status as index_status
from perf.measure import measure
from perf.render import parse_notes, queries_md, results_md
from perf.store import load_all, save

ROOT = Path(__file__).resolve().parent.parent


def parse_tasks(text: str | None) -> list[int]:
    if text:
        return [int(part) for part in text.split(",")]
    return sorted(int(path.stem.removeprefix("task")) for path in (ROOT / "queries").glob("task*.py"))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m perf", description="Time every task and record its query plans.")
    parser.add_argument("--label", choices=["before", "after"], default="before")
    parser.add_argument("--tasks", help="comma-separated task numbers, default all")
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args(argv)

    state: dict[str, bool] = index_status()
    if args.label == "before" and any(state.values()):
        sys.exit(f"perf indexes are applied ({', '.join(n for n, on in state.items() if on)}): run `python -m perf.indexes drop` first")
    if args.label == "after" and not all(state.values()):
        sys.exit(f"perf indexes are missing ({', '.join(n for n, on in state.items() if not on)}): run `python -m perf.indexes apply` first")

    for task in parse_tasks(args.tasks):
        result = measure(task, args.label, state, args.runs)
        save(result)
        print(f"task {task:2d}  {result.median_ms:9.1f} ms  {result.row_count:7,} rows")
    render()


def render() -> None:
    results = load_all()
    manifest_path: Path = ROOT / "data" / "manifest.json"
    manifest: dict = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    modules: dict[int, ModuleType] = {
        task: importlib.import_module(f"queries.task{task:02d}") for by_task in results.values() for task in by_task
    }
    render_charts(results, ROOT / "perf" / "charts")
    notes_path: Path = ROOT / "perf" / "notes.md"
    notes: dict[int, str] = parse_notes(notes_path.read_text()) if notes_path.exists() else {}
    (ROOT / "perf" / "results.md").write_text(results_md(results, manifest, notes))
    (ROOT / "docs" / "queries.md").write_text(queries_md(results, modules))


if __name__ == "__main__":
    main()
