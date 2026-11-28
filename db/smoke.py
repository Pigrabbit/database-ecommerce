import sys

from db import mongo_db, mysql_conn, neo4j_driver, redis_client


def check_mysql() -> str:
    with mysql_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT VERSION() AS v")
        return cur.fetchone()["v"]


def check_mongo() -> str:
    mongo_db().command("ping")
    return mongo_db().client.server_info()["version"]


def check_redis() -> str:
    redis_client().ping()
    return redis_client().info("server")["redis_version"]


def check_neo4j() -> str:
    records, _, _ = neo4j_driver().execute_query("CALL dbms.components() YIELD versions RETURN versions[0] AS v")
    return records[0]["v"]


CHECKS = {"mysql": check_mysql, "mongo": check_mongo, "redis": check_redis, "neo4j": check_neo4j}


def main() -> int:
    failed = False
    for name, check in CHECKS.items():
        try:
            print(f"{name} OK {check()}")
        except Exception as e:
            failed = True
            print(f"{name} FAIL {e}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
