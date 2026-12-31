"""Copy new and changed rows from pos_db into lakehouse.stg (Bronze), exactly as received.

  docker compose exec -w /work/jobs jupyter python -m bronze.load_bronze

The first run copies everything. A later run copies only what is new, or nothing.
Do not run it twice at the same time.
"""
from datetime import datetime, timezone
from pathlib import Path

from pyspark.sql import SparkSession

import common


# Stores, suppliers and products have no updated_at.
# So we read the whole table and keep the rows that differ from their newest copy in Bronze.

def load_stores(spark, run_id):
    load(spark, run_id, "stores",
         source_query="SELECT * FROM stores",
         new_rows_query="""
             SELECT store_id, store_name, city, format
             FROM source_rows
             EXCEPT
             SELECT store_id, store_name, city, format
             FROM lakehouse.stg.stores
             WHERE (store_id, _ingested_at) IN (
                 SELECT store_id, max(_ingested_at) FROM lakehouse.stg.stores GROUP BY store_id)
         """)


def load_suppliers(spark, run_id):
    load(spark, run_id, "suppliers",
         source_query="SELECT * FROM suppliers",
         new_rows_query="""
             SELECT supplier_id, supplier_name, lead_time_days
             FROM source_rows
             EXCEPT
             SELECT supplier_id, supplier_name, lead_time_days
             FROM lakehouse.stg.suppliers
             WHERE (supplier_id, _ingested_at) IN (
                 SELECT supplier_id, max(_ingested_at) FROM lakehouse.stg.suppliers GROUP BY supplier_id)
         """)


def load_products(spark, run_id):
    load(spark, run_id, "products",
         source_query="SELECT * FROM products",
         new_rows_query="""
             SELECT product_id, product_name, category, brand, supplier_id, reorder_level
             FROM source_rows
             EXCEPT
             SELECT product_id, product_name, category, brand, supplier_id, reorder_level
             FROM lakehouse.stg.products
             WHERE (product_id, _ingested_at) IN (
                 SELECT product_id, max(_ingested_at) FROM lakehouse.stg.products GROUP BY product_id)
         """)


# Movements and orders have updated_at.
# So we ask Postgres only for rows newer than the newest one in Bronze.

def load_stock_movements(spark, run_id):
    newest = newest_time(spark, "SELECT string(max(updated_at)) FROM lakehouse.stg.stock_movements")
    load(spark, run_id, "stock_movements",
         source_query=f"SELECT * FROM stock_movements WHERE updated_at > '{newest}'",
         new_rows_query="SELECT * FROM source_rows")


def load_purchase_orders(spark, run_id):
    newest = newest_time(spark, "SELECT string(max(updated_at)) FROM lakehouse.stg.purchase_orders")
    load(spark, run_id, "purchase_orders",
         source_query=f"SELECT * FROM purchase_orders WHERE updated_at > '{newest}'",
         new_rows_query="SELECT * FROM source_rows")


def load_purchase_order_lines(spark, run_id):
    # Lines have no updated_at. Only their order shows that they changed (planted defect 4).
    newest = newest_time(spark, "SELECT string(max(_order_updated_at)) FROM lakehouse.stg.purchase_order_lines")
    load(spark, run_id, "purchase_order_lines",
         source_query=f"""
             SELECT l.*, o.updated_at AS _order_updated_at
             FROM purchase_order_lines l
             JOIN purchase_orders o ON o.po_id = l.po_id
             WHERE o.updated_at > '{newest}'
         """,
         new_rows_query="SELECT * FROM source_rows")


def newest_time(spark, query):
    """The newest time already in Bronze, or a very old date if the table is empty."""
    newest = spark.sql(query).first()[0]
    return f"{newest}+00" if newest else "1970-01-01"  # +00 because Spark runs in UTC


def load(spark, run_id, table, source_query, new_rows_query):
    """Read from Postgres, add the new rows to Bronze, and write one row to etl_log."""
    log = dict(run_id=run_id, step="source_to_bronze", table_name=table, started_at=datetime.now(timezone.utc),
               rows_read=None, rows_written=None, rows_rejected=0, rows_fixed=0, status="SUCCESS", error_message=None)
    try:
        common.read_source(spark, source_query).createOrReplaceTempView("source_rows")
        spark.sql(f"CREATE OR REPLACE TEMP VIEW new_rows AS {new_rows_query}")
        log["rows_read"] = spark.sql("SELECT count(*) FROM new_rows").first()[0]
        if log["rows_read"] == 0:
            print(f"{table}: no new rows")
            return

        spark.sql(f"""
            INSERT INTO lakehouse.stg.{table} BY NAME
            SELECT *,
                   current_timestamp() AS _ingested_at,
                   'pos_db.{table}'    AS _source_table,
                   '{run_id}'          AS _run_id
            FROM new_rows
        """)

        log["rows_written"] = spark.sql(
            f"SELECT count(*) FROM lakehouse.stg.{table} WHERE _run_id = '{run_id}'").first()[0]
        if log["rows_written"] != log["rows_read"]:
            raise RuntimeError(f"{table}: read {log['rows_read']} rows but wrote {log['rows_written']}")
    except Exception as error:
        log["status"], log["error_message"] = "FAILED", str(error)[:1000]
        common.write_log(spark, **log)
        raise
    common.write_log(spark, **log)
    print(f"{table}: {log['rows_written']:,} rows added")


def load_all(spark, run_id):
    load_stores(spark, run_id)
    load_suppliers(spark, run_id)
    load_products(spark, run_id)
    load_stock_movements(spark, run_id)
    load_purchase_orders(spark, run_id)
    load_purchase_order_lines(spark, run_id)


def main():
    spark = SparkSession.builder.getOrCreate()
    common.run_ddl(spark, (Path(__file__).parent / "ddl.sql").read_text())
    run_id = f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
    print("run_id:", run_id)
    load_all(spark, run_id)


if __name__ == "__main__":
    main()
