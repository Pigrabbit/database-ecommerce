from collections.abc import Callable, Iterator
from contextlib import contextmanager

from queries.base import Cypher, MongoAggregate, MongoFind, Query, RedisCommands, Sql

CLASSES: list[type[Query]] = [Sql, Cypher, RedisCommands, MongoFind, MongoAggregate]


@contextmanager
def recording() -> Iterator[list[Query]]:
    recorded: list[Query] = []
    originals: dict[type[Query], Callable] = {cls: cls.__dict__["run"] for cls in CLASSES}

    def wrap(original: Callable) -> Callable:
        def run(self: Query) -> list:
            recorded.append(self)
            return original(self)

        return run

    for cls, original in originals.items():
        setattr(cls, "run", wrap(original))
    try:
        yield recorded
    finally:
        for cls, original in originals.items():
            setattr(cls, "run", original)
