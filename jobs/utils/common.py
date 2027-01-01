"""Shared by all jobs: read .sql files, connect to Postgres, run DDL files, write the load log."""
import os
from pathlib import Path

POS_DB = "jdbc:postgresql://postgres:5432/pos_db"
LOG_SQL = Path(__file__).parent / "log_sql"


def read_sql(path):
    """Return the queries in a .sql file as a list. Queries end with ";", so do not use ";" in comments."""
    return [query for query in Path(path).read_text().split(";") if query.strip()]


def connect_source(spark):
    """Let SQL read the Postgres tables by name, as pos_db.public.<table>. The password stays out of the .sql files."""
    spark.conf.set("spark.sql.catalog.pos_db",
                   "org.apache.spark.sql.execution.datasources.v2.jdbc.JDBCTableCatalog")
    spark.conf.set("spark.sql.catalog.pos_db.url", POS_DB)
    spark.conf.set("spark.sql.catalog.pos_db.driver", "org.postgresql.Driver")
    spark.conf.set("spark.sql.catalog.pos_db.user", os.environ["PG_USER"])
    spark.conf.set("spark.sql.catalog.pos_db.password", os.environ["PG_PASSWORD"])
    # Read 10,000 rows at a time. The default loads the whole table into memory.
    spark.conf.set("spark.sql.catalog.pos_db.fetchsize", "10000")


def run_ddl(spark, path):
    for statement in read_sql(path):
        spark.sql(statement)


def create_log(spark):
    run_ddl(spark, LOG_SQL / "01_create_etl_log.sql")


def write_log(spark, **row):
    """Add one row to etl_log. Values are passed as parameters, so quotes in an error message are safe."""
    [insert] = read_sql(LOG_SQL / "02_insert_etl_log.sql")
    spark.sql(insert, args=row)
