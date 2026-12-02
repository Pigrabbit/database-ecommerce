import os
import socket
from functools import cache

import pytest

import db  # noqa: F401  loads .env

PORTS = [("MYSQL_PORT", "3306"), ("MONGO_PORT", "27017"), ("REDIS_PORT", "6379"), ("NEO4J_BOLT_PORT", "7687"), ("NEO4J_TEST_BOLT_PORT", "7688")]


@cache
def unreachable_port() -> str | None:
    for key, default in PORTS:
        port = os.getenv(key, default)
        try:
            socket.create_connection(("127.0.0.1", int(port)), timeout=0.5).close()
        except OSError:
            return f"{key}={port}"
    return None


def pytest_runtest_setup(item: pytest.Item) -> None:
    if not item.get_closest_marker("db") or (port := unreachable_port()) is None:
        return
    # CI sets REQUIRE_DB=1 so a database that failed to start turns the build red instead of skipping.
    if os.getenv("REQUIRE_DB") == "1":
        pytest.fail(f"database not reachable ({port}) and REQUIRE_DB=1")
    pytest.skip(f"databases not running ({port})")
