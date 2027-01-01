"""Shared by all jobs: read .sql files, read from Postgres, run DDL files, write the load log."""
import os
from pathlib import Path

POS_DB = "jdbc:postgresql://postgres:5432/pos_db"


def read_sql(path, **values):
    """Return the query in a .sql file, with placeholders such as {table} filled in."""
    return Path(path).read_text().format(**values)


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
    spark.sql(read_sql(Path(__file__).parent / "sql/01_insert_etl_log.sql"), args=row)
