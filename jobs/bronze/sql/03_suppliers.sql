-- Copies new and changed rows from pos_db.public.suppliers (Postgres) to lakehouse.stg.suppliers (Bronze).

-- 1. Turn every source column into text, then find the rows to add. There is no updated_at, so compare with the latest version in Bronze.
--    If any row of a supplier_id is new or different, take all source rows with that supplier_id.
--    <=> is an equals sign that also matches two empty values.
CREATE OR REPLACE TEMP VIEW new_suppliers AS
WITH source_as_text AS (
    SELECT CAST(supplier_id AS STRING) AS supplier_id,
           CAST(supplier_name AS STRING) AS supplier_name,
           CAST(lead_time_days AS STRING) AS lead_time_days
    FROM pos_db.public.suppliers
),
latest_in_bronze AS (
    SELECT supplier_id, supplier_name, lead_time_days
    FROM (SELECT *, rank() OVER (PARTITION BY supplier_id ORDER BY _ingested_at DESC) AS version
          FROM lakehouse.stg.suppliers)
    WHERE version = 1
),
changed AS (
    SELECT s.supplier_id
    FROM source_as_text s
    LEFT ANTI JOIN latest_in_bronze b
       ON s.supplier_id <=> b.supplier_id
      AND s.supplier_name <=> b.supplier_name
      AND s.lead_time_days <=> b.lead_time_days
)
SELECT s.supplier_id, s.supplier_name, s.lead_time_days
FROM source_as_text s
LEFT SEMI JOIN changed c ON s.supplier_id <=> c.supplier_id;

-- 2. Count them. If there are none, Python stops here and nothing is written.
SELECT count(*) FROM new_suppliers;

-- 3. Insert them with the control columns. Python passes the run's ID as :run_id.
INSERT INTO lakehouse.stg.suppliers BY NAME
SELECT *,
       'pos_db.suppliers' AS _source_table,
       row_number() OVER (ORDER BY supplier_id) AS _row_number,
       current_timestamp() AS _ingested_at,
       :run_id AS _run_id
FROM new_suppliers;

-- 4. Count what was written. Python checks it against the count above.
SELECT count(*) FROM lakehouse.stg.suppliers WHERE _run_id = :run_id
