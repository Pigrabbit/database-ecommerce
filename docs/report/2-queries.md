# Part 2: Fetching data

Every task is one Python module, `queries/taskNN.py`. It holds the queries in the store's own language and a `run()` function that runs them, and for tasks that span several stores, combines the results. `uv run python -m queries` runs them and prints the same queries and results shown here. Results below are the first 10 rows from the dataset described in Generated data (Part 3), and runtimes are the median of 3 runs after the optimizations in Part 3.

Relative times ("past 30 days", "past six months") are computed by each store from its own clock (`NOW()`, `$$NOW`, Redis `TIME`), never hard-coded, so the queries stay correct on any day the data is regenerated.

| Store | Tasks | What it answers from |
|---|---|---|
| MySQL | 3, 7, 8, 9, 10, 11, 13 | Orders, carts, payments, returns, and stock: transactional data with foreign keys |
| MongoDB | 1, 2, 3, 4, 5, 6 | Product documents with category-specific attributes and variants; the `events` time-series collection |
| Redis | 2 | Recently viewed products per user |
| Neo4j | 12 | Co-purchase traversal |

Two tasks combine stores in application code. Task 2 reads the five most recent product IDs from Redis, then their names from MongoDB. Task 3 finds low-stock variants in MySQL, which owns stock, then adds each variant's size and color from MongoDB. Both join on the shared `product_id` and `variant_id`.

## Task 1

1,680 fashion products (727 dresses, 539 tops, 414 outerwear), each with its own attributes (material, care, fit, season) and its variants' options. One document holds everything the task asks for, so the find needs no join, and the projection leaves out the fields the task does not ask for.

## Task 2

Sarah's five most recent views, newest first: the skillet, the vase, the earbuds, the book, and a floor vase, all in the eight days before the data was generated. Redis keeps one member per product, so a product she viewed many times appears once, at its last view time.

## Task 3

1,337 of the 13,467 variants have fewer than five units; 251 of them are out of stock (0), and 248, 280, 298, and 260 have 1, 2, 3, and 4 units. The `options` column comes from MongoDB: a dress variant shows its color and size, a book its format, and a product without options (the vase) an empty object.

## Task 4

1,306 of the 1,680 fashion products have at least one blue variant or one in size L. "Blue" is matched on `color_family`, so shades such as aqua-blue, navy, and cobalt count (revision 10), and "available" means offered in that color or size, not in stock (revision 16). The `variants` column lists every variant so the match can be checked; Ruffled Midi Dress qualifies through its size L variant.

## Task 5

All 5,500 products are listed, including 4 with no views, which come last with 0. 314,067 views in total. The top of the list is Sarah's story: the earbuds, the book, and headphones lead, because the generator gives popular products more views (Generated data, "Patterns built into the data").

## Task 6

Sarah searched 9 times in the past 30 days with 5 distinct terms. "wireless headphones" is the most frequent (3 times: 1 at night, 2 in the evening). Hours are converted to America/Chicago before they are put in periods, since the stores hold UTC (revision 12).

## Task 7

3,001 active carts. The last device is mostly mobile (1,213), then laptop (747), desktop (741), and tablet (300). Sarah's active cart (cart 8) was last used on her laptop, as in the story: she started on her tablet and came back on her laptop. `line_count` is the number of distinct variants, `item_count` the sum of quantities, and `total` is computed from current variant prices, since the cart is not an order yet.

## Task 8

Sarah's 7 orders: 6 purchases and 1 exchange. Each row has the items as a JSON array, the method of the approved payment (only its type, brand, and last 4 digits are stored, see 1.7), the shipping option, and the status. Order 7 is the free exchange for the dress that was too small, so it has no payment (revision 19).

## Task 9

Sarah returned 2 items. The dress (order 5) was exchanged for size L, and the replacement order 7 has been delivered. The headphones (order 2) were refunded, $181.59 after a $29.85 restocking fee. The amounts are stored per return, so a return with two items would show them on both rows; the column names say so (revision 20).

## Task 10

Sarah made 6 purchases between January 8 and November 27, 2026, on average 64.74 days apart. Exchange orders and cancelled orders are not purchases (revision 17).

## Task 11

Of the 28,319 carts created in the past 30 days, 7,419 (26.2%) never became an order: 4,835 abandoned and 2,584 still active. Active carts count as not converted, since they have not become orders yet (revision 18).

## Task 12

Speakers, a technology book, and another speaker are bought most often in the same order as headphones (12,841, 9,584, and 5,428 orders). Products 1563 and 345 are different products with the same generated name. Headphones themselves are left out, so the answer is about other categories. Section 1.10 explains why this traversal fits a graph.

## Task 13

One row per user, all 11,000, including the 812 who never purchased (count 0, no date). The most active user has 128 purchases. "Total number of orders" counts purchases only, the same rule as Task 10 (revision 17).
