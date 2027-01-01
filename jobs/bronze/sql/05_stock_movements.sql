-- Copies new and changed rows from pos_db.public.stock_movements (Postgres) to lakehouse.stg.stock_movements (Bronze).

-- 1. Find the rows to add: source rows from the newest time in Bronze on, minus the ones already in Bronze.
--    EXCEPT ALL counts copies, so a row that the source sends twice is kept twice.
--    Every source column is stored as text. updated_at is turned back into a time only to compare it.
CREATE OR REPLACE TEMP VIEW new_stock_movements AS
WITH newest_in_bronze AS (
    SELECT coalesce(max(CAST(updated_at AS TIMESTAMP)), TIMESTAMP '1970-01-01') AS newest
    FROM lakehouse.stg.stock_movements
)
SELECT CAST(movement_id AS STRING) AS movement_id,
       CAST(store_id AS STRING) AS store_id,
       CAST(product_id AS STRING) AS product_id,
       CAST(movement_type AS STRING) AS movement_type,
       CAST(quantity AS STRING) AS quantity,
       CAST(movement_ts AS STRING) AS movement_ts,
       CAST(updated_at AS STRING) AS updated_at
FROM pos_db.public.stock_movements
WHERE updated_at >= (SELECT newest FROM newest_in_bronze) OR updated_at IS NULL
EXCEPT ALL
SELECT movement_id, store_id, product_id, movement_type, quantity, movement_ts, updated_at
FROM lakehouse.stg.stock_movements
WHERE CAST(updated_at AS TIMESTAMP) >= (SELECT newest FROM newest_in_bronze) OR updated_at IS NULL;

-- 2. Count them. If there are none, Python stops here and nothing is written.
SELECT count(*) FROM new_stock_movements;

-- 3. Insert them with the control columns. Python passes the run's ID as :run_id.
INSERT INTO lakehouse.stg.stock_movements BY NAME
SELECT *,
       'pos_db.stock_movements' AS _source_table,
       row_number() OVER (ORDER BY updated_at, movement_id) AS _row_number,
       current_timestamp() AS _ingested_at,
       :run_id AS _run_id
FROM new_stock_movements;

-- 4. Count what was written. Python checks it against the count above.
SELECT count(*) FROM lakehouse.stg.stock_movements WHERE _run_id = :run_id
