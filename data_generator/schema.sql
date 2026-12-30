-- Source tables in pos_db. Column names follow the project PDF; names it does not give are our own.
CREATE TABLE IF NOT EXISTS stores (
    store_id   int PRIMARY KEY,
    store_name text NOT NULL,
    city       text NOT NULL,
    format     text NOT NULL
);
CREATE TABLE IF NOT EXISTS suppliers (
    supplier_id    int PRIMARY KEY,
    supplier_name  text NOT NULL,
    lead_time_days int  NOT NULL
);
CREATE TABLE IF NOT EXISTS products (
    product_id    int PRIMARY KEY,
    product_name  text NOT NULL,
    category      text NOT NULL,
    brand         text NOT NULL,
    supplier_id   int  NOT NULL REFERENCES suppliers,
    reorder_level int  NOT NULL
);
-- No primary key or product foreign key: store devices can resend a movement or send an unknown product.
CREATE TABLE IF NOT EXISTS stock_movements (
    movement_id   bigint      NOT NULL,
    store_id      int         NOT NULL REFERENCES stores,
    product_id    int         NOT NULL,
    movement_type text        NOT NULL
        CHECK (movement_type IN ('RECEIPT', 'SALE', 'TRANSFER_IN', 'TRANSFER_OUT', 'WRITE_OFF')),
    quantity      int         NOT NULL,
    movement_ts   timestamptz NOT NULL,
    updated_at    timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS stock_movements_updated_at ON stock_movements (updated_at);
CREATE TABLE IF NOT EXISTS purchase_orders (
    po_id         int PRIMARY KEY,
    supplier_id   int         NOT NULL REFERENCES suppliers,
    store_id      int         NOT NULL REFERENCES stores,
    order_date    date        NOT NULL,
    expected_date date        NOT NULL,
    status        text        NOT NULL CHECK (status IN ('OPEN', 'PARTIAL', 'RECEIVED', 'CANCELLED')),
    updated_at    timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS purchase_order_lines (
    po_id        int            NOT NULL REFERENCES purchase_orders,
    line_no      int            NOT NULL,
    product_id   int            NOT NULL REFERENCES products,
    qty_ordered  int            NOT NULL,
    qty_received int            NOT NULL,
    unit_cost    numeric(10, 2) NOT NULL,
    PRIMARY KEY (po_id, line_no)
);
