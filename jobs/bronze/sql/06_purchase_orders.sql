-- Copies new and changed rows from pos_db.public.purchase_orders (Postgres) to lakehouse.stg.purchase_orders (Bronze).

-- 1. Turn every source column into text, then find the rows to add. The table is small, so compare all of it with the latest version in Bronze.
--    If any row of a po_id is new or different, take all source rows with that po_id.
--    <=> is an equals sign that also matches two empty values.
CREATE OR REPLACE TEMP VIEW new_purchase_orders AS
WITH source_as_text AS (
    SELECT CAST(po_id AS STRING) AS po_id,
           CAST(supplier_id AS STRING) AS supplier_id,
           CAST(store_id AS STRING) AS store_id,
           CAST(order_date AS STRING) AS order_date,
           CAST(expected_date AS STRING) AS expected_date,
           CAST(status AS STRING) AS status,
           CAST(updated_at AS STRING) AS updated_at
    FROM pos_db.public.purchase_orders
),
latest_in_bronze AS (
    SELECT po_id, supplier_id, store_id, order_date, expected_date, status, updated_at
    FROM (SELECT *, rank() OVER (PARTITION BY po_id ORDER BY _ingested_at DESC) AS version
          FROM lakehouse.stg.purchase_orders)
    WHERE version = 1
),
changed AS (
    SELECT s.po_id
    FROM source_as_text s
    LEFT ANTI JOIN latest_in_bronze b
       ON s.po_id <=> b.po_id
      AND s.supplier_id <=> b.supplier_id
      AND s.store_id <=> b.store_id
      AND s.order_date <=> b.order_date
      AND s.expected_date <=> b.expected_date
      AND s.status <=> b.status
      AND s.updated_at <=> b.updated_at
)
SELECT s.po_id, s.supplier_id, s.store_id, s.order_date, s.expected_date, s.status, s.updated_at
FROM source_as_text s
LEFT SEMI JOIN changed c ON s.po_id <=> c.po_id;

-- 2. Count them. If there are none, Python stops here and nothing is written.
SELECT count(*) FROM new_purchase_orders;

-- 3. Insert them with the control columns. Python passes the run's ID as :run_id.
INSERT INTO lakehouse.stg.purchase_orders BY NAME
SELECT *,
       'pos_db.purchase_orders' AS _source_table,
       row_number() OVER (ORDER BY po_id) AS _row_number,
       current_timestamp() AS _ingested_at,
       :run_id AS _run_id
FROM new_purchase_orders;

-- 4. Count what was written. Python checks it against the count above.
SELECT count(*) FROM lakehouse.stg.purchase_orders WHERE _run_id = :run_id
