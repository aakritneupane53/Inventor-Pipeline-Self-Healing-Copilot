-- Keep the rows that differ from their newest copy in Bronze.
CREATE OR REPLACE TEMP VIEW new_rows AS
SELECT store_id, store_name, city, format
FROM source_rows
EXCEPT
SELECT store_id, store_name, city, format
FROM lakehouse.stg.stores
WHERE (store_id, _ingested_at) IN (
    SELECT store_id, max(_ingested_at) FROM lakehouse.stg.stores GROUP BY store_id)
