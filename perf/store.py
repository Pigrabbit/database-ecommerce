import json
from dataclasses import asdict
from pathlib import Path

from perf.measure import QueryResult, TaskResult

RUNS = Path(__file__).resolve().parent / "runs"


def save(result: TaskResult, root: Path = RUNS) -> Path:
    path: Path = root / result.label / f"task{result.task:02d}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(result), indent=2, ensure_ascii=False) + "\n")
    return path


def load_all(root: Path = RUNS) -> dict[str, dict[int, TaskResult]]:
    results: dict[str, dict[int, TaskResult]] = {}
    for path in sorted(root.glob("*/task*.json")):
        data: dict = json.loads(path.read_text())
        data["queries"] = [QueryResult(**query) for query in data["queries"]]
        result = TaskResult(**data)
        results.setdefault(result.label, {})[result.task] = result
    return results
