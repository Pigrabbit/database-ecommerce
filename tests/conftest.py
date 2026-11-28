import os
import socket
from functools import cache

import pytest

import db  # noqa: F401  loads .env

PORTS = [("MYSQL_PORT", "3306"), ("MONGO_PORT", "27017"), ("REDIS_PORT", "6379"), ("NEO4J_BOLT_PORT", "7687")]


@cache
def databases_up() -> bool:
    for key, default in PORTS:
        try:
            socket.create_connection(("127.0.0.1", int(os.getenv(key, default))), timeout=0.5).close()
        except OSError:
            return False
    return True


def pytest_runtest_setup(item: pytest.Item) -> None:
    if item.get_closest_marker("db") and not databases_up():
        pytest.skip("databases not running")
