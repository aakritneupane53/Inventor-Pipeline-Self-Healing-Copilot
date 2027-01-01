-- Source tables in pos_db. Column names follow the project PDF; names it does not give are our own.
-- There are no keys, NOT NULL or CHECK rules on purpose, so the generator can plant bad rows in every table.
-- IDs are uuid4 values.
CREATE TABLE IF NOT EXISTS stores (
    store_id   uuid,
    store_name text,
    city       text,
    format     text
);
CREATE TABLE IF NOT EXISTS suppliers (
    supplier_id    uuid,
    supplier_name  text,
    lead_time_days int
);
CREATE TABLE IF NOT EXISTS products (
    product_id    uuid,
    product_name  text,
    category      text,
    brand         text,
    supplier_id   uuid,
    reorder_level int
);
CREATE TABLE IF NOT EXISTS stock_movements (
    movement_id   uuid,
    store_id      uuid,
    product_id    uuid,
    movement_type text,         -- RECEIPT, SALE, TRANSFER_IN, TRANSFER_OUT or WRITE_OFF
    quantity      int,
    movement_ts   timestamptz,
    updated_at    timestamptz
);
CREATE TABLE IF NOT EXISTS purchase_orders (
    po_id         uuid,
    supplier_id   uuid,
    store_id      uuid,
    order_date    date,
    expected_date date,
    status        text,         -- OPEN, PARTIAL, RECEIVED or CANCELLED
    updated_at    timestamptz
);
CREATE TABLE IF NOT EXISTS purchase_order_lines (
    po_id        uuid,
    line_no      int,           -- position in the order: 1, 2, 3, ...
    product_id   uuid,
    qty_ordered  int,
    qty_received int,
    unit_cost    numeric(10, 2)
);
-- These only make lookups faster. They do not stop duplicates.
CREATE INDEX IF NOT EXISTS stock_movements_updated_at ON stock_movements (updated_at);
CREATE INDEX IF NOT EXISTS purchase_orders_po_id ON purchase_orders (po_id);
CREATE INDEX IF NOT EXISTS purchase_order_lines_po_id ON purchase_order_lines (po_id);

-- If a row is changed without a new updated_at, set it. Otherwise the pipeline would not see the change.
-- "Now" is the newest updated_at in stock_movements, because the data uses simulated time, not the real clock.
CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.updated_at IS NOT DISTINCT FROM OLD.updated_at THEN
        NEW.updated_at := (SELECT max(updated_at) FROM stock_movements);
    END IF;
    RETURN NEW;
END $$;
CREATE OR REPLACE TRIGGER set_updated_at BEFORE UPDATE ON stock_movements FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE OR REPLACE TRIGGER set_updated_at BEFORE UPDATE ON purchase_orders FOR EACH ROW EXECUTE FUNCTION set_updated_at();
