-- Keys only. Query indexes are added in #33.

CREATE TABLE users (
    user_id       BIGINT       NOT NULL AUTO_INCREMENT,
    email         VARCHAR(255) NOT NULL,
    name          VARCHAR(100) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    created_at    DATETIME     NOT NULL,
    PRIMARY KEY (user_id),
    UNIQUE KEY uk_users_email (email)
);

CREATE TABLE address (
    address_id     BIGINT       NOT NULL AUTO_INCREMENT,
    user_id        BIGINT       NOT NULL,
    recipient_name VARCHAR(100) NOT NULL,
    line1          VARCHAR(255) NOT NULL,
    line2          VARCHAR(255) NULL,
    city           VARCHAR(100) NOT NULL,
    state          CHAR(2)      NOT NULL,
    postal_code    VARCHAR(10)  NOT NULL,
    country        CHAR(2)      NOT NULL DEFAULT 'US',
    is_default     BOOLEAN      NOT NULL DEFAULT FALSE,
    PRIMARY KEY (address_id),
    CONSTRAINT fk_address_user FOREIGN KEY (user_id) REFERENCES users (user_id)
);

CREATE TABLE payment_method (
    payment_method_id BIGINT                       NOT NULL AUTO_INCREMENT,
    user_id           BIGINT                       NOT NULL,
    type              ENUM ('CARD', 'BANK_ACCOUNT') NOT NULL,
    provider          VARCHAR(50)                  NOT NULL,
    provider_token    VARCHAR(255)                 NOT NULL,
    brand             VARCHAR(50)                  NOT NULL,
    last4             CHAR(4)                      NOT NULL,
    exp_month         TINYINT                      NULL,
    exp_year          SMALLINT                     NULL,
    created_at        DATETIME                     NOT NULL,
    PRIMARY KEY (payment_method_id),
    UNIQUE KEY uk_payment_method_token (provider_token),
    CONSTRAINT fk_payment_method_user FOREIGN KEY (user_id) REFERENCES users (user_id),
    CONSTRAINT ck_payment_method_exp_month CHECK (exp_month BETWEEN 1 AND 12)
);

CREATE TABLE category (
    category_id BIGINT       NOT NULL AUTO_INCREMENT,
    parent_id   BIGINT       NULL,
    name        VARCHAR(100) NOT NULL,
    PRIMARY KEY (category_id),
    UNIQUE KEY uk_category_name (name),
    CONSTRAINT fk_category_parent FOREIGN KEY (parent_id) REFERENCES category (category_id)
);

CREATE TABLE return_policy (
    return_policy_id    BIGINT       NOT NULL AUTO_INCREMENT,
    category_id         BIGINT       NOT NULL,
    return_window_days  SMALLINT     NOT NULL,
    restocking_fee_rate DECIMAL(5, 4) NOT NULL DEFAULT 0,
    PRIMARY KEY (return_policy_id),
    UNIQUE KEY uk_return_policy_category (category_id),
    CONSTRAINT fk_return_policy_category FOREIGN KEY (category_id) REFERENCES category (category_id),
    CONSTRAINT ck_return_policy_rate CHECK (restocking_fee_rate BETWEEN 0 AND 1)
);

CREATE TABLE product (
    product_id  BIGINT         NOT NULL AUTO_INCREMENT,
    category_id BIGINT         NOT NULL,
    name        VARCHAR(255)   NOT NULL,
    base_price  DECIMAL(10, 2) NOT NULL,
    created_at  DATETIME       NOT NULL,
    PRIMARY KEY (product_id),
    CONSTRAINT fk_product_category FOREIGN KEY (category_id) REFERENCES category (category_id),
    CONSTRAINT ck_product_base_price CHECK (base_price >= 0)
);

CREATE TABLE product_variant (
    variant_id BIGINT         NOT NULL AUTO_INCREMENT,
    product_id BIGINT         NOT NULL,
    sku        VARCHAR(64)    NOT NULL,
    price      DECIMAL(10, 2) NOT NULL,
    stock_qty  INT            NOT NULL DEFAULT 0,
    PRIMARY KEY (variant_id),
    UNIQUE KEY uk_product_variant_sku (sku),
    CONSTRAINT fk_product_variant_product FOREIGN KEY (product_id) REFERENCES product (product_id),
    CONSTRAINT ck_product_variant_price CHECK (price >= 0),
    CONSTRAINT ck_product_variant_stock CHECK (stock_qty >= 0)
);

