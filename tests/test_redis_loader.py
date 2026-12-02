from collections.abc import Iterator
from pathlib import Path

import pytest
from redis import Redis

from db import redis_client
from loaders.redis import RECENT_WINDOW_S, load, recent_commands, session_commands

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "generator" / "samples"
EVENTS = SAMPLES / "mongo" / "events.jsonl"
TEST_DB = 15  # the loader's real keys live in DB 0


@pytest.fixture(scope="module")
def r() -> Iterator[Redis]:
    pool = redis_client().connection_pool.connection_kwargs
    client = Redis(host=pool["host"], port=pool["port"], db=TEST_DB, decode_responses=True)
    client.flushdb()
    yield client
    client.flushdb()


def test_recent_keeps_latest_view_in_window() -> None:
    # Sarah viewed product 2 in April and again in November; only the November view counts.
    now = 1795996800  # 2026-11-30T00:00:00Z
    users, commands = recent_commands(EVENTS, now)
    sarah = next(c for c in commands if c[:2] == ("ZADD", "recent:1"))
    scores = dict(zip(sarah[3::2], map(int, sarah[2::2]), strict=True))
    assert users == sum(c[0] == "ZADD" for c in commands)
    assert set(scores) == {"1", "2", "5"}
    assert all(now - RECENT_WINDOW_S < ts <= now for ts in scores.values())
    assert scores["2"] == 1795725741


def test_recent_expires_180_days_after_newest_view() -> None:
    _, commands = recent_commands(EVENTS, 1795996800)
    for zadd, expire in zip(commands[::2], commands[1::2], strict=True):
        assert (zadd[0], expire[0], expire[1]) == ("ZADD", "EXPIREAT", zadd[1])
        newest = max(int(score) for score in zadd[2::2])
        assert int(expire[2]) == newest + RECENT_WINDOW_S


def test_recent_drops_views_outside_window() -> None:
    users, commands = recent_commands(EVENTS, 1795996800 + 400 * 86400)
    assert (users, commands) == (0, [])


def test_one_session_per_device() -> None:
    n, commands = session_commands(EVENTS)
    hsets = [c for c in commands if c[0] == "HSET"]
    devices = [c[c.index("device") + 1] for c in hsets]
    assert n == len(hsets) == len(set(devices)) >= 2
    # The active cart is read from MySQL, never cached in the session (schema/redis/README.md).
    assert all(c[2::2] == ("user_id", "device", "created_at", "last_seen_at") for c in hsets)


@pytest.mark.db
def test_load_samples_twice(r: Redis) -> None:
    for _ in range(2):
        counts = load(r, SAMPLES)
        assert [(n, e, a) for n, e, a in counts if e != a] == []
    assert dict((n, a) for n, _, a in counts)["stock"] == 10


@pytest.mark.db
def test_task2_order(r: Redis) -> None:
    load(r, SAMPLES)
    now = int(r.time()[0])
    rows = r.zrange("recent:1", "+inf", f"({now - RECENT_WINDOW_S}", byscore=True, desc=True, offset=0, num=5)
    assert rows == ["5", "1", "2"]


@pytest.mark.db
def test_ttls(r: Redis) -> None:
    load(r, SAMPLES)
    assert 0 < r.ttl("recent:1") <= RECENT_WINDOW_S
    assert 0 < r.ttl("stock:1") <= 300
    sessions = list(r.scan_iter(match="session:*"))
    assert sessions
    for key in sessions:
        assert 0 < r.ttl(key) <= 1800
        assert r.hget(key, "user_id") == "1"
    assert not list(r.scan_iter(match="user_sessions:*"))


@pytest.mark.db
def test_clear_leaves_other_keys(r: Redis) -> None:
    r.set("unrelated", "x")
    load(r, SAMPLES)
    assert r.get("unrelated") == "x"
