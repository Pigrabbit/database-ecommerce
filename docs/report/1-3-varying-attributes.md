# 1.3 Varying product attributes

Products vary in two different ways, and the design treats them differently:

- **Descriptive attributes** are the same for every variant of a product: battery life and connectivity for headphones, material and care for a dress, dimensions for a vase.
- **Option attributes** split a product into SKUs: a dress comes in color × size, headphones only in color, a skillet in diameter, a vase in nothing.

Stock and price belong to a SKU, so options decide the rows that orders, carts, and returns point to.

## Approaches compared

| | JSON column in MySQL | Entity-attribute-value tables | Table per category | Document store (MongoDB) |
|---|---|---|---|---|
| Shape | `product.attributes JSON`, option columns or JSON on `product_variant` | `attribute(id, name, type)`, `product_attribute(product_id, attribute_id, value)` | `headphones(product_id, battery_life_h, …)`, `dresses(…)`, … | One document per product with `attributes` and `variants[].options` |
| New attribute or category | No migration for JSON. A new option column needs `ALTER TABLE` | New rows only | New table, new code paths | No migration. Validator checks shared fields only |
| Filtering and indexes | Needs generated columns or multi-valued indexes per path | Every filter is a self-join, values stored as text | Plain typed columns, easy to index | Indexes on any path, multikey on `variants[]` |
| Read a product page | One row plus variants | A pivot over many rows | Join to the right table, chosen at runtime | One document |
| Cross-category queries | Easy | Easy but slow | `UNION` over every category table | Easy |
| Types | Checked only by `JSON_SCHEMA_VALID` constraints | Lost unless one value column per type | Strong | `$jsonSchema` on shared fields, free-form inside `attributes` |

**Choice: MongoDB documents for attributes and options, MySQL for SKU, price, and stock.** EAV turns every read into a pivot, and a table per category means a schema change for each new department. A JSON column would work for descriptive attributes, but the catalog would still be split across columns and JSON, and searching it would still need a separate engine. A document keeps everything a product page shows in one read and lets each category have its own fields, while the data that needs transactions stays in MySQL. This follows the split in 1.1.

## How it is stored

One MongoDB document per MySQL `product` row, `_id` = `product_id`. Each element of `variants[]` corresponds to one MySQL `product_variant` row through `variant_id`. Example from [`schema/mongo/examples/products.json`](../../schema/mongo/examples/products.json):

```js
{
  _id: 1001, category_id: 6, category: "fashion", subcategory: "dresses",
  name: "Linen Summer Dress", base_price: 59.90,           // copies from MySQL (1.5)
  attributes: { material: "linen", care: "hand wash cold", fit: "regular", season: "summer" },
  variants: [
    { variant_id: 5001, sku: "DRS-1001-AQU-M", price: 59.90, color_family: "blue", options: { color: "aqua-blue", size: "M" } },
    { variant_id: 5002, sku: "DRS-1001-AQU-L", price: 59.90, color_family: "blue", options: { color: "aqua-blue", size: "L" } },
    { variant_id: 5003, sku: "DRS-1001-CRL-M", price: 64.90, color_family: "red",  options: { color: "coral",     size: "M" } }
  ]
}
```

```
-- matching MySQL rows (stock values are illustrative)
MySQL  product          (product_id 1001, category_id 6, name, base_price)
       product_variant  (variant_id 5001, product_id 1001, sku 'DRS-1001-AQU-M', price 59.90, stock_qty 12)
                        (variant_id 5002, product_id 1001, sku 'DRS-1001-AQU-L', price 59.90, stock_qty  0)
                        (variant_id 5003, product_id 1001, sku 'DRS-1001-CRL-M', price 64.90, stock_qty  4)
```

- **Per-variant stock** is `product_variant.stock_qty` in MySQL, and only there. Carts, order items, and exchanges reference `variant_id`, and checkout decrements stock in the same transaction that creates the order.
- A product with no options still has one variant (`options: {}`), so stock and order logic is the same for every product.
- Option values that tasks filter on are fixed: `size` is one of `XS`–`XL`, and each colored variant has a `color_family` (`aqua-blue` → `blue`). Task 4's "blue or size large" is then an indexable equality match, not a regex on color names.
- The validator requires IDs as Int64, prices as Decimal128, and at least one variant. It does not look inside `attributes` or `options`, which differ by category.

Attributes and options per top-level category (full field list in [`schema/mongo/README.md`](../../schema/mongo/README.md)):

| Category | `attributes` | `options` |
|---|---|---|
| fashion | `material`, `care`, `fit`, `season` | `color`, `size` |
| electronics | `battery_life_h`, `connectivity`, `bluetooth_version`, `weight_g`, `noise_cancelling` (headphones only) | `color` |
| home décor | `dimensions_cm {h, w, d}`, `material`, `ceramic_type` (vases only), `weight_g`, `care` | none |
| kitchen | `material`, `capacity_l` (cookware only), `dishwasher_safe`, `weight_g` | `diameter_cm` (cookware only) |
| books | `author`, `isbn`, `pages`, `language` | `format` |

On the generated data this is 5,500 product documents with 13,370 variants. Tasks 1 and 4 read only MongoDB (7.9 ms and 12.2 ms, `perf/results.md`), for example Task 4 in [`queries/task04.py`](../../queries/task04.py):

```js
db.products.find(
  { category: "fashion", $or: [ { "variants.color_family": "blue" }, { "variants.options.size": "L" } ] },
  { name: 1, subcategory: 1, base_price: 1, "variants.sku": 1, "variants.color_family": 1, "variants.options": 1 }
).sort({ _id: 1 })
```

## Trade-offs we accepted

- A query that combines options with stock needs both stores: options from MongoDB, then `stock_qty` from MySQL by `variant_id`. Task 3 does this the other way round (low stock in MySQL, then options from MongoDB). We read "available in blue or size large" in Task 4 as "offered in", which needs no stock (REVISIONS 16).
- The database cannot check that every `variant_id` in a document exists in MySQL, or the other way round. The app writes MySQL first and then upserts the document (1.6), and the data checks compare both stores row by row.
