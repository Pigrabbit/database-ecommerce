const target = db.getSiblingDB(process.env.MONGO_INITDB_DATABASE || "ecommerce");

target.createCollection("products", {
  validator: {
    $jsonSchema: {
      bsonType: "object",
      required: ["_id", "category_id", "category", "subcategory", "name", "base_price", "attributes", "variants", "created_at"],
      properties: {
        _id: { bsonType: "long" },
        category_id: { bsonType: "long" },
        category: { bsonType: "string" },
        subcategory: { bsonType: "string" },
        name: { bsonType: "string" },
        description: { bsonType: "string" },
        base_price: { bsonType: "decimal" },
        attributes: { bsonType: "object" },
        variants: {
          bsonType: "array",
          minItems: 1,
          items: {
            bsonType: "object",
            required: ["variant_id", "sku", "price", "options"],
            properties: {
              variant_id: { bsonType: "long" },
              sku: { bsonType: "string" },
              price: { bsonType: "decimal" },
              color_family: { bsonType: "string" },
              options: { bsonType: "object" },
            },
          },
        },
        created_at: { bsonType: "date" },
      },
    },
  },
  validationLevel: "strict",
  validationAction: "error",
});

target.products.createIndex(
  { name: "text", category: "text", subcategory: "text", description: "text" },
  { name: "products_text", weights: { name: 10, subcategory: 5, category: 3, description: 1 }, default_language: "english" },
);

target.createCollection("events", {
  timeseries: { timeField: "ts", metaField: "meta", granularity: "hours" },
});
