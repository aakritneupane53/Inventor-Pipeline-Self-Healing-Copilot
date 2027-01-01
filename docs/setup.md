# Project setup

How the project is put together and how the parts talk to each other. For the quick start, see the [README](../README.md).

## The big picture

```
Your laptop                      Docker network: self-healing-copilot_default
-----------                      ------------------------------------------------------
browser, 8888 ----------------->  jupyter ----- Spark Connect, 15002 ----> spark
                                     |                                     |  |  |
DBeaver, 5432 ----------------->  postgres <------------- JDBC, 5432 ------+  |  |
                                                                              |  |
                                  iceberg-rest <------ table list, 8181 ------+  |
                                     |                                           |
browser, 9001 ----------------->  rustfs <------------- files, 9000 -------------+
```

Jupyter also connects to `postgres` directly, because the data generator writes there.

## Containers

Everything is defined in `docker-compose.yml`.

| Container | Job | Image | Memory limit |
|---|---|---|---:|
| `postgres` | The source database, `pos_db` | `postgres:16` | 512 MB |
| `rustfs` | Stores the lakehouse files. Works like Amazon S3, on your laptop. | `rustfs/rustfs:1.0.7` | 512 MB |
| `create-bucket` | Creates the `lakehouse` bucket, then stops. `Exited (0)` is normal. | `rustfs/rustfs:1.0.7` | – |
| `iceberg-rest` | The catalog: knows which tables exist and where their current files are | `apache/iceberg-rest-fixture:1.10.1` | 512 MB |
| `spark` | Does all the data work | Built from `docker/spark` (Spark 3.5.8) | 3 GB |
| `jupyter` | Runs the notebooks, jobs, generator and tests. Sends its Spark work to `spark`. | Built from `docker/jupyter` (Python 3.11) | 768 MB |

**Start order:** `postgres` and `rustfs` -> `create-bucket` -> `iceberg-rest` -> `spark` -> `jupyter`. Each one waits until the one before it is healthy.

## Networking

Docker Compose puts all containers in one private network. The address depends on where you connect from:

| Service | From another container | From your laptop |
|---|---|---|
| PostgreSQL | `postgres:5432` | `127.0.0.1:5432` |
| Files (S3) | `rustfs:9000` | `127.0.0.1:9000` |
| RustFS console | – | http://127.0.0.1:9001/rustfs/console/ |
| Catalog | `iceberg-rest:8181` | Not reachable |
| Spark Connect | `spark:15002` | `127.0.0.1:15002` |
| Jupyter | – | http://127.0.0.1:8888 |

- Inside a container, use the service name. There, `localhost` means the container itself.
- All ports are open only to your own laptop (`127.0.0.1`), not to the Wi-Fi network.

## What happens when a job writes a table

1. `just bronze` starts Python in `jupyter`.
2. Python sends the SQL to `spark`.
3. `spark` reads the rows from `postgres`.
4. `spark` writes the data files to `rustfs`.
5. `spark` tells `iceberg-rest` about the new files. Only now does the table show the new rows.

If a write fails before step 5, the table stays as it was.

## Where the data is kept

| Docker volume | Holds | If it is lost |
|---|---|---|
| `postgres-data` | `pos_db` | Run `just seed` |
| `rustfs-data` | All lakehouse files | All tables are lost |
| `catalog-data` | The list of tables (a small SQLite file) | The files remain, but no table can be found |

- `just stop` keeps all three. `docker compose down -v` deletes all three.
- `rustfs-data` and `catalog-data` belong together. Never delete files in the RustFS console: the catalog would still point to them.
- Volumes are not in git. A new laptop starts empty.

Inside RustFS: `lakehouse/warehouse/<schema>/<table>/data` holds the rows, and `.../metadata` holds the table's history.

## Settings

Values live in `.env`, which git ignores. `.env.example` is the template.

