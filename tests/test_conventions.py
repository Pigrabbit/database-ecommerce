import importlib
from pathlib import Path

import pytest

from queries.base import Query

TASKS = sorted(p.stem for p in (Path(__file__).resolve().parent.parent / "queries").glob("task*.py"))


@pytest.mark.parametrize("task", TASKS)
def test_task_follows_convention(task: str) -> None:
    module = importlib.import_module(f"queries.{task}")
    assert callable(getattr(module, "run", None)), f"{task} has no run()"
    assert any(isinstance(value, Query) for value in vars(module).values()), f"{task} has no Query constant"
