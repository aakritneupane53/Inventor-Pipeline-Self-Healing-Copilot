-- Used by all 6 tables. Adds the new rows to Bronze with the control columns.
INSERT INTO lakehouse.stg.{table} BY NAME
SELECT *,
       current_timestamp() AS _ingested_at,
       'pos_db.{table}'    AS _source_table,
       '{run_id}'          AS _run_id
FROM new_rows
