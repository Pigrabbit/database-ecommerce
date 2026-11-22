# Design draft: <your name>

Copy this file to `docs/design/<your-name>.md` and open a PR, or paste it as a comment on the kickoff issue.
Keep it rough. The goal is to compare ideas on 11/23, not to write the final report.

## 1.1 Database choice per feature

Only list features where the store choice is a real decision. Supporting tables that simply live in MySQL go in the ERD (1.2), not here.

| Feature | DB type | Product | Why |
|---|---|---|---|
| User accounts + shipping addresses | | | |
| Category browsing + product search | | | |
| Product master (id, name, base price) | | | |
| Product catalog (category-specific attributes) | | | |
| Product variants + stock (source of truth) | | | |
| Size visualization (compare against household items) | | | |
| Real-time stock counter (display) | | | |
| Session (cross-device) | | | |
| Cart (active + history for conversion rate, Task 11) | | | |
| Recently viewed | | | |
| Orders, payments, shipping (incl. tax and shipping fees) | | | |
| Payment methods (tokenized, PCI DSS) | | | |
| Returns / refunds / exchanges (incl. status notifications) | | | |
| Behavior events (views, searches, clicks, cart actions) | | | |
| Co-purchase / recommendations | | | |

Add a row only if a feature needs its own store decision.

## 1.2 ERD (rough)

Tables, key columns, PK/FK, and relationships with cardinality. Data types not needed yet.
Mermaid, dbdiagram.io screenshot, or a photo of a sketch are all fine.
Include the supporting MySQL tables left out of 1.1, e.g. category tree, shipping options, tax rates, return policy, order/return status history.

## 1.3 Varying product attributes + variants

- Approach A:
- Approach B:
- Pick and why:
- How variants and per-variant stock are stored:

## 1.6 Data flow

Boxes and arrows between MySQL / MongoDB / Redis / Neo4j (a photo is fine).
What syncs where, and how fresh each copy needs to be.

## Shared IDs

List the IDs you think must be shared across stores, and their type.

| ID | Type | Used in |
|---|---|---|
| `user_id` | | |
| `product_id` | | |

## Open questions

Anything you weren't sure about and want to discuss on 11/23.
