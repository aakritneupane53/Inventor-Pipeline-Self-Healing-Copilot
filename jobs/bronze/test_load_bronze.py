"""Runs the real load against a small throwaway database and throwaway lakehouse tables."""
import os
import re
from pathlib import Path

import psycopg
import pytest
from pyspark.sql import SparkSession

from bronze import load_bronze
from utils import common

TABLES = ["stores", "suppliers", "products", "stock_movements", "purchase_orders", "purchase_order_lines"]
SCHEMA = Path("/work/data_generator/schema.sql")


def sql(text):
    """Turn #1 into a full uuid4 that ends in 1, so the rows below stay readable."""
    return re.sub(r"#(\d+)", lambda m: f"'00000000-0000-4000-8000-{int(m[1]):012}'", text)


ROWS = sql("""
    INSERT INTO stores VALUES (#1, 'A', 'Kathmandu', 'Express');
    INSERT INTO suppliers VALUES (#1, 'S', 5);
    INSERT INTO products VALUES (#1, 'P', 'Snacks', 'B', #1, 10);
    INSERT INTO stock_movements VALUES
        (#1, #1, #1, 'SALE', 3, '2026-01-01 08:00+00', '2026-01-01 08:00:00.123456+00'),
        (#1, #1, #1, 'SALE', 3, '2026-01-01 08:00+00', '2026-01-01 08:00:00.123456+00'),
        (#2, #1, #999, 'SALE', -1, '2026-01-01 08:00+00', '2026-01-01 08:00+00');
    INSERT INTO purchase_orders VALUES (#1, #1, #1, '2026-01-01', '2026-01-06', 'OPEN', '2026-01-01 08:00+00');
    INSERT INTO purchase_order_lines VALUES (#1, 1, #1, 12, 0, 9.50);
""")


class ThrowawayTables:
    """Passes SQL to Spark, but swaps the schemas for throwaway ones: lakehouse.stg becomes lakehouse.test_stg."""
    def __init__(self, spark):
        self.spark, self.conf = spark, spark.conf

    def sql(self, query, **options):
        return self.spark.sql(query.replace("lakehouse.", "lakehouse.test_"), **options)


def connect(database):
    return psycopg.connect(host="postgres", dbname=database, user=os.environ["PG_USER"],
                           password=os.environ["PG_PASSWORD"], autocommit=True)


@pytest.fixture
def db(monkeypatch):
    spark = ThrowawayTables(SparkSession.builder.getOrCreate())
    monkeypatch.setattr(common, "POS_DB", common.POS_DB.replace("pos_db", "test_stg"))

    def drop_all():
        for table in [*(f"stg.{t}" for t in TABLES), "logs.etl_log"]:
            spark.sql(f"DROP TABLE IF EXISTS lakehouse.{table} PURGE")
        spark.sql("DROP NAMESPACE IF EXISTS lakehouse.stg")
        spark.sql("DROP NAMESPACE IF EXISTS lakehouse.logs")
        with connect("postgres") as admin:
            admin.execute("DROP DATABASE IF EXISTS test_stg WITH (FORCE)")

    drop_all()
    with connect("postgres") as admin:
        admin.execute("CREATE DATABASE test_stg")
    common.connect_source(spark)
    common.create_log(spark)
    common.run_ddl(spark, load_bronze.SQL / "01_ddl.sql")
    with connect("test_stg") as conn:
        conn.execute(SCHEMA.read_text())
        conn.execute(ROWS)
        yield spark, conn
    drop_all()


def run(spark, run_id):
    """Load every table and return how many rows each one gained."""
    load_bronze.load_all(spark, run_id)
    return [spark.sql(f"SELECT count(*) FROM lakehouse.stg.{t} WHERE _run_id = '{run_id}'").first()[0]
            for t in TABLES]


def snapshots(spark):
    return [spark.sql(f"SELECT count(*) FROM lakehouse.{t}.snapshots").first()[0]
            for t in [*(f"stg.{t}" for t in TABLES), "logs.etl_log"]]


def test_only_new_and_changed_rows_are_added(db):
    spark, conn = db
    assert run(spark, "first") == [1, 1, 1, 3, 1, 1]  # the duplicate and the unknown product are kept

    before = snapshots(spark)
    assert run(spark, "nothing new") == [0] * 6
    assert snapshots(spark) == before  # no new files, not even in the log

    conn.execute("UPDATE products SET reorder_level = 20")
    conn.execute("UPDATE purchase_orders SET status = 'RECEIVED', updated_at = '2026-01-06 08:00+00'")
    conn.execute("UPDATE purchase_order_lines SET qty_received = 12")
    assert run(spark, "changes") == [0, 0, 1, 0, 1, 1]

    conn.execute("UPDATE products SET reorder_level = 10")  # back to a value Bronze has seen before
    assert run(spark, "changed back") == [0, 0, 1, 0, 0, 0]


