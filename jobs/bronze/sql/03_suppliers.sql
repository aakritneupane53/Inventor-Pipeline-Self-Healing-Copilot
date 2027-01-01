-- source_rows is the suppliers table in Postgres. Python connects it, then runs these queries in order.

-- 1. Find the rows to add. There is no updated_at, so compare with the latest version in Bronze.
--    If any row of a supplier_id is new or different, take all source rows with that supplier_id.
--    <=> is an equals sign that also matches two empty values.
CREATE OR REPLACE TEMP VIEW new_rows AS
WITH latest_in_bronze AS (
    SELECT supplier_id, supplier_name, lead_time_days
    FROM (SELECT *, rank() OVER (PARTITION BY supplier_id ORDER BY _ingested_at DESC) AS version
          FROM lakehouse.stg.suppliers)
    WHERE version = 1
),
changed AS (
    SELECT s.supplier_id
    FROM source_rows s
    LEFT ANTI JOIN latest_in_bronze b
       ON s.supplier_id <=> b.supplier_id
      AND s.supplier_name <=> b.supplier_name
      AND s.lead_time_days <=> b.lead_time_days
)
SELECT s.supplier_id, s.supplier_name, s.lead_time_days
FROM source_rows s
LEFT SEMI JOIN changed c ON s.supplier_id <=> c.supplier_id;

-- 2. Count them. If there are none, Python stops here and nothing is written.
SELECT count(*) FROM new_rows;

-- 3. Insert them with the control columns.
INSERT INTO lakehouse.stg.suppliers BY NAME
SELECT *,
       'pos_db.suppliers' AS _source_table,
       row_number() OVER (ORDER BY supplier_id) AS _row_number,
       current_timestamp() AS _ingested_at,
       '{run_id}' AS _run_id
FROM new_rows;

-- 4. Count what was written. Python checks it against the count above.
SELECT count(*) FROM lakehouse.stg.suppliers WHERE _run_id = '{run_id}'
