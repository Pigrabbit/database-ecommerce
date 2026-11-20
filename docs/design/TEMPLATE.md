# Design draft: <your name>

Copy this file to `docs/design/<your-name>.md` and open a PR, or paste it as a comment on the kickoff issue.
Keep it rough. The goal is to compare ideas on 11/25, not to write the final report.

## 1.1 Database choice per feature

| Feature | DB type | Product | Why |
|---|---|---|---|
| User accounts | | | |
| Product catalog (category-specific attributes) | | | |
| Product variants + stock | | | |
| Real-time stock counter | | | |
| Session (cross-device) | | | |
| Active cart | | | |
| Cart history (for conversion rate, Task 11) | | | |
| Recently viewed | | | |
| Orders, payments, shipping | | | |
| Returns / refunds / exchanges | | | |
| Behavior events (views, searches, clicks, cart actions) | | | |
| Co-purchase / recommendations | | | |

Add rows if you think a feature is missing.

## 1.2 ERD (rough)

Tables, key columns, PK/FK, and relationships with cardinality. Data types not needed yet.
Mermaid, dbdiagram.io screenshot, or a photo of a sketch are all fine.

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

Anything you weren't sure about and want to discuss on 11/25.
