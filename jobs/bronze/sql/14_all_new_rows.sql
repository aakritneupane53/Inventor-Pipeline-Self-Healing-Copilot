-- For movements, orders and order lines: Postgres already returned only the newer rows, so keep them all.
CREATE OR REPLACE TEMP VIEW new_rows AS
SELECT * FROM source_rows