CREATE TABLE cart (
    cart_id     BIGINT                                         NOT NULL AUTO_INCREMENT,
    user_id     BIGINT                                         NOT NULL,
    status      ENUM ('ACTIVE', 'CONVERTED', 'ABANDONED')       NOT NULL DEFAULT 'ACTIVE',
    last_device ENUM ('DESKTOP', 'LAPTOP', 'TABLET', 'MOBILE') NOT NULL,
    created_at  DATETIME                                       NOT NULL,
    updated_at  DATETIME                                       NOT NULL,
    PRIMARY KEY (cart_id),
    CONSTRAINT fk_cart_user FOREIGN KEY (user_id) REFERENCES users (user_id)
);

CREATE TABLE cart_item (
    cart_id    BIGINT   NOT NULL,
    variant_id BIGINT   NOT NULL,
    quantity   INT      NOT NULL,
    added_at   DATETIME NOT NULL,
    PRIMARY KEY (cart_id, variant_id),
    CONSTRAINT fk_cart_item_cart FOREIGN KEY (cart_id) REFERENCES cart (cart_id),
    CONSTRAINT fk_cart_item_variant FOREIGN KEY (variant_id) REFERENCES product_variant (variant_id),
    CONSTRAINT ck_cart_item_quantity CHECK (quantity > 0)
);

CREATE TABLE shipping_option (
    shipping_option_id BIGINT         NOT NULL AUTO_INCREMENT,
    name               VARCHAR(50)    NOT NULL,
    fee                DECIMAL(10, 2) NOT NULL,
    min_days           TINYINT        NOT NULL,
    max_days           TINYINT        NOT NULL,
    is_active          BOOLEAN        NOT NULL DEFAULT TRUE,
    PRIMARY KEY (shipping_option_id),
    UNIQUE KEY uk_shipping_option_name (name),
    CONSTRAINT ck_shipping_option_fee CHECK (fee >= 0),
    CONSTRAINT ck_shipping_option_days CHECK (min_days <= max_days)
);

CREATE TABLE tax_rate (
    state CHAR(2)       NOT NULL,
    rate  DECIMAL(5, 4) NOT NULL,
    PRIMARY KEY (state),
    CONSTRAINT ck_tax_rate_rate CHECK (rate BETWEEN 0 AND 1)
);

CREATE TABLE orders (
    order_id               BIGINT                                                         NOT NULL AUTO_INCREMENT,
    user_id                BIGINT                                                         NOT NULL,
    cart_id                BIGINT                                                         NULL,
    address_id             BIGINT                                                         NOT NULL,
    shipping_option_id     BIGINT                                                         NOT NULL,
    order_type             ENUM ('PURCHASE', 'EXCHANGE')                                  NOT NULL DEFAULT 'PURCHASE',
    status                 ENUM ('PENDING', 'PAID', 'PARTIALLY_SHIPPED', 'SHIPPED', 'DELIVERED', 'CANCELLED') NOT NULL,
    subtotal               DECIMAL(10, 2)                                                 NOT NULL,
    tax_amount             DECIMAL(10, 2)                                                 NOT NULL,
    shipping_fee           DECIMAL(10, 2)                                                 NOT NULL,
    total                  DECIMAL(10, 2)                                                 NOT NULL,
    ordered_at             DATETIME                                                       NOT NULL,
    PRIMARY KEY (order_id),
    UNIQUE KEY uk_orders_cart (cart_id),
    CONSTRAINT fk_orders_user FOREIGN KEY (user_id) REFERENCES users (user_id),
    CONSTRAINT fk_orders_cart FOREIGN KEY (cart_id) REFERENCES cart (cart_id),
    CONSTRAINT fk_orders_address FOREIGN KEY (address_id) REFERENCES address (address_id),
    CONSTRAINT fk_orders_shipping_option FOREIGN KEY (shipping_option_id) REFERENCES shipping_option (shipping_option_id),
    CONSTRAINT ck_orders_total CHECK (total = subtotal + tax_amount + shipping_fee),
    CONSTRAINT ck_orders_type_cart CHECK ((order_type = 'PURCHASE') = (cart_id IS NOT NULL))
);

CREATE TABLE order_item (
    order_item_id BIGINT         NOT NULL AUTO_INCREMENT,
    order_id      BIGINT         NOT NULL,
    variant_id    BIGINT         NOT NULL,
    quantity      INT            NOT NULL,
    unit_price    DECIMAL(10, 2) NOT NULL,
    tax_amount    DECIMAL(10, 2) NOT NULL,
    PRIMARY KEY (order_item_id),
    UNIQUE KEY uk_order_item_order_variant (order_id, variant_id),
    CONSTRAINT fk_order_item_order FOREIGN KEY (order_id) REFERENCES orders (order_id),
    CONSTRAINT fk_order_item_variant FOREIGN KEY (variant_id) REFERENCES product_variant (variant_id),
    CONSTRAINT ck_order_item_quantity CHECK (quantity > 0),
    CONSTRAINT ck_order_item_unit_price CHECK (unit_price >= 0),
    CONSTRAINT ck_order_item_tax_amount CHECK (tax_amount >= 0)
);

