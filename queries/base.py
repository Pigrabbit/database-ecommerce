import shlex
from abc import ABC, abstractmethod
from dataclasses import dataclass

from bson import json_util

from db import mongo_db, mysql_conn, neo4j_driver, redis_client


class Query(ABC):
    @abstractmethod
    def run(self) -> list: ...

    @abstractmethod
    def explain(self) -> str: ...

    @abstractmethod
    def source(self) -> str: ...


@dataclass(frozen=True)
class Sql(Query):
    text: str

    def source(self) -> str:
        return self.text.strip()

    def run(self) -> list[dict]:
        with mysql_conn() as conn, conn.cursor() as cur:
            cur.execute(self.text)
            return list(cur.fetchall())

    def explain(self) -> str:
        with mysql_conn() as conn, conn.cursor() as cur:
            cur.execute(f"EXPLAIN ANALYZE {self.text}")
            return "\n".join(row["EXPLAIN"] for row in cur.fetchall())


@dataclass(frozen=True)
class Cypher(Query):
    text: str

    def source(self) -> str:
        return self.text.strip()

    def run(self) -> list[dict]:
        records, _, _ = neo4j_driver().execute_query(self.text)
        return [record.data() for record in records]

    def explain(self) -> str:
        _, summary, _ = neo4j_driver().execute_query(f"PROFILE {self.text}")
        return summary.profile["args"]["string-representation"]


@dataclass(frozen=True)
class RedisCommands(Query):
    commands: list[str]

    def source(self) -> str:
        return "\n".join(self.commands)

    def run(self) -> list:
        return [redis_client().execute_command(*shlex.split(command)) for command in self.commands]

    def explain(self) -> str:
        return "\n".join(f"{command} → {_complexity(command.split()[0].lower())}" for command in self.commands)


def _complexity(name: str) -> str:
    pool = redis_client().connection_pool
    conn = pool.get_connection()
    try:
        conn.send_command("COMMAND", "DOCS", name)
        docs = conn.read_response()
    finally:
        pool.release(conn)
    return docs.get(name, {}).get("complexity", "unknown")


@dataclass(frozen=True)
class MongoFind(Query):
    collection: str
    filter: dict
    projection: dict | None = None
    sort: list[tuple[str, int]] | None = None
    limit: int = 0

    def source(self) -> str:
        args = _js(self.filter) + (f", {_js(self.projection)}" if self.projection else "")
        text = f"db.{self.collection}.find({args})"
        if self.sort:
            text += f".sort({_js(dict(self.sort))})"
        if self.limit:
            text += f".limit({self.limit})"
        return text

    def run(self) -> list[dict]:
        return list(self._cursor())

    def explain(self) -> str:
        return json_util.dumps(self._cursor().explain(), indent=2)

    def _cursor(self):
        return mongo_db()[self.collection].find(self.filter, self.projection, sort=self.sort, limit=self.limit)


@dataclass(frozen=True)
class MongoAggregate(Query):
    collection: str
    pipeline: list[dict]

    def source(self) -> str:
        return f"db.{self.collection}.aggregate({json_util.dumps(self.pipeline, indent=2)})"

    def run(self) -> list[dict]:
        return list(mongo_db()[self.collection].aggregate(self.pipeline))

    def explain(self) -> str:
        plan = mongo_db().command(
            "explain",
            {"aggregate": self.collection, "pipeline": self.pipeline, "cursor": {}},
            verbosity="executionStats",
        )
        return json_util.dumps(plan, indent=2)


def _js(value: dict) -> str:
    return json_util.dumps(value)
