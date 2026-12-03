-- Query indexes for the perf evaluation (#33), outside schema.sql so "before" can be measured again.
-- Applied and dropped on the loaded database by `python -m perf.indexes apply|drop`. One CREATE INDEX per line.
CREATE INDEX idx_product_variant_stock ON product_variant (stock_qty);
CREATE INDEX idx_cart_status ON cart (status);
CREATE INDEX idx_cart_created_status ON cart (created_at, status);
CREATE INDEX idx_orders_user_purchase ON orders (user_id, order_type, status, ordered_at);