CREATE TABLE payment (
    payment_id        BIGINT                                  NOT NULL AUTO_INCREMENT,
    order_id          BIGINT                                  NOT NULL,
    payment_method_id BIGINT                                  NOT NULL,
    amount            DECIMAL(10, 2)                          NOT NULL,
    status            ENUM ('PENDING', 'APPROVED', 'DECLINED') NOT NULL,
    provider_tx_id    VARCHAR(100)                            NULL,
    idempotency_key   VARCHAR(100)                            NOT NULL,
    created_at        DATETIME                                NOT NULL,
    approved_at       DATETIME                                NULL,
    PRIMARY KEY (payment_id),
    UNIQUE KEY uk_payment_provider_tx_id (provider_tx_id),
    UNIQUE KEY uk_payment_idempotency_key (idempotency_key),
    CONSTRAINT fk_payment_order FOREIGN KEY (order_id) REFERENCES orders (order_id),
    CONSTRAINT fk_payment_method FOREIGN KEY (payment_method_id) REFERENCES payment_method (payment_method_id),
    CONSTRAINT ck_payment_amount CHECK (amount >= 0)
);

CREATE TABLE shipment (
    shipment_id            BIGINT                                                                NOT NULL AUTO_INCREMENT,
    order_id               BIGINT                                                                NOT NULL,
    carrier                VARCHAR(50)                                                           NOT NULL,
    tracking_number        VARCHAR(64)                                                           NULL,
    status                 ENUM ('PENDING', 'LABEL_CREATED', 'IN_TRANSIT', 'DELIVERED', 'EXCEPTION') NOT NULL,
    expected_ship_date     DATE                                                                  NOT NULL,
    expected_delivery_date DATE                                                                  NOT NULL,
    shipped_at             DATETIME                                                              NULL,
    delivered_at           DATETIME                                                              NULL,
    PRIMARY KEY (shipment_id),
    UNIQUE KEY uk_shipment_tracking_number (tracking_number),
    CONSTRAINT fk_shipment_order FOREIGN KEY (order_id) REFERENCES orders (order_id),
    CONSTRAINT ck_shipment_dates CHECK (expected_ship_date <= expected_delivery_date)
);

CREATE TABLE shipment_item (
    shipment_id   BIGINT NOT NULL,
    order_item_id BIGINT NOT NULL,
    quantity      INT    NOT NULL,
    PRIMARY KEY (shipment_id, order_item_id),
    CONSTRAINT fk_shipment_item_shipment FOREIGN KEY (shipment_id) REFERENCES shipment (shipment_id),
    CONSTRAINT fk_shipment_item_order_item FOREIGN KEY (order_item_id) REFERENCES order_item (order_item_id),
    CONSTRAINT ck_shipment_item_quantity CHECK (quantity > 0)
);

CREATE TABLE order_status_history (
    id         BIGINT                                                         NOT NULL AUTO_INCREMENT,
    order_id   BIGINT                                                         NOT NULL,
    status     ENUM ('PENDING', 'PAID', 'PARTIALLY_SHIPPED', 'SHIPPED', 'DELIVERED', 'CANCELLED') NOT NULL,
    changed_at DATETIME                                                       NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT fk_order_status_history_order FOREIGN KEY (order_id) REFERENCES orders (order_id)
);

CREATE TABLE shipment_status_history (
    id          BIGINT                                                     NOT NULL AUTO_INCREMENT,
    shipment_id BIGINT                                                     NOT NULL,
    status      ENUM ('PENDING', 'LABEL_CREATED', 'IN_TRANSIT', 'DELIVERED', 'EXCEPTION') NOT NULL,
    changed_at  DATETIME                                                              NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT fk_shipment_status_history_shipment FOREIGN KEY (shipment_id) REFERENCES shipment (shipment_id)
);

