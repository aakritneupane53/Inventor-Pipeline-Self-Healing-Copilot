-- The load log, used by all three layers: one row per table per step.
CREATE NAMESPACE IF NOT EXISTS lakehouse.logs;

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
