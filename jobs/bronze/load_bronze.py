"""Copy new and changed rows from pos_db into lakehouse.stg (Bronze), exactly as received.

  docker compose exec -w /work/jobs jupyter python -m bronze.load_bronze

The first run copies everything. A later run copies only what is new, or nothing.
Do not run it twice at the same time.
"""
from datetime import datetime, timezone
from pathlib import Path

from pyspark.sql import SparkSession

import common

SQL = Path(__file__).parent / "sql"


def load_all(spark, run_id):
    load(spark, run_id, "stores", "02_stores.sql")
    load(spark, run_id, "suppliers", "03_suppliers.sql")
    load(spark, run_id, "products", "04_products.sql")
    load(spark, run_id, "stock_movements", "05_stock_movements.sql")
    load(spark, run_id, "purchase_orders", "06_purchase_orders.sql")
    load(spark, run_id, "purchase_order_lines", "07_purchase_order_lines.sql")


def load(spark, run_id, table, sql_file):
    """Run one table's .sql file and write one row to etl_log."""
    log = dict(run_id=run_id, step="source_to_bronze", table_name=table, started_at=datetime.now(timezone.utc),
               rows_read=None, rows_written=None, rows_rejected=0, rows_fixed=0, status="SUCCESS", error_message=None)
    try:
        # Only movements has the first query: it is too big to compare whole, so it starts from the newest updated_at.
        *find_newest, find_new_rows, count_new, insert, count_written = common.read_sql(SQL / sql_file)

        common.read_source(spark, table).createOrReplaceTempView("source_rows")
        newest = spark.sql(find_newest[0]).first()[0] if find_newest else None
        spark.sql(find_new_rows.format(newest=newest))

        log["rows_read"] = spark.sql(count_new).first()[0]
        if log["rows_read"] == 0:
            print(f"{table}: no new rows")
            return

        spark.sql(insert.format(run_id=run_id))

        log["rows_written"] = spark.sql(count_written.format(run_id=run_id)).first()[0]
        if log["rows_written"] != log["rows_read"]:
            raise RuntimeError(f"{table}: read {log['rows_read']} rows but wrote {log['rows_written']}")
    except Exception as error:
        log["status"], log["error_message"] = "FAILED", str(error)[:1000]
        common.write_log(spark, **log)
        raise
    common.write_log(spark, **log)
    print(f"{table}: {log['rows_written']:,} rows added")


def main():
    spark = SparkSession.builder.getOrCreate()
    common.run_ddl(spark, SQL / "01_ddl.sql")
    run_id = f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
    print("run_id:", run_id)
    load_all(spark, run_id)


if __name__ == "__main__":
    main()
