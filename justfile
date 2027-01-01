# Short commands for this project. Run `just` to see them all.

generate := "docker compose exec jupyter python data_generator/generate.py"
in_jobs := "docker compose exec -w /work/jobs jupyter python -m"

# List all commands
default:
    @just --list --unsorted

# Start everything and wait until it is healthy (needs .env)
up:
    docker compose up -d --wait

# Stop everything, keep the data
stop:
    docker compose stop

# Show which services are running
ps:
    docker compose ps

# Restart the catalog if you see "database is locked" (keeps the data)
restart-catalog:
    docker compose restart iceberg-rest

# Fill the empty source database with 12 months of data
seed:
    {{ generate }} --seed-all

# DELETE all source data and fill it again
[confirm("This deletes all data in pos_db and fills it again. Continue? (y/N)")]
reseed:
    {{ generate }} --seed-all --reset

# Add a small batch of movements, in steps of 15 minutes: just minutes 30
minutes n="15":
    {{ generate }} --minutes {{ n }}

# Add one trading day, plus changes to orders, stores, suppliers and products
day:
    {{ generate }} --day

# Load new and changed rows into Bronze
bronze:
    {{ in_jobs }} bronze.load_bronze

# Show the load log: how many rows each run added
log:
    docker compose exec jupyter python -c 'from pyspark.sql import SparkSession; SparkSession.builder.getOrCreate().sql("SELECT run_id, step, table_name, rows_read, rows_written, status FROM lakehouse.logs.etl_log ORDER BY started_at").show(200, False)'

# Run all tests (do not load Bronze at the same time)
test: test-generator test-bronze

# Test the data generator
test-generator:
    docker compose exec jupyter python -m pytest -p no:cacheprovider data_generator

# Test the Bronze load, in temporary tables
test-bronze:
    {{ in_jobs }} pytest -p no:cacheprovider bronze
