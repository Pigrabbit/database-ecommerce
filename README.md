# E-Commerce Polyglot Database Project

MPCS 53001 Databases — Final Project (due **2026-12-04**).
Spec: [docs/Project.pdf](docs/Project.pdf)

We design and build the database backend of an e-commerce platform using four stores, sharing identifiers (`user_id`, `product_id`, ...) across all of them.

| Store type | Product | Version |
|---|---|---|
| Relational | MySQL | 8.4 |
| Document | MongoDB | 8.0 |
| Key-value | Redis | 8.8 |
| Graph | Neo4j | 2026.10 Community |

## Deliverables

- [ ] Part 1 — Database design (report)
- [ ] Part 2 — 13 queries + cross-store application code
- [ ] Part 3 — Data generator and performance evaluation
- [ ] Revision log (5+ major revisions)
- [ ] Report (PDF/Word)
- [ ] README with setup, load, and run instructions

## Setup

### Prerequisites

- Docker with Compose v2 (`docker compose version`)

### Start the databases

```bash
cp .env.example .env
docker compose up -d --wait
docker compose ps
```

All four containers (`ecom-mysql`, `ecom-mongo`, `ecom-redis`, `ecom-neo4j`) should show `healthy`.

- Stop: `docker compose down` (data is kept in named volumes)
- Reset: `docker compose down -v` wipes all data. Init scripts (schemas) run only on an empty volume, so reset after changing them.
- Port already in use: stop other database containers, or change `*_PORT` in `.env`.

### Connect with a GUI client

Values below are the `.env.example` defaults.

| Store | Client | Host / URL | User | Password | Notes |
|---|---|---|---|---|---|
| MySQL | DataGrip | `localhost:3306` | `ecom` (or `root`) | `MYSQL_PASSWORD` (`MYSQL_ROOT_PASSWORD`) | Database `ecommerce` |
| MongoDB | DataGrip | `localhost:27017` | `root` | `MONGO_ROOT_PASSWORD` | Auth database `admin`, database `ecommerce` |
| Redis | [Redis Insight](https://redis.io/insight/) | `localhost:6379` | | | No auth. "Add Redis database", then use the Browser and Workbench tabs |
| Neo4j | Neo4j Browser (built in) | http://localhost:7474, connect URL `neo4j://localhost:7687` | `neo4j` | `NEO4J_PASSWORD` | |

### Quick check from the CLI

```bash
docker exec ecom-mysql mysql -uecom -pecom ecommerce -e "SELECT VERSION();"
docker exec ecom-mongo mongosh -u root -p root --authenticationDatabase admin --quiet --eval "db.getSiblingDB('ecommerce').runCommand({ping: 1})"
docker exec ecom-redis redis-cli ping
docker exec ecom-neo4j cypher-shell -u neo4j -p password "RETURN 1;"
```

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for our branch and pull request workflow.
