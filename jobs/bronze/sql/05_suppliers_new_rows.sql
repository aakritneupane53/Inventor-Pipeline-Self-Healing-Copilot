-- Keep the rows that differ from their newest copy in Bronze.
CREATE OR REPLACE TEMP VIEW new_rows AS
SELECT supplier_id, supplier_name, lead_time_days
FROM source_rows
EXCEPT
SELECT supplier_id, supplier_name, lead_time_days
FROM lakehouse.stg.suppliers
WHERE (supplier_id, _ingested_at) IN (
    SELECT supplier_id, max(_ingested_at) FROM lakehouse.stg.suppliers GROUP BY supplier_id)
