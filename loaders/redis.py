import sys
import time
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from redis import Redis

from db import redis_client
from loaders.common import parse_args, read_jsonl, report

# Key shapes, TTLs, and windows are specified in schema/redis/README.md.
PREFIXES = ("recent", "stock", "session", "user_sessions")
RECENT_WINDOW_S = 180 * 86400
RECENT_MAX = 100
STOCK_TTL_S = 300
SESSION_TTL_S = 1800
USER_SESSIONS_TTL_S = 7 * 86400
SARAH = 1
PIPELINE_SIZE = 10_000


def epoch(ts: str) -> int:
    return int(datetime.fromisoformat(ts).timestamp())


def count_keys(r: Redis, prefix: str) -> int:
    return sum(1 for _ in r.scan_iter(match=f"{prefix}:*", count=1000))


def clear(r: Redis) -> None:
    pipe = r.pipeline(transaction=False)
    for prefix in PREFIXES:
        for key in r.scan_iter(match=f"{prefix}:*", count=1000):
            pipe.unlink(key)
            if len(pipe) >= PIPELINE_SIZE:
                pipe.execute()
    pipe.execute()


def write(r: Redis, commands: Iterable[tuple[str, ...]]) -> None:
    pipe = r.pipeline(transaction=False)
    for command in commands:
        pipe.execute_command(*command)
        if len(pipe) >= PIPELINE_SIZE:
            pipe.execute()
    pipe.execute()


def recent_commands(events_path: Path, now: int) -> tuple[int, list[tuple[str, ...]]]:
    """Latest view time per (user, product) in the past 180 days, newest 100 per user."""
    cutoff = now - RECENT_WINDOW_S
    last_view: dict[int, dict[int, int]] = defaultdict(dict)
    for event in read_jsonl(events_path):
        if event["meta"]["type"] != "view":
            continue
        ts = epoch(event["ts"])
        if ts <= cutoff or ts > now:
            continue
        views = last_view[event["meta"]["user_id"]]
        views[event["product_id"]] = max(ts, views.get(event["product_id"], 0))
    commands = []
    for user_id, views in last_view.items():
        newest = sorted(views.items(), key=lambda item: item[1], reverse=True)[:RECENT_MAX]
        args = [str(x) for product_id, ts in newest for x in (ts, product_id)]
        commands.append(("ZADD", f"recent:{user_id}", *args))
    return len(last_view), commands


def stock_commands(variants_path: Path) -> tuple[int, list[tuple[str, ...]]]:
    commands = [
        ("SET", f"stock:{row['variant_id']}", str(row["stock_qty"]), "EX", str(STOCK_TTL_S))
        for row in read_jsonl(variants_path)
    ]
    return len(commands), commands


def session_commands(events_path: Path) -> tuple[int, list[tuple[str, ...]]]:
    """Sarah's most recent session on each device, as demo sessions (see README: Loader)."""
    sessions: dict[str, dict] = {}
    for event in read_jsonl(events_path):
        if event["meta"]["user_id"] != SARAH or "session_id" not in event:
            continue
        s = sessions.setdefault(event["session_id"], {"device": event["meta"]["device"], "first": event["ts"], "last": event["ts"]})
        s["first"], s["last"] = min(s["first"], event["ts"]), max(s["last"], event["ts"])
        if "cart_id" in event:
            s["cart_id"] = event["cart_id"]
    latest_per_device: dict[str, tuple[str, dict]] = {}
    for session_id, s in sessions.items():
        if s["device"] not in latest_per_device or s["last"] > latest_per_device[s["device"]][1]["last"]:
            latest_per_device[s["device"]] = (session_id, s)
    commands: list[tuple[str, ...]] = []
    for session_id, s in latest_per_device.values():
        fields = {"user_id": SARAH, "device": s["device"], "created_at": s["first"], "last_seen_at": s["last"]}
        if "cart_id" in s:
            fields["cart_id"] = s["cart_id"]
        key = f"session:{session_id}"
        commands.append(("HSET", key, *(str(x) for item in fields.items() for x in item)))
        commands.append(("EXPIRE", key, str(SESSION_TTL_S)))
        commands.append(("SADD", f"user_sessions:{SARAH}", session_id))
    if latest_per_device:
        commands.append(("EXPIRE", f"user_sessions:{SARAH}", str(USER_SESSIONS_TTL_S)))
    return len(latest_per_device), commands


def load(r: Redis, root: Path) -> list[tuple[str, int, int]]:
    now = int(r.time()[0])  # the store's clock, as the queries use
    events = root / "mongo" / "events.jsonl"
    expected = {}
    clear(r)
    for prefix, (n, commands) in [
        ("recent", recent_commands(events, now)),
        ("stock", stock_commands(root / "mysql" / "product_variant.jsonl")),
        ("session", session_commands(events)),
    ]:
        write(r, commands)
        expected[prefix] = n
    expected["user_sessions"] = 1 if expected["session"] else 0
    return [(prefix, expected[prefix], count_keys(r, prefix)) for prefix in PREFIXES]


def main() -> int:
    args = parse_args("redis")
    started = time.perf_counter()
    counts = load(redis_client(), args.data)
    return report(counts, time.perf_counter() - started)


if __name__ == "__main__":
    sys.exit(main())
