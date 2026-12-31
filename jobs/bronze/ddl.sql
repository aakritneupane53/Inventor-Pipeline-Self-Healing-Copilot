-- Bronze layer, stored in the schema "stg": the 6 source tables as received, plus control columns that start with "_".
--   _ingested_at       when we copied the row
--   _source_table      where it came from
--   _run_id            which run copied it (same value as in etl_log)
--   _order_updated_at  order lines only: updated_at of their order, because lines have no updated_at
CREATE NAMESPACE IF NOT EXISTS lakehouse.stg;
CREATE NAMESPACE IF NOT EXISTS lakehouse.logs;

CREATE TABLE IF NOT EXISTS lakehouse.stg.stores (
    store_id      INT,
    store_name    STRING,
    city          STRING,
    format        STRING,
    _ingested_at  TIMESTAMP,
    _source_table STRING,
    _run_id       STRING
) USING iceberg;

CREATE TABLE IF NOT EXISTS lakehouse.stg.suppliers (
    supplier_id    INT,
    supplier_name  STRING,
    lead_time_days INT,
    _ingested_at   TIMESTAMP,
    _source_table  STRING,
    _run_id        STRING
) USING iceberg;

CREATE TABLE IF NOT EXISTS lakehouse.stg.products (
    product_id    INT,
    product_name  STRING,
    category      STRING,
    brand         STRING,
    supplier_id   INT,
    reorder_level INT,
    _ingested_at  TIMESTAMP,
    _source_table STRING,
    _run_id       STRING
) USING iceberg;

CREATE TABLE IF NOT EXISTS lakehouse.stg.stock_movements (
    movement_id   BIGINT,
    store_id      INT,
    product_id    INT,
    movement_type STRING,
    quantity      INT,
    movement_ts   TIMESTAMP,
    updated_at    TIMESTAMP,
    _ingested_at  TIMESTAMP,
    _source_table STRING,
    _run_id       STRING
) USING iceberg;

CREATE TABLE IF NOT EXISTS lakehouse.stg.purchase_orders (
    po_id         INT,
    supplier_id   INT,
    store_id      INT,
    order_date    DATE,
    expected_date DATE,
    status        STRING,
    updated_at    TIMESTAMP,
    _ingested_at  TIMESTAMP,
    _source_table STRING,
    _run_id       STRING
) USING iceberg;

CREATE TABLE IF NOT EXISTS lakehouse.stg.purchase_order_lines (
    po_id             INT,
    line_no           INT,
    product_id        INT,
    qty_ordered       INT,
    qty_received      INT,
    unit_cost         DECIMAL(10, 2),
    _order_updated_at TIMESTAMP,
    _ingested_at      TIMESTAMP,
    _source_table     STRING,
    _run_id           STRING
) USING iceberg;

-- Used by all three layers. It is created here because Bronze always runs first.
CREATE TABLE IF NOT EXISTS lakehouse.logs.etl_log (
    run_id        STRING,
    step          STRING,
    table_name    STRING,
    started_at    TIMESTAMP,
    finished_at   TIMESTAMP,
    rows_read     BIGINT,
    rows_written  BIGINT,
    rows_rejected BIGINT,
    rows_fixed    BIGINT,
    status        STRING,
    error_message STRING
) USING iceberg
