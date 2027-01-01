-- Bronze layer, stored in the schema "stg": the 6 source tables as received, plus control columns that start with "_".
-- Every source column is text (STRING), so Bronze accepts any value. Silver converts them to real types.
--   _ingested_at       when we copied the row
--   _source_table      where it came from
--   _row_number        position of the row in its run, so identical copies can be told apart
--   _run_id            which run copied it (same value as in etl_log)
CREATE NAMESPACE IF NOT EXISTS lakehouse.stg;

CREATE TABLE IF NOT EXISTS lakehouse.stg.stores (
    store_id      STRING,
    store_name    STRING,
    city          STRING,
    format        STRING,
    _ingested_at  TIMESTAMP,
    _source_table STRING,
    _row_number   BIGINT,
    _run_id       STRING
) USING iceberg;

CREATE TABLE IF NOT EXISTS lakehouse.stg.suppliers (
    supplier_id    STRING,
    supplier_name  STRING,
    lead_time_days STRING,
    _ingested_at   TIMESTAMP,
    _source_table  STRING,
    _row_number    BIGINT,
    _run_id        STRING
) USING iceberg;

CREATE TABLE IF NOT EXISTS lakehouse.stg.products (
    product_id    STRING,
    product_name  STRING,
    category      STRING,
    brand         STRING,
    supplier_id   STRING,
    reorder_level STRING,
    _ingested_at  TIMESTAMP,
    _source_table STRING,
    _row_number   BIGINT,
    _run_id       STRING
) USING iceberg;

CREATE TABLE IF NOT EXISTS lakehouse.stg.stock_movements (
    movement_id   STRING,
    store_id      STRING,
    product_id    STRING,
    movement_type STRING,
    quantity      STRING,
    movement_ts   STRING,
    updated_at    STRING,
    _ingested_at  TIMESTAMP,
    _source_table STRING,
    _row_number   BIGINT,
    _run_id       STRING
) USING iceberg;

CREATE TABLE IF NOT EXISTS lakehouse.stg.purchase_orders (
    po_id         STRING,
    supplier_id   STRING,
    store_id      STRING,
    order_date    STRING,
    expected_date STRING,
    status        STRING,
    updated_at    STRING,
    _ingested_at  TIMESTAMP,
    _source_table STRING,
    _row_number   BIGINT,
    _run_id       STRING
) USING iceberg;

CREATE TABLE IF NOT EXISTS lakehouse.stg.purchase_order_lines (
    po_id             STRING,
    line_no           STRING,
    product_id        STRING,
    qty_ordered       STRING,
    qty_received      STRING,
    unit_cost         STRING,
    _ingested_at      TIMESTAMP,
    _source_table     STRING,
    _row_number       BIGINT,
    _run_id           STRING
) USING iceberg
