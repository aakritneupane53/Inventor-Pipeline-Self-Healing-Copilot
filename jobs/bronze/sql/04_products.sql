-- Copies new and changed rows from pos_db.public.products (Postgres) to lakehouse.stg.products (Bronze).

-- 1. Turn every source column into text, then find the rows to add. There is no updated_at, so compare with the latest version in Bronze.
--    If any row of a product_id is new or different, take all source rows with that product_id.
--    <=> is an equals sign that also matches two empty values.
CREATE OR REPLACE TEMP VIEW new_products AS
WITH source_as_text AS (
    SELECT CAST(product_id AS STRING) AS product_id,
           CAST(product_name AS STRING) AS product_name,
           CAST(category AS STRING) AS category,
           CAST(brand AS STRING) AS brand,
           CAST(supplier_id AS STRING) AS supplier_id,
           CAST(reorder_level AS STRING) AS reorder_level
    FROM pos_db.public.products
),
latest_in_bronze AS (
    SELECT product_id, product_name, category, brand, supplier_id, reorder_level
    FROM (SELECT *, rank() OVER (PARTITION BY product_id ORDER BY _ingested_at DESC) AS version
          FROM lakehouse.stg.products)
    WHERE version = 1
),
changed AS (
    SELECT s.product_id
    FROM source_as_text s
    LEFT ANTI JOIN latest_in_bronze b
       ON s.product_id <=> b.product_id
      AND s.product_name <=> b.product_name
      AND s.category <=> b.category
      AND s.brand <=> b.brand
      AND s.supplier_id <=> b.supplier_id
      AND s.reorder_level <=> b.reorder_level
)
SELECT s.product_id, s.product_name, s.category, s.brand, s.supplier_id, s.reorder_level
FROM source_as_text s
LEFT SEMI JOIN changed c ON s.product_id <=> c.product_id;

-- 2. Count them. If there are none, Python stops here and nothing is written.
SELECT count(*) FROM new_products;

-- 3. Insert them with the control columns. Python passes the run's ID as :run_id.
INSERT INTO lakehouse.stg.products BY NAME
SELECT *,
       'pos_db.products' AS _source_table,
       row_number() OVER (ORDER BY product_id) AS _row_number,
       current_timestamp() AS _ingested_at,
       :run_id AS _run_id
FROM new_products;

-- 4. Count what was written. Python checks it against the count above.
SELECT count(*) FROM lakehouse.stg.products WHERE _run_id = :run_id
