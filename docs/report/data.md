# Generated data

`python -m generator --now 2026-11-28T00:00:00Z` (seed `53001`, scale `1.0`), 18.5 s on a laptop. The generator, its flags, and every file are described in [`generator/README.md`](../../generator/README.md). The numbers below come from that run. A run on another day moves `NOW` and the dates, but the volumes stay the same.

## Volumes

| Entity | Rows | Spec minimum |
|---|---:|---:|
| Users | 11,000 | 10,000 |
| Products | 5,500 (13,370 variants) | 5,000 |
| Orders | 112,279 (110,000 purchases + 2,279 exchanges), 240,565 order items | 100,000 |
| Behavior events | 550,000 | 500,000 |
| Carts | 138,000 (110,000 converted, 25,000 abandoned, 3,000 active) | |
| Returns | 5,075 (2,385 refunds) | |

Events by type: 313,887 `view`, 101,595 `click`, 52,017 `search`, 71,721 `cart_add`, 8,651 `cart_update`, 2,129 `cart_remove`.

Shipments, the three status-history tables, and notifications have about 1% of orders and 10% of returns (1,123 shipments, 2,754 notifications). No task reads them.

## Dates

Every timestamp falls in the 365 days before `NOW`: 2025-11-28 to 2026-11-28 UTC. Orders and events start a week into the window, after the first products exist.

## Categories

| Category | Sub category | Products |
|---|---|---:|
| fashion | dresses | 726 |
| fashion | tops | 539 |
| fashion | outerwear | 415 |
| electronics | headphones | 835 |
| electronics | speakers | 533 |
| home décor | vases | 390 |
| home décor | wall art | 333 |
| home décor | lighting | 390 |
| kitchen | cookware | 434 |
| kitchen | utensils | 358 |
| books | fiction | 326 |
| books | technology | 221 |

## Patterns built into the data

Random data alone would give flat, tie-heavy answers. A few patterns make the task results easy to read:

- Product popularity follows a Zipf-like curve, so view counts (Task 5) and purchases have a clear head and a long tail.
- Orders with headphones often include one of three fixed companion products (a bookshelf speaker, a distributed-systems book, a soundbar), so Task 12 has a clear top 3.
- About 10% of variants have fewer than 5 units in stock (Task 3: 1,396 variants).
- Fashion products get one to three colors and a range of sizes, so some products match "blue or size L" (Task 4) and some do not.
- About a quarter of the carts created in the past 30 days never converted (Task 11).
- About 7% of users have never ordered (Task 13).
- Event times peak in the evening, America/Chicago time (Task 6's buckets).

## Limitations

**Some results depend on when the queries run.** The generated timestamps end at the generator's `NOW` and the data does not grow after loading, but the queries use the store's current time. Every day, more of the data falls out of the "past 30 days" window.

- Tasks 6 and 11 are affected first, because their window is 30 days.
- Task 13's days since last purchase go up by one per day.
- Task 2's window is 6 months, so its result changes much later.

For example, Task 6 returns 9 searches right after generation. On data generated on 2026-11-29 it returned 8 on the afternoon of 2026-12-01 (Chicago time), because the `summer dress` search from 2026-11-01 13:10 was more than 30 days old. About four weeks after generation it returns nothing.

Running the generator and loaders again right before the queries resets the windows, because `NOW` defaults to the generation time. Sarah's searches are then the same 9. Results that include other users can differ from the report, because their data depends on `NOW`.
