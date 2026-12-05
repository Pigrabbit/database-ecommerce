# Introduction

This report describes the database backend we designed and built for the e-commerce platform in Sarah's story. It follows the project spec: Part 1 is the design (1.1 to 1.10), Part 2 the 13 queries with their results, and Part 3 the generated data and the performance evaluation. Contributions and citations come last. The revision log is a separate document.

Repository: https://github.com/Pigrabbit/database-ecommerce. Its README shows how to start the databases, load the data, and run every query.

| Store type | Product | Version | Holds |
|---|---|---|---|
| Relational | MySQL | 8.4 | Users, catalog master and stock, carts, orders, payments, shipping, returns |
| Document | MongoDB | 8.0 | Product documents with category-specific attributes and variants; behavior events |
| Key-value | Redis | 8.8 | Sessions, recently viewed products, stock display cache |
| Graph | Neo4j | 2026.10 Community | Users, orders, products, and categories, for co-purchase questions |

All four run in Docker Compose. The data generator, loaders, queries, and performance harness are Python 3.12. Every store uses the same bigint IDs (`user_id`, `product_id`, `variant_id`, `order_id`, `category_id`), assigned once by the data generator, so a row in one store can be matched to the others without a lookup (1.6).

Links in this report point to files in the repository.
