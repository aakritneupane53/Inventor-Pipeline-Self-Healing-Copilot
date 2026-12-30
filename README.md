# Kailash Mart: Self-Healing Inventory Pipeline and Maintenance Copilot

Loads stock and purchasing data from PostgreSQL into Iceberg tables, reproduces the small-file problem, and gives an AI copilot tools to report table health and clean up **only after a person presses Confirm**.

**Status (30 December 2026):** the environment and sample data are ready, and source profiling is in progress. Next is Milestone 1, the initial load. The load jobs, copilot and dashboard are not built yet.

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

## Adding source data

```bash
docker compose exec jupyter python data_generator/generate.py --minutes 15   # one small batch of movements
docker compose exec jupyter python data_generator/generate.py --day          # a trading day, plus purchase order changes
```

Each batch continues from where the data ends, during opening hours (07:00 to 21:00 Nepal time). The seed is fixed, so the same commands give the same data.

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

Our own test data contains 6 deliberate defects. See [docs/planted_defects.md](docs/planted_defects.md).
