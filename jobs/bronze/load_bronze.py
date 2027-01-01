"""Copy new and changed rows from pos_db into lakehouse.stg (Bronze), exactly as received.

  docker compose exec -w /work/jobs jupyter python -m bronze.load_bronze

The first run copies everything. A later run copies only what is new, or nothing.
Do not run it twice at the same time.
"""
from datetime import datetime, timezone
from pathlib import Path

from pyspark.sql import SparkSession

import common
from common import read_sql

SQL = Path(__file__).parent / "sql"


# Stores, suppliers and products have no updated_at.
# So we read the whole table and keep the rows that differ from their newest copy in Bronze.

def load_stores(spark, run_id):
    load(spark, run_id, "stores",
         source_query=read_sql(SQL / "02_stores_source.sql"),
         new_rows_query=read_sql(SQL / "03_stores_new_rows.sql"))


def load_suppliers(spark, run_id):
    load(spark, run_id, "suppliers",
         source_query=read_sql(SQL / "04_suppliers_source.sql"),
         new_rows_query=read_sql(SQL / "05_suppliers_new_rows.sql"))


def load_products(spark, run_id):
    load(spark, run_id, "products",
         source_query=read_sql(SQL / "06_products_source.sql"),
         new_rows_query=read_sql(SQL / "07_products_new_rows.sql"))


# Movements, orders and order lines: we ask Postgres only for rows newer than the newest one in Bronze.

def load_stock_movements(spark, run_id):
    newest = newest_time(spark, read_sql(SQL / "08_stock_movements_newest.sql"))
    load(spark, run_id, "stock_movements",
         source_query=read_sql(SQL / "09_stock_movements_source.sql", newest=newest),
         new_rows_query=read_sql(SQL / "14_all_new_rows.sql"))


def load_purchase_orders(spark, run_id):
    newest = newest_time(spark, read_sql(SQL / "10_purchase_orders_newest.sql"))
    load(spark, run_id, "purchase_orders",
         source_query=read_sql(SQL / "11_purchase_orders_source.sql", newest=newest),
         new_rows_query=read_sql(SQL / "14_all_new_rows.sql"))


def load_purchase_order_lines(spark, run_id):
    newest = newest_time(spark, read_sql(SQL / "12_purchase_order_lines_newest.sql"))
    load(spark, run_id, "purchase_order_lines",
         source_query=read_sql(SQL / "13_purchase_order_lines_source.sql", newest=newest),
         new_rows_query=read_sql(SQL / "14_all_new_rows.sql"))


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
        spark.sql(new_rows_query)
        log["rows_read"] = spark.sql(read_sql(SQL / "15_count_new_rows.sql")).first()[0]
        if log["rows_read"] == 0:
            print(f"{table}: no new rows")
            return

        spark.sql(read_sql(SQL / "16_insert_new_rows.sql", table=table, run_id=run_id))

        log["rows_written"] = spark.sql(
            read_sql(SQL / "17_count_written_rows.sql", table=table, run_id=run_id)).first()[0]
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
    common.run_ddl(spark, read_sql(SQL / "01_ddl.sql"))
    run_id = f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
    print("run_id:", run_id)
    load_all(spark, run_id)


if __name__ == "__main__":
    main()
