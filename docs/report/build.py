"""Assemble docs/report/report.md from the section files and the perf runs.

Run from the repository root: `uv run python docs/report/build.py`.
Edit the section files (and perf/notes.md, docs/CITATIONS.md), not report.md.
"""

import importlib
import inspect
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from perf.measure import QueryResult, TaskResult  # noqa: E402
from perf.render import _change, _ms, _query_heading, _table, parse_notes, title  # noqa: E402
from perf.store import load_all  # noqa: E402

REPORT_DIR = ROOT / "docs" / "report"
OUT = REPORT_DIR / "report.md"
GITHUB = "https://github.com/Pigrabbit/database-ecommerce"
TASKS = range(1, 14)
CELL_LIMIT = 100
MYSQL_PLAN_LINES = 12
TITLE = (
    "# E-Commerce Polyglot Database: Final Report\n\n"
    "MPCS 53001 Databases, Autumn 2026\n\n"
    "**Group 9:** Donghyuk Kang, Ryan Hsu, Sean Neiza\n"
)

PART1 = [
    "1-1-database-choice.md",
    "erd.md",
    "1-3-varying-attributes.md",
    "1-4-session-management.md",
    "1-5-denormalization.md",
    "1-6-data-flow.md",
    "1-7-challenges.md",
    "1-8-in-memory-storage.md",
    "1-9-behavior-tracking.md",
    "1-10-graph-model.md",
]

_FENCE = re.compile(r"^(```|~~~)")
_LINK = re.compile(r"(!?)\[([^\]]*)\]\(([^)\s]+)\)")
_COST = re.compile(r"\(cost=[^)]*\) ")
_SHORTENED = re.compile(r", … [\d,]+ more\]")  # perf.measure.shorten output is not valid JSON


def main() -> None:
    results = load_all()
    parts: list[str] = [
        section("0-intro.md"),
        "# Part 1: Database design\n",
        *(section(name, demote=1) for name in PART1),
        part2(results),
        "# Part 3: Data generation and performance evaluation\n",
        section("data.md", demote=1),
        part3(results),
        section("4-contributions.md"),
        citations(),
    ]
    body: str = "\n".join(part.rstrip() + "\n" for part in parts)
    OUT.write_text(f"{TITLE}\n{toc(body)}\n{body}")
    print(f"wrote {OUT.relative_to(ROOT)}")


# Sections


def section(name: str, demote: int = 0) -> str:
    path: Path = REPORT_DIR / name
    return rewrite_links(demote_headings(path.read_text(), demote), path.parent)


def demote_headings(text: str, levels: int) -> str:
    if not levels:
        return text
    lines: list[str] = []
    fenced = False
    for line in text.splitlines():
        if _FENCE.match(line):
            fenced = not fenced
        elif not fenced and line.startswith("#"):
            line = "#" * levels + line
        lines.append(line)
    return "\n".join(lines) + "\n"


def rewrite_links(text: str, source_dir: Path) -> str:
    """Repository links become GitHub URLs so they work in the PDF; images stay relative to the report."""

    def replace(match: re.Match) -> str:
        bang, label, target = match.groups()
        if re.match(r"^[a-z]+:", target) or target.startswith("#"):
            return match.group(0)
        path_part, _, anchor = target.partition("#")
        resolved: Path = (source_dir / path_part).resolve()
        if not resolved.is_relative_to(ROOT):
            return match.group(0)
        if bang:
            return f"![{label}]({os.path.relpath(resolved, REPORT_DIR)})"
        kind: str = "tree" if resolved.is_dir() else "blob"
        url: str = f"{GITHUB}/{kind}/main/{resolved.relative_to(ROOT).as_posix()}"
        return f"[{label}]({url}{'#' + anchor if anchor else ''})"

    lines: list[str] = []
    fenced = False
    for line in text.splitlines():
        if _FENCE.match(line):
            fenced = not fenced
        lines.append(line if fenced else _LINK.sub(replace, line))
    return "\n".join(lines) + "\n"


def toc(body: str) -> str:
    entries: list[str] = []
    fenced = False
    for line in body.splitlines():
        if _FENCE.match(line):
            fenced = not fenced
        elif not fenced and (match := re.match(r"^(#{1,2}) (.+)$", line)):
            entries.append(("  " if len(match.group(1)) == 2 else "") + f"- {match.group(2)}")
    return "## Contents\n\n" + "\n".join(entries) + "\n"


