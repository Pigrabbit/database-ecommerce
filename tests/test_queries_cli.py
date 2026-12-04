import re

import pytest

import queries.__main__ as cli
from queries.base import Sql


def test_runs_given_tasks_in_order(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(cli, "render", lambda task, show_all=False: f"task {task} all={show_all}")
    cli.main(["12", "3", "--all"])
    assert capsys.readouterr().out.splitlines() == ["task 12 all=True", "task 3 all=True"]


def test_defaults_to_every_task(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(cli, "render", lambda task, show_all=False: str(task))
    cli.main([])
    assert capsys.readouterr().out.split() == [str(n) for n in range(1, 14)]


def test_rejects_unknown_task() -> None:
    with pytest.raises(SystemExit):
        cli.main(["14"])


def test_unique_keeps_first_of_each_source() -> None:
    first, again, other = Sql("SELECT 1"), Sql("SELECT 1"), Sql("SELECT 2")
    assert cli.unique([first, again, other]) == [first, other]


def test_table() -> None:
    assert cli.table([]) == ["No rows."]
    assert cli.table([{"id": 1, "name": None}, {"id": 2, "name": "a\nb"}]) == ["id | name", "1 | ", "2 | a b"]


@pytest.mark.db
def test_render_task_shows_query_and_rows() -> None:
    text = cli.render(10)
    assert text.startswith("=== Task 10 ===")
    assert "MySQL:" in text
    # CI does not load data, so check the summary line, not a row count.
    assert re.search(r"\n\d[\d,]* rows? in [\d,.]+ ms\n$", text)
