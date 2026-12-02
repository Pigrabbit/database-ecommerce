from datetime import UTC, datetime

import pytest

from queries import task02
from queries.base import MongoFind, RedisCommands


def test_parses_scores_and_joins_names(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[list[str]] = []

    def redis_run(query: RedisCommands) -> list:
        sent.append(query.commands)
        return [(1796000000, 0)] if query.commands == ["TIME"] else [[["5", 1795999000.0], ["1", 1795990000.0]]]

    monkeypatch.setattr(RedisCommands, "run", redis_run)
    monkeypatch.setattr(MongoFind, "run", lambda self: [{"_id": 1, "name": "Dress"}, {"_id": 5, "name": "Book"}])
    assert task02.run() == [
        {"product_id": 5, "name": "Book", "viewed_at": datetime.fromtimestamp(1795999000, UTC)},
        {"product_id": 1, "name": "Dress", "viewed_at": datetime.fromtimestamp(1795990000, UTC)},
    ]
    assert sent[1] == [f"ZRANGE recent:1 +inf ({1796000000 - 180 * 86400} BYSCORE REV LIMIT 0 5 WITHSCORES"]


@pytest.mark.db
def test_sarah_last_five() -> None:
    rows = task02.run()
    if not rows:
        pytest.skip("no data loaded")
    now = datetime.fromtimestamp(int(RedisCommands(["TIME"]).run()[0][0]), UTC)
    assert len(rows) == 5
    times = [row["viewed_at"] for row in rows]
    assert times == sorted(times, reverse=True)
    assert all((now - t).total_seconds() < 180 * 86400 and t <= now for t in times)
    assert len({row["product_id"] for row in rows}) == 5
    assert all(row["name"] for row in rows)