# Part 2


def part2(results: dict[str, dict[int, TaskResult]]) -> str:
    text: str = (REPORT_DIR / "2-queries.md").read_text()
    intro: str = re.split(r"^## Task \d+\s*$", text, flags=re.MULTILINE)[0]
    notes: dict[int, str] = parse_notes(text)
    blocks: list[str] = [rewrite_links(intro, REPORT_DIR)]
    for task in TASKS:
        after: TaskResult = results["after"][task]
        before: TaskResult = results["before"][task]
        module = importlib.import_module(f"queries.task{task:02d}")
        lines: list[str] = [f"## {title(task)}", "", (module.__doc__ or "").strip()]
        for query in after.queries:
            lines += ["", f"**{query.store}**", "", f"```{query.language}", query.source, "```"]
        if len(after.queries) > 1:
            lines += ["", "**Application code** (`run()`)", "", "```python", inspect.getsource(module.run).rstrip(), "```"]
        lines += ["", "**Result**", "", *_table([truncated(row) for row in after.preview])]
        shown: str = f"First {len(after.preview)} of " if after.row_count > len(after.preview) else ""
        lines += ["", f"{shown}{after.row_count:,} {'row' if after.row_count == 1 else 'rows'}."]
        lines += ["", notes.get(task, "")]
        lines += [
            "",
            f"**Runtime:** {_ms(after)} ms (median of 3; {_ms(before)} ms before optimization). "
            f"Plans: Part 3, Task {task}.",
        ]
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def truncated(row: dict[str, str]) -> dict[str, str]:
    return {key: value if len(value) <= CELL_LIMIT else value[: CELL_LIMIT - 1] + "…" for key, value in row.items()}


# Part 3


def part3(results: dict[str, dict[int, TaskResult]]) -> str:
    notes_text: str = (ROOT / "perf" / "notes.md").read_text()
    notes: dict[int, str] = parse_notes(notes_text)
    workload: str = re.search(r"^## Workload classification\n(.*?)(?=^## Task)", notes_text, re.MULTILINE | re.DOTALL).group(1)
    lines: list[str] = [section("3-performance.md", demote=1).rstrip()]
    lines += ["", "### Results", "", *summary_table(results)]
    lines += ["", "![Runtime before and after](../../perf/charts/runtime.png)"]
    lines += ["", "![Work examined before and after](../../perf/charts/examined.png)"]
    lines += ["", "### Workload classification", "", demote_headings(workload.strip(), 2).rstrip()]
    for task in TASKS:
        before: TaskResult = results["before"][task]
        after: TaskResult = results["after"][task]
        lines += ["", f"### {title(task)}", ""]
        lines += [f"Before {_ms(before)} ms, after {_ms(after)} ms ({_change(before, after)}).", ""]
        lines += [rewrite_links(notes.get(task, ""), ROOT / "perf").strip()]
        lines += plans(before, after)
    return "\n".join(lines) + "\n"


def summary_table(results: dict[str, dict[int, TaskResult]]) -> list[str]:
    lines: list[str] = ["| Task | Stores | Rows | Before (ms) | After (ms) | Change |", "|---|---|---:|---:|---:|---:|"]
    for task in TASKS:
        before, after = results["before"][task], results["after"][task]
        stores: str = ", ".join(dict.fromkeys(query.store for query in after.queries))
        lines.append(f"| {task} | {stores} | {after.row_count:,} | {_ms(before)} | {_ms(after)} | {_change(before, after)} |")
    return lines


def plans(before: TaskResult, after: TaskResult) -> list[str]:
    lines: list[str] = []
    for i, query_after in enumerate(after.queries):
        query_before: QueryResult | None = before.queries[i] if i < len(before.queries) else None
        excerpt_after: str = excerpt(query_after)
        if query_before is None or shape(excerpt(query_before)) == shape(excerpt_after):
            lines += ["", f"Plan, same before and after: {_query_heading(query_after)}", "", "```text", excerpt_after, "```"]
            continue
        if shape(query_before.source) != shape(query_after.source):
            lines += ["", "Query before the rewrite:", "", f"```{query_before.language}", query_before.source, "```"]
        lines += ["", f"Plan before: {_query_heading(query_before)}", "", "```text", excerpt(query_before), "```"]
        lines += ["", f"Plan after: {_query_heading(query_after)}", "", "```text", excerpt_after, "```"]
    return lines


