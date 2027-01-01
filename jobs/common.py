"""Shared by all jobs: read .sql files, read from Postgres, run DDL files, write the load log."""
import os
from pathlib import Path

POS_DB = "jdbc:postgresql://postgres:5432/pos_db"


def read_sql(path):
    """Return the queries in a .sql file as a list. Queries end with ";", so do not use ";" in comments."""
    return [query for query in Path(path).read_text().split(";") if query.strip()]


def read_source(spark, table):
    """Connect to a Postgres table. Rows come 10,000 at a time; the default loads the whole table into memory."""
    return (spark.read.format("jdbc")
            .option("url", POS_DB)
            .option("dbtable", table)
            .option("user", os.environ["PG_USER"])
            .option("password", os.environ["PG_PASSWORD"])
            .option("fetchsize", 10_000)
            .load())


def run_ddl(spark, path):
    for statement in read_sql(path):
        spark.sql(statement)


def write_log(spark, **row):
    """Add one row to etl_log. Values are passed as parameters, so quotes in an error message are safe."""
    [insert] = read_sql(Path(__file__).parent / "sql/01_insert_etl_log.sql")
    spark.sql(insert, args=row)
