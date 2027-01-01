# Kailash Mart: Self-Healing Inventory Pipeline and Maintenance Copilot

Loads stock and purchasing data from PostgreSQL into Iceberg tables through Bronze, Silver and Gold layers, reproduces the small-file problem, and gives an AI copilot tools to report table health and clean up **only after a person presses Confirm**.

**Status (1 January 2027):** the environment, the data generator (uuid4 IDs, 8 planted defects) and the Bronze load are built and tested. The source and the lakehouse are empty, ready for a fresh start. Next is Silver, then Gold. The copilot and dashboard are not built yet.

The mentor's starter kit has not arrived, so the Docker setup and data generator here are our own, based on the project brief in `docs/`.

## Setup

Needs Docker with about 6 GB of memory available, and about 10 GB of free disk.

1. Create your settings file and fill in every value except `SCALE` and `ANTHROPIC_API_KEY`. The S3 secret key needs at least 8 characters.
   ```bash
   cp .env.example .env
   ```
2. Start everything and wait until it is healthy. The first run downloads and builds images.
   ```bash
   docker compose up -d --wait
   ```
3. Fill the source database with 12 months of data.
   ```bash
   docker compose exec jupyter python data_generator/generate.py --seed-all
   ```
4. Open Jupyter and run `notebooks/01_profiling.ipynb`.

| What | Address |
|---|---|
| Jupyter (log in with `JUPYTER_TOKEN`) | http://127.0.0.1:8888 |
| RustFS console (log in with the S3 keys) | http://127.0.0.1:9001/rustfs/console/ |
| Spark Connect | `sc://127.0.0.1:15002` |
| PostgreSQL, database `pos_db` | `127.0.0.1:5432` |

**Set `PG_USER` and `PG_PASSWORD` before the first start.** Postgres saves them when its database is created, so changing `.env` later breaks the login.

**DBeaver says `invalid value for parameter "TimeZone": "Asia/Katmandu"`?** Add `-Duser.timezone=Asia/Kathmandu` as the last line of `dbeaver.ini` and restart it.

`docker compose stop` pauses the stack and keeps the data. `docker compose down -v` deletes all of it.

## Data layers (Bronze is built, the rest is planned)

```
pos_db -> lakehouse.stg -> lakehouse.tmp -> lakehouse.retail
          Bronze           Silver           Gold
          exact copy       cleaned          final tables
                              |
                              +-> lakehouse.tmp.<table>_rejects (rows left out, with the reason)

Every step also writes to lakehouse.logs.etl_log
```

| Group | Tables |
|---|---:|
| Bronze | 6 |
| Silver | 6 |
| Rejects, one per Silver table | 6 |
| Gold, including `etl_watermark` | 8 |
| Load log | 1 |
| **Total in the lakehouse** | **27** |

PostgreSQL is only the source: the pipeline adds no tables to it.

Load Bronze. The first run copies everything; later runs add only new and changed rows:

```bash
docker compose exec -w /work/jobs jupyter python -m bronze.load_bronze
```

Run only one load at a time: two loads at once could both add the same new rows.

**If you see `database is locked`:** the catalog (the list of tables) is stuck. Restart it. This keeps the data, and you can then run the load again.

```bash
docker compose restart iceberg-rest
```

This should no longer happen: `docker-compose.yml` now gives the catalog one SQLite connection (`CATALOG_CLIENTS: "1"`). With the default of two, one could block the other.

Bronze adds these control columns:

| Column | Example | Why we need it |
|---|---|---|
| `_ingested_at` | `2026-12-31 05:10:29` | When we copied the row |
| `_source_table` | `pos_db.stock_movements` | Where it came from |
| `_run_id` | `20261231-051023` | Which run copied it; matches `etl_log` |
| `_row_number` | `1` | Position in its run, so identical copies can be told apart |

Example: sale 101 is sent twice with quantity `+3`, for product 2003, which does not exist.

| Layer | What is stored |
|---|---|
| Bronze | 2 rows, `+3`, product 2003 |
| Silver | 1 row, `-3`, product 2003 |
| Rejects | 1 row, `+3`, reason `duplicate` |
| Gold | 1 row, `-3`, product key `-1` ("Unknown") |

Wrong signs are fixed, not rejected, and unknown products are kept, so that no stock goes missing. For every table, Bronze rows = Silver rows + rejected rows.

`etl_log` gets one row per table per step. Example (made-up numbers, Silver is not built yet):

| step | table_name | rows_read | rows_written | rows_rejected | rows_fixed | status |
|---|---|---:|---:|---:|---:|---|
| bronze_to_silver | stock_movements | 1,000 | 990 | 10 | 3 | SUCCESS |

The brief asks only for the final tables. We add the rest to keep a raw copy, show each defect before and after its fix, and rebuild Gold without rereading PostgreSQL. The cost is more tables, more writes and more small files. The copilot maintains only the two Gold fact tables.

## Adding source data

```bash
docker compose exec jupyter python data_generator/generate.py --minutes 15   # one small batch of movements
docker compose exec jupyter python data_generator/generate.py --day          # a trading day, plus purchase order changes
```

Each batch continues from where the data ends, during opening hours (07:00 to 21:00 Nepal time). The seed is fixed, so the same commands give the same data. Store, supplier and product names are in `data_generator/catalog.json`.

`SCALE=0.1` gives about 200,000 movements. For the full 2,000,000, set `SCALE=1`, run `docker compose up -d`, then seed again with `--seed-all --reset`. **`--reset` deletes the existing source data.**

## Reading Iceberg manifest files

```bash
curl -fL -o tools/avro-tools.jar https://repo1.maven.org/maven2/org/apache/avro/avro-tools/1.12.0/avro-tools-1.12.0.jar
docker compose exec spark java -jar /opt/tools/avro-tools.jar tojson <file.avro>
```

## Tech stack

Spark 3.5.8 (one shared Spark Connect server), Iceberg 1.10.1 with its REST catalog, RustFS 1.0.7, PostgreSQL 16, Python 3.11 with packages locked by uv (`docker/jupyter/uv.lock`).

RustFS replaces the MinIO named in the brief, because MinIO's official images are no longer published. Both use the S3 protocol and the same ports.

## Planted defects

Our own test data contains 8 deliberate defects. See [docs/defects_and_handling.md](docs/defects_and_handling.md).
