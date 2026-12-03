from types import SimpleNamespace

from perf.render import parse_notes, queries_md, results_md
from tests.perf_factory import query_result, task_result

MANIFEST = {"now": "2026-12-02T19:01:58Z", "seed": 53001, "scale": 1.0}


def summary_row(markdown: str, task: int) -> str:
    return next(line for line in markdown.splitlines() if line.startswith(f"| {task} |"))


def test_results_md_summary_row() -> None:
    results = {
        "before": {1: task_result(1, "before", 120.0), 2: task_result(2, "before", 50.0), 5: task_result(5, "before", 2500.0)},
        "after": {1: task_result(1, "after", 30.0)},
    }
    markdown = results_md(results, MANIFEST)
    row = summary_row(markdown, 1)
    assert "120.0" in row and "30.0" in row and "-75%" in row
    assert summary_row(markdown, 2).count("–") >= 2
    assert "**2,500.0 > 2 s**" in summary_row(markdown, 5)
    assert "53001" in markdown


def test_parse_notes() -> None:
    text = "# Notes\n\nintro\n\n## Task 3\n\nRange scan.\nSecond line.\n\n## Task 12\n\nRewrite.\n"
    assert parse_notes(text) == {3: "Range scan.\nSecond line.", 12: "Rewrite."}


def test_results_md_includes_notes() -> None:
    markdown = results_md({"before": {3: task_result(3)}}, MANIFEST, {3: "Within noise."})
    section = markdown.split("## Task 3")[1]
    assert section.index("Within noise.") < section.index("### Before")


def test_results_md_embeds_charts() -> None:
    markdown = results_md({"before": {1: task_result(1)}}, MANIFEST)
    assert "![Runtime](charts/runtime.png)" in markdown
    assert "![Work examined](charts/examined.png)" in markdown


def test_results_md_plans_per_label() -> None:
    results = {
        "before": {7: task_result(7, "before", queries=[query_result("MySQL", True, 154881)])},
        "after": {7: task_result(7, "after", queries=[query_result("MySQL", False, 3001)])},
    }
    markdown = results_md(results, MANIFEST)
    assert "## Task 7: Active carts: last device, item count, total" in markdown
    assert "### Before" in markdown and "### After" in markdown
    assert "full scan" in markdown and "154,881 rows read" in markdown
    assert markdown.count("MySQL plan") == 2


def test_queries_md_cross_store() -> None:
    def run() -> list:
        return []

    module = SimpleNamespace(__doc__="Why this store.", run=run)
    two = task_result(3, queries=[query_result("MySQL"), query_result("MongoDB")], row_count=12)
    one = task_result(7, queries=[query_result("MySQL")], row_count=1)
    markdown = queries_md({"before": {3: two, 7: one}}, {3: module, 7: module})

    task3, task7 = markdown.split("## Task 7")
    assert task3.count("```sql") == 1 and task3.count("```javascript") == 1
    assert "```python" in task3 and "def run()" in task3
    assert "def run()" not in task7
    assert "Why this store." in task3
    assert "12 rows in total" in task3
    assert len([line for line in task3.splitlines() if line.startswith("| ") and "n\\|" in line]) == 10
    assert "1 row in total" in task7


def test_queries_md_prefers_after() -> None:
    module = SimpleNamespace(__doc__="d", run=lambda: [])
    results = {"before": {1: task_result(1, row_count=3)}, "after": {1: task_result(1, "after", row_count=5)}}
    assert "5 rows in total" in queries_md(results, {1: module})


def test_after_only_task_renders() -> None:
    module = SimpleNamespace(__doc__="d", run=lambda: [])
    results = {"before": {1: task_result(1)}, "after": {14: task_result(14, "after", row_count=2)}}
    assert "| 14 |" in results_md(results, MANIFEST)
    assert "2 rows in total" in queries_md(results, {1: module, 14: module})