| Variable | Used for | Note |
|---|---|---|
| `PG_USER`, `PG_PASSWORD` | PostgreSQL login | Set before the first start. Changing them later breaks the login. |
| `S3_ACCESS_KEY`, `S3_SECRET_KEY` | RustFS login | The secret needs at least 8 characters |
| `JUPYTER_TOKEN` | Jupyter login | |
| `SCALE` | Amount of test data | `0.1` = 200,000 movements, `1` = 2,000,000 |
| `ANTHROPIC_API_KEY` | The copilot | Needed from Milestone 6 |

| Other settings | File |
|---|---|
| Spark memory, time zone (UTC), `lakehouse` catalog | `docker/spark/spark-defaults.conf` |
| `pos_db` as a catalog in Spark SQL | `connect_source` in `jobs/utils/common.py` |
| Python packages | `docker/jupyter/pyproject.toml`, exact versions in `uv.lock` |

## Folders

| Folder or file | Holds | Seen in `jupyter` as |
|---|---|---|
| `data_generator/` | Source schema, test data generator and its tests | `/work/data_generator` |
| `jobs/utils/` | Code shared by all layers, and the load log's SQL | `/work/jobs/utils` |
| `jobs/bronze/` | Bronze job, its SQL files and its tests | `/work/jobs/bronze` |
| `notebooks/` | `01_profiling.ipynb` for the source, then one folder per layer with one notebook per table (`bronze/01_stores.ipynb`) | `/work/notebooks` |
| `docker/` | Dockerfiles and settings for `spark` and `jupyter` | – |
| `tools/` | Extra tools for `spark`, such as avro-tools | – (in `spark`: `/opt/tools`) |
| `docs/` | All documents | – |
| `justfile` | Short commands | – |

The first four folders are shared with the container, so a saved change works at once, with no rebuild.

Planned: `jobs/silver/`, `jobs/gold/`, `sql/`, `config/`, `mcp_lakehouse/`, `backend/`, `frontend/`.

## After a change

| You changed | Run |
|---|---|
| Code in `jobs/`, `data_generator/` or `notebooks/` | Nothing |
| `.env` or `docker-compose.yml` | `just up` |
| Something in `docker/` | `docker compose up -d --build` |
| A new Python package | `cd docker/jupyter && uv add <package>`, then `docker compose up -d --build jupyter` |

## Setting up on another device

Git carries the code and the documents. It does **not** carry `.env`, the data, or the Docker images.

| Step | macOS |
|---|---|
| 1. Install | `brew install git just`, and Docker Desktop (`brew install --cask docker`) |
| 2. Give Docker memory | Docker Desktop > Settings > Resources: at least 6 GB |
| 3. Get the code | `git clone <repository address>`, then `git checkout <branch>` |
| 4. Settings | `cp .env.example .env` and fill it in. The values can differ from your other device. |
| 5. Start and fill | `just up`, `just seed`, `just bronze` |
| 6. Check | `just test`, and `just bronze` again: `no new rows` |

- All images and packages exist for Intel and Apple Silicon Macs (checked 1 January 2027, not yet run on a Mac).
- The generator always creates the same data. The same commands and the same `SCALE` give the same rows on every device.
- Each device has its own data and its own `etl_log`. Loading on one does not change the other.
- Before you start: `git pull`. Before you stop: commit and push.
- If port 5432 is in use, another PostgreSQL is running on the Mac. Stop it first.

## Common problems

| Problem | Fix |
|---|---|
| `database is locked` | `just restart-catalog`. Keeps the data. |
| PostgreSQL login fails after editing `.env` | Put the old values back. PostgreSQL saves them at the first start. |
| `just up` says Spark is unhealthy | Run `just up` again. Spark can be slow to start. |
| `just log` says the table is not found | Run `just bronze` once. It creates the log. |
| `pos_db is empty` | `just seed` |
| DBeaver: `invalid value for parameter "TimeZone": "Asia/Katmandu"` | Add `-Duser.timezone=Asia/Kathmandu` as the last line of `dbeaver.ini` |
| `git status` shows nearly every file as changed | Windows git changed the line endings. Use git from WSL only. If you have no real edits (`git diff --ignore-space-at-eol` shows nothing), run `git restore .` |
| Using both PowerShell and WSL | Both reach the same containers and data. Prefer WSL, where `just` is installed. |
