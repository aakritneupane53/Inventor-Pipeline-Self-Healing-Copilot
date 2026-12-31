"""Shared by all jobs: read from Postgres, run DDL files, write the load log."""
import os

LOG = "lakehouse.logs.etl_log"
POS_DB = "jdbc:postgresql://postgres:5432/pos_db"


def read_source(spark, query):
    """Run a query in Postgres. Rows come 10,000 at a time; the default loads the whole result into memory."""
    return (spark.read.format("jdbc")
            .option("url", POS_DB)
            .option("query", query)
            .option("user", os.environ["PG_USER"])
            .option("password", os.environ["PG_PASSWORD"])
            .option("fetchsize", 10_000)
            .load())


def run_ddl(spark, text):
    for statement in text.split(";"):
        if statement.strip():
            spark.sql(statement)


def write_log(spark, **row):
    """Add one row to etl_log. Values are passed as parameters, so quotes in an error message are safe."""
    spark.sql(f"""
        INSERT INTO {LOG}
        SELECT :run_id, :step, :table_name, :started_at, current_timestamp(), CAST(:rows_read AS BIGINT),
               CAST(:rows_written AS BIGINT), CAST(:rows_rejected AS BIGINT), CAST(:rows_fixed AS BIGINT),
               :status, CAST(:error_message AS STRING)
    """, args=row)
