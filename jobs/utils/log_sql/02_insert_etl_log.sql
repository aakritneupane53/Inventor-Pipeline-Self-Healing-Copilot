-- Used by all three layers. Adds one row to the load log.
INSERT INTO lakehouse.logs.etl_log
SELECT :run_id, :step, :table_name, :started_at, current_timestamp(), CAST(:rows_read AS BIGINT),
       CAST(:rows_written AS BIGINT), CAST(:rows_rejected AS BIGINT), CAST(:rows_fixed AS BIGINT),
       :status, CAST(:error_message AS STRING)
