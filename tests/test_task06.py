from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from db import mongo_db
from queries import task06

CHICAGO = ZoneInfo("America/Chicago")
PERIODS = ["night", "morning", "afternoon", "evening"]


def search(term: str, ts: datetime, user_id: int = 1, kind: str = "search") -> dict:
    return {"ts": ts, "meta": {"user_id": user_id, "type": kind}, "term": term}


def days_ago(days: int) -> datetime:
    return datetime.now(UTC) - timedelta(days=days)


def run_on(docs: list[dict]) -> list[dict]:
    return list(mongo_db().aggregate([{"$documents": docs}, *task06.SEARCH_TERMS.pipeline]))


@pytest.mark.db
@pytest.mark.parametrize(
    ("period", "first", "last"),
    [
        ("night", time(0, 0), time(5, 59, 59)),
        ("morning", time(6, 0), time(11, 59, 59)),
        ("afternoon", time(12, 0), time(17, 59, 59)),
        ("evening", time(18, 0), time(23, 59, 59)),
    ],
)
def test_period_boundaries_in_chicago_time(period: str, first: time, last: time) -> None:
    day = days_ago(5).astimezone(CHICAGO).date()
    docs = [search("vase", datetime.combine(day, t, CHICAGO)) for t in (first, last)]
    expected = {"term": "vase", "frequency": 2} | {p: 2 if p == period else 0 for p in PERIODS}
    assert run_on(docs) == [expected]


@pytest.mark.db
def test_only_sarahs_searches_in_past_30_days() -> None:
    docs = [
        search("inside", days_ago(29)),
        search("outside", days_ago(31)),
        search("other user", days_ago(1), user_id=2),
        search("other type", days_ago(1), kind="view"),
    ]
    assert [row["term"] for row in run_on(docs)] == ["inside"]


@pytest.mark.db
def test_most_frequent_first_then_by_term() -> None:
    docs = [search(term, days_ago(1)) for term in ["vase", "dress", "skillet", "skillet"]]
    assert [(row["term"], row["frequency"]) for row in run_on(docs)] == [("skillet", 2), ("dress", 1), ("vase", 1)]


@pytest.mark.db
def test_loaded_searches() -> None:
    rows = task06.run()
    assert all(row["frequency"] == sum(row[p] for p in PERIODS) >= 1 for row in rows)
    assert len({row["term"] for row in rows}) == len(rows)
    keys = [(-row["frequency"], row["term"]) for row in rows]
    assert keys == sorted(keys)
