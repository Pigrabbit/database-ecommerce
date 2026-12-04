# Generated data

`python -m generator` (seed `53001`, scale `1.0`) run with `NOW` = 2026-12-03T18:23:13Z (`data/manifest.json`). This is the dataset loaded for the performance evaluation (`perf/results.md`) and the report. The generator, its flags, and every file are described in [`generator/README.md`](../../generator/README.md). The numbers below come from that run. A run on another day moves `NOW` and the dates, and changes the counts slightly (e.g. 13,370 variants and 112,279 orders on a 2026-11-28 run); the spec minimums are met either way.

## Volumes

| Entity | Rows | Spec minimum |
|---|---:|---:|
| Users | 11,000 | 10,000 |
| Products | 5,500 (13,467 variants) | 5,000 |
| Orders | 112,313 (110,006 purchases + 2,307 exchanges), 247,727 order items | 100,000 |
| Behavior events | 550,001 | 500,000 |
| Carts | 138,008 (110,006 converted, 25,001 abandoned, 3,001 active) | |
| Returns | 5,110 (2,803 refunds, 2,380 of them with a refund record; 2,307 exchanges) | |

Events by type: 314,067 `view`, 101,506 `click`, 51,928 `search`, 71,997 `cart_add`, 8,425 `cart_update`, 2,078 `cart_remove`.

Shipments, the three status-history tables, and notifications have about 1% of orders and 10% of returns (1,130 shipments, 2,773 notifications). No task reads them.

## Dates

Every timestamp falls in the 365 days before `NOW`: 2025-12-03 to 2026-12-03 UTC. Orders and events start a week into the window, after the first products exist.

## Categories

| Category | Sub category | Products |
|---|---|---:|
| fashion | dresses | 727 |
| fashion | tops | 539 |
| fashion | outerwear | 414 |
| electronics | headphones | 835 |
| electronics | speakers | 533 |
| home décor | vases | 391 |
| home décor | wall art | 332 |
| home décor | lighting | 389 |
| kitchen | cookware | 435 |
| kitchen | utensils | 358 |
| books | fiction | 326 |
| books | technology | 221 |

## Patterns built into the data

Random data alone would give flat, tie-heavy answers. A few patterns make the task results easy to read:

- Product popularity follows a Zipf-like curve, so view counts (Task 5) and purchases have a clear head and a long tail.
- Orders with headphones often include one of three fixed companion products (a bookshelf speaker, a distributed-systems book, a soundbar), so Task 12 has a clear top 3.
- About 10% of variants have fewer than 5 units in stock (Task 3: 1,337 variants).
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
