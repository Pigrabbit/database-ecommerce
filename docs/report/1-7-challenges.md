# 1.7 Challenges and mitigations

## Payment data security

**We never store a card number or security code.** The card form is served by the payment provider (Stripe in our data) inside our checkout page, so the card number goes from the browser straight to the provider. The provider returns a token that stands for the card, and that token is all our servers receive and store.

What MySQL `payment_method` holds for a saved card:

| Column | Example (Sarah) | Purpose |
|---|---|---|
| `provider` | `stripe` | Which provider issued the token |
| `provider_token` | `pm_1QsarahVisa4242` | Reference to the card at the provider. Unique. Used to charge the card later |
| `type` | `CARD` or `BANK_ACCOUNT` | |
| `brand`, `last4` | `VISA`, `4242` | So Sarah can tell her cards apart ("Visa ending 4242") |
| `exp_month`, `exp_year` | `8`, … | To warn before a card expires. `NULL` for bank accounts |

There is no column for the full card number (PAN), the CVV, or the PIN, and none of them appears in logs, MongoDB events, or Redis sessions.

Why this is enough under PCI DSS:

- Sensitive authentication data (the card verification code, the PIN) must not be stored after authorization, even encrypted ([PCI SSC FAQ 1533](https://www.pcisecuritystandards.org/faqs/1533)). We never receive it.
- Truncation may keep at most the first 6 and last 4 digits of a PAN ([FAQ 1091](https://www.pcisecuritystandards.org/faqs/1091)). We keep only the last 4.
- When card data goes straight to a provider and never passes through the merchant's servers, the merchant can use SAQ A, the self-assessment for merchants that outsource card handling, instead of the more than 300 controls that can apply when its own servers take card numbers ([Stripe integration security guide](https://docs.stripe.com/security/guide), [FAQ 1588](https://www.pcisecuritystandards.org/faqs/1588) on SAQ A for embedded and redirected payment pages).

The rest of the payment path:

- **No double charges.** Each `payment` row has a unique `idempotency_key`, sent to the provider with the charge. Retrying after a timeout cannot charge twice.
- **Reconciliation.** `payment.provider_tx_id` and `refund.provider_refund_id` (both unique) store the provider's IDs, so webhooks and the provider's reports map to exactly one row (REVISIONS 5).
- **Refunds** go back through the provider against the original `payment_id`. They never need the card.
- **Still needed in production:** the token is not a card number, but it can charge a card through our provider account, so it is protected like a secret: encryption at rest (InnoDB tablespace encryption), TLS between the app and the database, and read access to `payment_method` only for the payment service.

## Other challenges

| Challenge | Risk | What we did | Production mitigation |
|---|---|---|---|
| **Consistency across four stores** | No transaction spans MySQL, MongoDB, Redis, and Neo4j. A crash between the MySQL commit and the next write leaves a stale copy | One source of truth per fact (1.1). Every copy is either short-lived (`stock:*` TTL 300 s), rebuildable (`recent:*`, Neo4j, product documents), or never used for money. Data checks compare the stores (21 checks, all passing) | Transactional outbox or change data capture (Debezium on the MySQL binlog into Kafka), so copies follow the commit log and a crash cannot skip an update |
| **Overselling and hot items** | Two shoppers buy the last unit at once. A sale on one product makes every checkout wait on the same row lock | Stock lives only in MySQL. Checkout uses `UPDATE … SET stock_qty = stock_qty - ? WHERE stock_qty >= ?` in the order transaction, so the database refuses to go below zero. The Redis count is display only (1.8) | Short reservations at checkout start, released by a TTL. For flash sales, a queue in front of the hot SKU, or stock split across several counter rows |
| **Event volume** | Behavior events grow without bound and outnumber orders by orders of magnitude | Time-series collection with compressed buckets: 108 MB of events on 23.7 MB of disk (1.9). One extra index, chosen from query plans | Kafka buffer, retention with `expireAfterSeconds`, old events in object storage, daily rollups, sharding on `meta.user_id` (1.9) |
| **Rules a `CHECK` cannot express** | Rules across rows: one `ACTIVE` cart per user; `orders.tax_amount` = sum of the lines; per order item, shipped quantity ≤ ordered quantity; order status matches its shipments; an exchange variant belongs to the same product | The app enforces them. The data checks count violating rows for the cart and tax rules. Rules inside one row are `CHECK`s and `ENUM`s (REVISIONS 2) | Triggers, or a generated column for "one active cart" (`active_user_id` = `user_id` when `ACTIVE`, else `NULL`, with a unique key) |
| **Sales tax** | `tax_rate` is per state. Real US sales tax also depends on county, city, and product type (clothing is exempt in PA, NJ, and MN) | Tax is computed per line (`order_item.tax_amount`) and stored, so a partial refund returns the right tax (REVISIONS 4) | A tax engine (Avalara, Stripe Tax) with a tax code per product; or `tax_rate (jurisdiction, tax_category, effective_from)` and a tax category on `product` |
| **Stale recommendations** | Neo4j is copied nightly, so today's orders are missing from "bought together" | Accepted: co-purchase patterns change slowly. The graph can be rebuilt from MySQL at any time (1.10) | Stream new orders into Neo4j from the same CDC feed |
| **Growth of one MySQL node** | `orders`, `order_item`, and the history tables grow with every order | Indexes chosen from measured plans; every task under 2 s (Part 3) | Read replicas for order history; partition order tables by month; archive old status history |

## Known limits and how we would extend the schema

From building the MySQL schema and walking through Sarah's returns. None of these is needed by the 13 tasks.

| Limit | Today | Extension |
|---|---|---|
| Exchange for a variant with a different price | No rule for the difference | Record the original price on the exchange order, add `orders.credit_applied`, charge or refund only the difference |
| One return with a refund for one item and an exchange for another; exchange item out of stock → refund instead | The resolution is per request (`return_request.type`) | Move it to `return_item.resolution` and link refunds per item. `order_item.tax_amount` already gives the tax per line |
| Return shipping | Only `return_tracking_number`: no carrier, status history, or multiple boxes | `shipment.direction` (`OUTBOUND`, `RETURN`) plus a nullable `return_id`, reusing shipment status history and notifications |
| Advance exchange (ship the replacement before the return arrives) | Not supported | Reserved stock for the replacement, and a charge if the return never arrives |
| Shipping option per shipment | Chosen per order, though shipments can be split (`shipment_item`) | Move the option to `shipment`, like delivery groups |
| Stock per warehouse | One `stock_qty` per variant | `warehouse` and `inventory (variant_id, warehouse_id, qty)`; `stock_qty` becomes their sum |
| Shipping fees | Fixed per option | Rules by weight, destination, and order total (e.g. free over $35) |
