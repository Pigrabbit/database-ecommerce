# Citations

Every external source and AI interaction we used, added in the same PR where it was used.

| Column | What to write |
|---|---|
| Date | When you used it |
| Who | Your name |
| Source | Title and URL, or the AI tool and model (e.g. Claude Opus 5.5, ChatGPT) |
| Used for | The issue/PR and the part of the project it fed into |
| What we learned | A one or two sentence summary |
| Our take | Agreed, disagreed, or adapted, and why. For AI, say which suggestions we kept and which we changed or rejected |

| # | Date | Who | Source | Used for | What we learned | Our take |
|---|---|---|---|---|---|---|
| 1 | 2026-11-27 | DH | Claude Opus 5.5 (Claude Code) | #3: Docker Compose setup | A Compose setup for the four stores, with credentials and ports in `.env` | Adapted. Kept the compose structure. We chose the versions, ports, and DB accounts, and added GUI client instructions to the README |
| 2 | 2026-11-27 | DH | Claude Opus 5.5 (Claude Code) | #4: Python project skeleton | A uv project layout with one connection helper per store, a smoke script, query classes per store with `run()`, `explain()` and `source()` | Adapted. We replaced the planned raw query files (`taskNN.sql`, `.js`, ...) with one `taskNN.py` per task holding its queries as `Sql` / `Cypher` / `RedisCommands` / `MongoFind` / `MongoAggregate` objects, and kept per-task result tests optional |
| 3 | 2026-11-28 | DH | Claude Opus 5.5 (Claude Code) | #5: ERD Documentation | Writing a crow's foot ERD in Mermaid split by domain | Adapted. We split the ERD by domain for the report |
| 4 | 2026-11-28 | DH | Claude Opus 5.5 (Claude Code) | GitHub Actions CI | A workflow that starts the Compose databases on the runner, runs the smoke script and pytest, and a `REQUIRE_DB=1` switch in `tests/conftest.py` so CI fails instead of skipping `db` tests when a database is down | Adapted. We chose uv over pip and left out lint and data loading for now. Load steps will be added once the loaders exist |
| 5 | 2026-11-28 | DH | Claude Opus 5.5 (Claude Code) | #6: MongoDB Time Series collection and schema documentation | Time-series collections bucket documents by `metaField` and time; a high-cardinality field like `session_id` in `metaField` makes tiny buckets. MongoDB 8.0 time-series collections do not support schema validators. MongoDB docs: [Time Series Collection Limitations](https://www.mongodb.com/docs/v8.0/core/timeseries/timeseries-limitations/) | Adapted. We chose a time-series collection for events and kept `session_id` out of `meta` as suggested.|
| 6 | 2026-11-28 | DH | Claude Opus 5.5 (Claude Code) | #10: Generator contract | A JSONL contract with one file per MySQL table plus the two MongoDB collections, plain JSON with money as strings and UTC timestamps, a hand-written sample dataset whose foreign keys resolve, and a test that checks the samples against `schema.sql` | Adapted. We kept plain JSON for every file instead of Extended JSON for the MongoDB files, so the Redis and Neo4j loaders need no BSON parsing. We kept containers in UTC and convert to America/Chicago only in Task 6. |
| 7 | 2026-11-28 | DH | Claude Opus 5.5 (Claude Code) | #11: Data generator | A seeded generator in stdlib `random` with Faker only for small name and address pools, popularity weights by Zipf rank, a cumulative-weight sampler that only picks products created before a given time, and a contract test run on both the samples and a `--scale 0.01` output | Adapted. We kept the planted patterns (popularity skew, headphones co-purchase companions, ~10% low stock) so task results are easy to explain, and left Sarah's history to #12 |
| 8 | 2026-11-29 | DH | Claude Opus 5.5 (Claude Code) | #12: Sarah's history | A scripted history for Sarah in `generator/sarah.py`, with every time set as `NOW` − *d* days at a fixed America/Chicago time. It is written before the random data so her rows get the lowest IDs, and a test checks each item on the spec's Sarah list | Adapted. Claude suggested picking her products from the random catalog by rule. We pinned the story's products (dress, headphones, ceramic vase, skillet, book) as products 1–5 instead, so they exist at every `--scale`. We also give all of her orders and returns shipment and status history rows, which matches the story |
