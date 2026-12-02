import os
from functools import cache
from pathlib import Path

import pymysql
import redis
from dotenv import load_dotenv
from neo4j import Driver, GraphDatabase
from pymongo import MongoClient
from pymongo.database import Database

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

HOST = "127.0.0.1"


def env(key: str, default: str) -> str:
    return os.getenv(key, default)


def mysql_conn(**overrides: object) -> pymysql.connections.Connection:
    options = {
        "host": HOST,
        "port": int(env("MYSQL_PORT", "3306")),
        "user": env("MYSQL_USER", "ecom"),
        "password": env("MYSQL_PASSWORD", "ecom"),
        "database": env("MYSQL_DATABASE", "ecommerce"),
        "charset": "utf8mb4",
        "cursorclass": pymysql.cursors.DictCursor,
    }
    return pymysql.connect(**{**options, **overrides})


@cache
def mongo_db() -> Database:
    client = MongoClient(
        host=HOST,
        port=int(env("MONGO_PORT", "27017")),
        username=env("MONGO_ROOT_USERNAME", "root"),
        password=env("MONGO_ROOT_PASSWORD", "root"),
        authSource="admin",
    )
    return client[env("MONGO_DATABASE", "ecommerce")]


@cache
def redis_client() -> redis.Redis:
    return redis.Redis(host=HOST, port=int(env("REDIS_PORT", "6379")), decode_responses=True)


@cache
def neo4j_driver(port_key: str = "NEO4J_BOLT_PORT", default_port: str = "7687") -> Driver:
    return GraphDatabase.driver(
        f"neo4j://{HOST}:{env(port_key, default_port)}",
        auth=("neo4j", env("NEO4J_PASSWORD", "password")),
    )


def neo4j_test_driver() -> Driver:
    """The throwaway ecom-neo4j-test container, so tests never clear the loaded graph."""
    return neo4j_driver("NEO4J_TEST_BOLT_PORT", "7688")
