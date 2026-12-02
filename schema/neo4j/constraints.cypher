// Uniqueness constraints for the co-purchase graph (see README.md).
// Run before loading (#16): MERGE on an unconstrained property scans every node with that label.
// Each constraint also creates the index that MERGE and the queries use. Safe to run twice.

CREATE CONSTRAINT user_id IF NOT EXISTS
FOR (n:User) REQUIRE n.user_id IS UNIQUE;

CREATE CONSTRAINT product_id IF NOT EXISTS
FOR (n:Product) REQUIRE n.product_id IS UNIQUE;

CREATE CONSTRAINT category_id IF NOT EXISTS
FOR (n:Category) REQUIRE n.category_id IS UNIQUE;

CREATE CONSTRAINT category_name IF NOT EXISTS
FOR (n:Category) REQUIRE n.name IS UNIQUE;

CREATE CONSTRAINT order_id IF NOT EXISTS
FOR (n:Order) REQUIRE n.order_id IS UNIQUE;

CREATE CONSTRAINT contains_order_item_id IF NOT EXISTS
FOR ()-[r:CONTAINS]-() REQUIRE r.order_item_id IS UNIQUE;
