-- Copies new and changed rows from pos_db.public.stores (Postgres) to lakehouse.stg.stores (Bronze).

-- 1. Turn every source column into text, then find the rows to add. There is no updated_at, so compare with the latest version in Bronze.
--    If any row of a store_id is new or different, take all source rows with that store_id.
--    <=> is an equals sign that also matches two empty values.
CREATE OR REPLACE TEMP VIEW new_stores AS
WITH source_as_text AS (
    SELECT CAST(store_id AS STRING) AS store_id,
           CAST(store_name AS STRING) AS store_name,
           CAST(city AS STRING) AS city,
           CAST(format AS STRING) AS format
    FROM pos_db.public.stores
),
latest_in_bronze AS (
    SELECT store_id, store_name, city, format
    FROM (SELECT *, rank() OVER (PARTITION BY store_id ORDER BY _ingested_at DESC) AS version
          FROM lakehouse.stg.stores)
    WHERE version = 1
),
changed AS (
    SELECT s.store_id
    FROM source_as_text s
    LEFT ANTI JOIN latest_in_bronze b
       ON s.store_id <=> b.store_id
      AND s.store_name <=> b.store_name
      AND s.city <=> b.city
      AND s.format <=> b.format
)
SELECT s.store_id, s.store_name, s.city, s.format
FROM source_as_text s
LEFT SEMI JOIN changed c ON s.store_id <=> c.store_id;

-- 2. Count them. If there are none, Python stops here and nothing is written.
SELECT count(*) FROM new_stores;

-- 3. Insert them with the control columns. Python passes the run's ID as :run_id.
INSERT INTO lakehouse.stg.stores BY NAME
SELECT *,
       'pos_db.stores' AS _source_table,
       row_number() OVER (ORDER BY store_id) AS _row_number,
       current_timestamp() AS _ingested_at,
       :run_id AS _run_id
FROM new_stores;

-- 4. Count what was written. Python checks it against the count above.
SELECT count(*) FROM lakehouse.stg.stores WHERE _run_id = :run_id