CREATE TABLE return_request (
    return_id                 BIGINT                                                                        NOT NULL AUTO_INCREMENT,
    order_id                  BIGINT                                                                        NOT NULL,
    type                      ENUM ('REFUND', 'EXCHANGE')                                                    NOT NULL,
    status                    ENUM ('REQUESTED', 'APPROVED', 'IN_TRANSIT', 'RECEIVED', 'COMPLETED', 'REJECTED') NOT NULL,
    reason                    VARCHAR(255)                                                                  NOT NULL,
    return_shipping_option_id BIGINT                                                                        NULL,
    return_tracking_number    VARCHAR(64)                                                                   NULL,
    restocking_fee            DECIMAL(10, 2)                                                                NOT NULL DEFAULT 0,
    exchange_order_id         BIGINT                                                                        NULL,
    requested_at              DATETIME                                                                      NOT NULL,
    completed_at              DATETIME                                                                      NULL,
    PRIMARY KEY (return_id),
    UNIQUE KEY uk_return_request_exchange_order (exchange_order_id),
    CONSTRAINT fk_return_request_order FOREIGN KEY (order_id) REFERENCES orders (order_id),
    CONSTRAINT fk_return_request_shipping_option FOREIGN KEY (return_shipping_option_id) REFERENCES shipping_option (shipping_option_id),
    CONSTRAINT fk_return_request_exchange_order FOREIGN KEY (exchange_order_id) REFERENCES orders (order_id),
    CONSTRAINT ck_return_request_fee CHECK (restocking_fee >= 0),
    CONSTRAINT ck_return_request_exchange CHECK (type = 'EXCHANGE' OR exchange_order_id IS NULL)
);

CREATE TABLE return_item (
    return_item_id      BIGINT NOT NULL AUTO_INCREMENT,
    return_id           BIGINT NOT NULL,
    order_item_id       BIGINT NOT NULL,
    quantity            INT    NOT NULL,
    exchange_variant_id BIGINT NULL,
    PRIMARY KEY (return_item_id),
    UNIQUE KEY uk_return_item_return_order_item (return_id, order_item_id),
    CONSTRAINT fk_return_item_return FOREIGN KEY (return_id) REFERENCES return_request (return_id),
    CONSTRAINT fk_return_item_order_item FOREIGN KEY (order_item_id) REFERENCES order_item (order_item_id),
    CONSTRAINT fk_return_item_exchange_variant FOREIGN KEY (exchange_variant_id) REFERENCES product_variant (variant_id),
    CONSTRAINT ck_return_item_quantity CHECK (quantity > 0)
);

CREATE TABLE refund (
    refund_id          BIGINT                                 NOT NULL AUTO_INCREMENT,
    return_id          BIGINT                                 NOT NULL,
    payment_id         BIGINT                                 NOT NULL,
    amount             DECIMAL(10, 2)                         NOT NULL,
    status             ENUM ('PENDING', 'COMPLETED', 'FAILED') NOT NULL,
    provider_refund_id VARCHAR(100)                           NULL,
    created_at         DATETIME                               NOT NULL,
    completed_at       DATETIME                               NULL,
    PRIMARY KEY (refund_id),
    UNIQUE KEY uk_refund_return (return_id),
    UNIQUE KEY uk_refund_provider_refund_id (provider_refund_id),
    CONSTRAINT fk_refund_return FOREIGN KEY (return_id) REFERENCES return_request (return_id),
    CONSTRAINT fk_refund_payment FOREIGN KEY (payment_id) REFERENCES payment (payment_id),
    CONSTRAINT ck_refund_amount CHECK (amount >= 0)
);

CREATE TABLE return_status_history (
    id         BIGINT                                                                        NOT NULL AUTO_INCREMENT,
    return_id  BIGINT                                                                        NOT NULL,
    status     ENUM ('REQUESTED', 'APPROVED', 'IN_TRANSIT', 'RECEIVED', 'COMPLETED', 'REJECTED') NOT NULL,
    changed_at DATETIME                                                                      NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT fk_return_status_history_return FOREIGN KEY (return_id) REFERENCES return_request (return_id)
);

CREATE TABLE notification (
    notification_id BIGINT                                                  NOT NULL AUTO_INCREMENT,
    user_id         BIGINT                                                  NOT NULL,
    order_id        BIGINT                                                  NULL,
    return_id       BIGINT                                                  NULL,
    idempotency_key VARCHAR(100)                                            NOT NULL,
    channel         ENUM ('EMAIL', 'PUSH', 'SMS')                            NOT NULL,
    type            ENUM ('ORDER_STATUS', 'SHIPMENT_STATUS', 'RETURN_STATUS') NOT NULL,
    status          ENUM ('PENDING', 'SENT', 'FAILED')                       NOT NULL,
    created_at      DATETIME                                                NOT NULL,
    sent_at         DATETIME                                                NULL,
    PRIMARY KEY (notification_id),
    UNIQUE KEY uk_notification_idempotency_key (idempotency_key),
    CONSTRAINT fk_notification_user FOREIGN KEY (user_id) REFERENCES users (user_id),
    CONSTRAINT fk_notification_order FOREIGN KEY (order_id) REFERENCES orders (order_id),
    CONSTRAINT fk_notification_return FOREIGN KEY (return_id) REFERENCES return_request (return_id),
    CONSTRAINT ck_notification_target CHECK ((order_id IS NULL) <> (return_id IS NULL))
);
