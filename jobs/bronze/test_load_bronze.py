"""Runs the real load against a small throwaway database and throwaway lakehouse tables."""
import os
from pathlib import Path

import psycopg
import pytest
from pyspark.sql import SparkSession

import common
from bronze import load_bronze

TABLES = ["stores", "suppliers", "products", "stock_movements", "purchase_orders", "purchase_order_lines"]
SCHEMA = Path("/work/data_generator/schema.sql")
ROWS = """
    INSERT INTO stores VALUES (1, 'A', 'Kathmandu', 'Express');
    INSERT INTO suppliers VALUES (1, 'S', 5);
    INSERT INTO products VALUES (1, 'P', 'Snacks', 'B', 1, 10);
    INSERT INTO stock_movements VALUES
        (1, 1, 1, 'SALE', 3, '2026-01-01 08:00+00', '2026-01-01 08:00:00.123456+00'),
        (1, 1, 1, 'SALE', 3, '2026-01-01 08:00+00', '2026-01-01 08:00:00.123456+00'),
        (2, 1, 999, 'SALE', -1, '2026-01-01 08:00+00', '2026-01-01 08:00+00');
    INSERT INTO purchase_orders VALUES (1, 1, 1, '2026-01-01', '2026-01-06', 'OPEN', '2026-01-01 08:00+00');
    INSERT INTO purchase_order_lines VALUES (1, 1, 1, 12, 0, 9.50);
"""


class ThrowawayTables:
    """Passes SQL to Spark, but swaps the schemas for throwaway ones: lakehouse.stg becomes lakehouse.test_stg."""
    def __init__(self, spark):
        self.spark, self.read = spark, spark.read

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
    common.run_ddl(spark, Path(load_bronze.__file__).with_name("ddl.sql").read_text())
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