def test_failure_is_logged_and_the_next_run_recovers(db):
    spark, conn = db
    conn.execute("ALTER TABLE products RENAME TO products_hidden")
    with pytest.raises(Exception):
        run(spark, "broken")
    log = spark.sql("SELECT table_name, status, error_message FROM lakehouse.logs.etl_log"
                    " WHERE run_id = 'broken' ORDER BY started_at").collect()
    assert [(r.table_name, r.status) for r in log] == [
        ("stores", "SUCCESS"), ("suppliers", "SUCCESS"), ("products", "FAILED")]
    assert "products" in log[-1].error_message

    conn.execute("ALTER TABLE products_hidden RENAME TO products")
    assert run(spark, "fixed") == [0, 0, 1, 3, 1, 1]


def test_every_source_row_is_kept_and_reruns_add_nothing(db):
    spark, conn = db
    conn.execute(sql("""
        INSERT INTO stores VALUES (#1, 'A', 'Kathmandu', 'Express'), (NULL, 'No ID', NULL, NULL);
        INSERT INTO suppliers VALUES (#1, 'S', 9);
        INSERT INTO products VALUES (#1, 'P', 'Snacks', 'B', #1, 10);
        INSERT INTO stock_movements VALUES (#3, #1, #1, 'SALE', NULL, '2026-01-01 08:00+00', NULL),
                                           (#3, #1, #1, 'SALE', NULL, '2026-01-01 08:00+00', NULL);
        INSERT INTO purchase_orders VALUES (#1, #1, #1, '2026-01-01', '2026-01-06', 'OPEN', '2026-01-01 08:00+00');
        INSERT INTO purchase_order_lines VALUES (#1, 1, #1, 12, 0, 9.50), (#900, 1, #1, 12, 0, 9.50);
    """))
    assert run(spark, "first") == [3, 2, 2, 5, 2, 3]  # copies, empty IDs and the line without an order are all kept
    assert [r[0] for r in spark.sql("SELECT _row_number FROM lakehouse.stg.stores ORDER BY 1").collect()] == [1, 2, 3]
    assert run(spark, "again") == [0] * 6

    # One of the two suppliers with ID 1 changes. Both are copied again, once.
    conn.execute("UPDATE suppliers SET lead_time_days = 7 WHERE lead_time_days = 9")
    # A movement arrives with the same updated_at as the newest one in Bronze.
    conn.execute(sql("INSERT INTO stock_movements VALUES"
                     " (#4, #1, #1, 'SALE', -2, '2026-01-01 08:00+00', '2026-01-01 08:00:00.123456+00')"))
    assert run(spark, "changes") == [0, 2, 0, 1, 0, 0]
    assert run(spark, "again after changes") == [0] * 6

    # Rows change, but nobody sets updated_at. The source sets it for movements; orders are compared whole.
    conn.execute(sql("UPDATE stock_movements SET quantity = -5 WHERE movement_id = #2"))
    conn.execute("ALTER TABLE purchase_orders DISABLE TRIGGER USER")
    conn.execute("UPDATE purchase_orders SET status = 'PARTIAL'")
    assert run(spark, "edits without updated_at") == [0, 0, 0, 1, 2, 0]
    assert run(spark, "again after edits") == [0] * 6


def test_every_source_column_is_stored_as_text(db):
    spark, _ = db
    run(spark, "first")
    for table in TABLES:
        columns = spark.sql(f"DESCRIBE TABLE lakehouse.stg.{table}").collect()
        assert {c.data_type for c in columns if not c.col_name.startswith("_")} == {"string"}, table

    # The text is exactly the source value, down to the microsecond. Times are in UTC.
    assert spark.sql("SELECT DISTINCT quantity, movement_ts, updated_at FROM lakehouse.stg.stock_movements"
                     " WHERE quantity = '3'").collect() == [
        ("3", "2026-01-01 08:00:00", "2026-01-01 08:00:00.123456")]
    assert spark.sql("SELECT line_no, qty_ordered, unit_cost FROM lakehouse.stg.purchase_order_lines").collect() == [
        ("1", "12", "9.50")]
    assert spark.sql("SELECT order_date, expected_date FROM lakehouse.stg.purchase_orders").collect() == [
        ("2026-01-01", "2026-01-06")]
