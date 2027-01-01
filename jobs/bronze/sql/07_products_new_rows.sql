-- Keep the rows that differ from their newest copy in Bronze.
CREATE OR REPLACE TEMP VIEW new_rows AS
SELECT product_id, product_name, category, brand, supplier_id, reorder_level
FROM source_rows
EXCEPT
SELECT product_id, product_name, category, brand, supplier_id, reorder_level
FROM lakehouse.stg.products
WHERE (product_id, _ingested_at) IN (
    SELECT product_id, max(_ingested_at) FROM lakehouse.stg.products GROUP BY product_id)
