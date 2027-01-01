-- Copies new and changed rows from pos_db.public.purchase_order_lines (Postgres) to lakehouse.stg.purchase_order_lines (Bronze).

-- 1. Turn every source column into text, then find the rows to add. There is no updated_at, so compare with the latest version in Bronze.
--    If any row of a po_id and line_no is new or different, take all source rows with that po_id and line_no.
--    <=> is an equals sign that also matches two empty values.
CREATE OR REPLACE TEMP VIEW new_purchase_order_lines AS
WITH source_as_text AS (
    SELECT CAST(po_id AS STRING) AS po_id,
           CAST(line_no AS STRING) AS line_no,
           CAST(product_id AS STRING) AS product_id,
           CAST(qty_ordered AS STRING) AS qty_ordered,
           CAST(qty_received AS STRING) AS qty_received,
           CAST(unit_cost AS STRING) AS unit_cost
    FROM pos_db.public.purchase_order_lines
),
latest_in_bronze AS (
    SELECT po_id, line_no, product_id, qty_ordered, qty_received, unit_cost
    FROM (SELECT *, rank() OVER (PARTITION BY po_id, line_no ORDER BY _ingested_at DESC) AS version
          FROM lakehouse.stg.purchase_order_lines)
    WHERE version = 1
),
changed AS (
    SELECT s.po_id, s.line_no
    FROM source_as_text s
    LEFT ANTI JOIN latest_in_bronze b
       ON s.po_id <=> b.po_id
      AND s.line_no <=> b.line_no
      AND s.product_id <=> b.product_id
      AND s.qty_ordered <=> b.qty_ordered
      AND s.qty_received <=> b.qty_received
      AND s.unit_cost <=> b.unit_cost
)
SELECT s.po_id, s.line_no, s.product_id, s.qty_ordered, s.qty_received, s.unit_cost
FROM source_as_text s
LEFT SEMI JOIN changed c ON s.po_id <=> c.po_id AND s.line_no <=> c.line_no;

-- 2. Count them. If there are none, Python stops here and nothing is written.
SELECT count(*) FROM new_purchase_order_lines;

-- 3. Insert them with the control columns. Python passes the run's ID as :run_id.
INSERT INTO lakehouse.stg.purchase_order_lines BY NAME
SELECT *,
       'pos_db.purchase_order_lines' AS _source_table,
       row_number() OVER (ORDER BY po_id, line_no) AS _row_number,
       current_timestamp() AS _ingested_at,
       :run_id AS _run_id
FROM new_purchase_order_lines;

-- 4. Count what was written. Python checks it against the count above.
SELECT count(*) FROM lakehouse.stg.purchase_order_lines WHERE _run_id = :run_id
