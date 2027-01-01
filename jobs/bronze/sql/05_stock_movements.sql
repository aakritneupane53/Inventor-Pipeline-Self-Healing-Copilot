-- source_rows is the stock_movements table in Postgres. Python connects it, then runs these queries in order.

-- 1. Find the newest time in Bronze. Python puts it in place of {newest} below.
SELECT string(coalesce(max(updated_at), TIMESTAMP '1970-01-01')) FROM lakehouse.stg.stock_movements;

-- 2. Find the rows to add: source rows from that time on, minus the ones already in Bronze.
--    EXCEPT ALL counts copies, so a row that the source sends twice is kept twice.
CREATE OR REPLACE TEMP VIEW new_rows AS
SELECT movement_id, store_id, product_id, movement_type, quantity, movement_ts, updated_at
FROM source_rows
WHERE updated_at >= TIMESTAMP '{newest}' OR updated_at IS NULL
EXCEPT ALL
SELECT movement_id, store_id, product_id, movement_type, quantity, movement_ts, updated_at
FROM lakehouse.stg.stock_movements
WHERE updated_at >= TIMESTAMP '{newest}' OR updated_at IS NULL;

-- 3. Count them. If there are none, Python stops here and nothing is written.
SELECT count(*) FROM new_rows;

-- 4. Insert them with the control columns.
INSERT INTO lakehouse.stg.stock_movements BY NAME
SELECT *,
       'pos_db.stock_movements' AS _source_table,
       row_number() OVER (ORDER BY updated_at, movement_id) AS _row_number,
       current_timestamp() AS _ingested_at,
       '{run_id}' AS _run_id
FROM new_rows;

-- 5. Count what was written. Python checks it against the count above.
SELECT count(*) FROM lakehouse.stg.stock_movements WHERE _run_id = '{run_id}'