def shape(text: str) -> str:
    """A plan or query without its numbers: timings, row counts, and timestamps change from run to run."""
    return re.sub(r"\d[\d.e+-]*", "N", re.sub(r"\(actual time=[^)]*\)", "", text))


def excerpt(query: QueryResult) -> str:
    if query.store == "MySQL":
        return mysql_excerpt(query.plan)
    if query.store == "MongoDB":
        return mongo_excerpt(query.plan)
    if query.store == "Neo4j":
        return neo4j_excerpt(query.plan)
    return query.plan


def mysql_excerpt(plan: str) -> str:
    lines: list[str] = [_COST.sub("", line) for line in plan.splitlines() if line.strip()]
    kept: list[str] = lines[:MYSQL_PLAN_LINES]
    if len(lines) > MYSQL_PLAN_LINES:
        kept.append(f"… {len(lines) - MYSQL_PLAN_LINES} more lines")
    return "\n".join(kept)


def mongo_excerpt(plan: str) -> str:
    data: object = json.loads(_SHORTENED.sub("]", plan))
    lines: list[str] = []
    if isinstance(data, dict) and "stages" in data:
        lines.append("pipeline: " + " → ".join(next(iter(stage)) for stage in data["stages"]))
    for planner in _find(data, "winningPlan"):
        namespace: str = planner.get("namespace", "").removeprefix("ecommerce.")
        lines.append(f"{namespace}: {_chain(planner['winningPlan'])}")
    stats: list[dict] = [node for node in _find(data, "totalDocsExamined") if "nReturned" in node]
    if stats:
        totals: dict[str, int] = {key: sum(node.get(key, 0) for node in stats) for key in ("nReturned", "totalKeysExamined", "totalDocsExamined")}
        lines.append(", ".join(f"{key} {value:,}" for key, value in totals.items()))
    return "\n".join(lines)


def _find(value: object, key: str) -> list[dict]:
    found: list[dict] = []
    if isinstance(value, dict):
        if key in value:
            found.append(value)
        for child in value.values():
            found += _find(child, key)
    elif isinstance(value, list):
        for child in value:
            found += _find(child, key)
    return found


def _chain(node: dict) -> str:
    node = node.get("queryPlan", node)
    stages: list[str] = []
    while node:
        stage: str = node.get("stage", "?")
        if node.get("indexName"):
            stage += f" ({node['indexName']})"
        stages.append(stage)
        node = node.get("inputStage") or next(iter(node.get("inputStages") or []), None)
    return " > ".join(stages)


def neo4j_excerpt(plan: str) -> str:
    rows: list[tuple[str, str, str, str]] = []
    total: str = ""
    for line in plan.splitlines():
        if line.startswith("| +"):
            cells: list[str] = [cell.strip() for cell in line.strip("|").split("|")]
            details: str = cells[2] if len(cells[2]) <= 60 else cells[2][:59] + "…"
            rows.append((cells[0].lstrip("+"), details, cells[4], cells[5]))
        elif line.startswith("Total database accesses"):
            total = line.strip()
    header = ("Operator", "Details", "Rows", "DB Hits")
    widths: list[int] = [max(len(row[i]) for row in [header, *rows]) for i in range(4)]
    lines: list[str] = ["  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)).rstrip() for row in [header, *rows]]
    return "\n".join([*lines, "", total])


# Citations


def citations() -> str:
    intro: str = section("5-citations.md").rstrip()
    lines: list[str] = [intro]
    for line in (ROOT / "docs" / "CITATIONS.md").read_text().splitlines():
        if not re.match(r"^\| \d+ \|", line):
            continue
        number, date, who, source, used_for, learned, take = (
            cell.strip() for cell in re.split(r"(?<!\\)\|", line)[1:-1]
        )
        lines += [
            "",
            f"**[{number}] {source}**  ",
            f"{date}, {who}. Used for: {used_for}",
            "",
            f"- *What we learned:* {learned}",
            f"- *Our take:* {take}",
        ]
    return rewrite_links("\n".join(lines), ROOT / "docs") + "\n"


if __name__ == "__main__":
    main()
