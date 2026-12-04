# Contributions

Work was split by GitHub issue: each one had an owner and was merged through a pull request reviewed by a teammate. The issue and PR numbers are in the repository.

**Donghyuk Kang (DH, Pigrabbit)**
- Infrastructure: Docker Compose for the four stores, the Python project skeleton with one query class per store, GitHub Actions CI
- Design: the v1 design draft (Parts 1.1, 1.2, 1.3, 1.6), the MySQL DDL and ERD, the MongoDB collections, validators, and indexes
- Data: the generator contract, the data generator, Sarah's scripted history, the MySQL and MongoDB loaders
- Queries: Tasks 3, 4, 6, 10, 11, 13, and the final versions of Tasks 8 and 9
- Performance: the `perf` harness, the before and after runs, the MySQL and MongoDB indexes, and the Task 12 Cypher rewrite
- Write-ups: 1.1, 1.2, 1.3, 1.5, 1.6, 1.7, 1.9; the revision log; report assembly

**TODO full name (RH, ryan-hsu-17)**
- Design: the Redis key design and the Neo4j graph model
- Data: the Redis and Neo4j loaders, the data checks (`generator.check`)
- Queries: Tasks 1, 2, 5, 7, 12
- Performance: the MySQL version of Task 12, timed against the Cypher query for the comparison in 1.10
- Write-ups: 1.4, 1.8, 1.10; the README

**TODO full name (slneiza)**
- Queries: first drafts of Tasks 8 and 9, which DH reworked and merged
