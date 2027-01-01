# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Status

The spec is `docs/Capstone_Project_2_Inventory_Maintenance_Copilot.pdf`; the architecture and rules below come from it and describe the target. Update this section as milestones land.

**Progress (last updated 2027-01-01)**

- [x] Docker stack, data generator and planted defects. Checked: Iceberg tables on RustFS, data surviving a restart, and seeding 2,000,000 movements.
- [x] `pos_db` seeded at `SCALE=1` (2,007,084 movements, 16 categories, 40 brands) and browsed in DBeaver.
- [x] Day 1: the user ran `notebooks/01_profiling.ipynb` (now Spark SQL) and committed on `feature/data-ingestion`.
- [x] Milestone 1 design agreed: Bronze, Silver and Gold layers, with reject tables and a load log (27 lakehouse tables). The mentor left this choice to us.
- [x] Bronze code: `jobs/bronze/load_bronze.py`, one function per table, with its queries in `jobs/bronze/sql/`. Tested in a temporary catalog: every value matches `pos_db`, a second run adds nothing, and a failed run recovers.
- [x] Bronze loaded into `lakehouse.stg` on 2027-01-01. All 6 tables match `pos_db`, a second run adds nothing, and the old `lakehouse.bronze` schema is deleted. `etl_log` keeps both loads: 2026-12-31 into the old schema, 2027-01-01 into `stg`.
- [x] Cleanups before Silver, done 2027-01-01: removed `session.txt`, the empty `server/` folder and a leftover `test_stg` file in RustFS. Ask whether the user wants any more.
- [ ] Open question for the user: Gold schema name. They suggested `tgt`; we recommended keeping `retail`, because the spec requires it.
- [ ] Offered, not agreed: `notebooks/02_bronze_check.ipynb`, SQL checks on the `stg` tables. The load job itself stays a `.py`.
- [ ] Then: Silver, one table at a time, starting with `stock_movements`. Explain each step and wait for the user's go-ahead. Then Gold, then the two runner scripts.
- [ ] Milestones 2 to 7: not started.

The mentor's starter kit has not arrived. The stack, source schema and generator are our stand-ins, to be adjusted when it does, so keep the PDF's table and column names.

## Commands

```bash
docker compose up -d --wait                                                  # start; needs .env (see .env.example)
docker compose exec jupyter python data_generator/generate.py --seed-all     # fill pos_db; --reset deletes and refills
docker compose exec jupyter python data_generator/generate.py --minutes 15   # one micro-batch
docker compose exec jupyter python data_generator/generate.py --day          # full day + purchase order changes
docker compose exec jupyter python jobs/<name>.py                            # run a top-level Spark job
docker compose exec -w /work/jobs jupyter python -m bronze.load_bronze       # run one layer's job
docker compose exec -w /work/jobs jupyter python -m pytest -p no:cacheprovider bronze   # Bronze tests, in throwaway tables
docker compose exec jupyter pytest -p no:cacheprovider data_generator        # tests
docker compose exec jupyter pytest data_generator/test_generate.py::test_same_seed_gives_same_rows   # one test
```

Never run `docker compose down -v` or `--reset` without asking: both delete data.

## Environment facts

- One Spark Connect server (`spark`) does all Spark work. Jupyter and jobs are clients through `SPARK_REMOTE`; never start a second Spark, because Docker has only about 6 GB. RDD and `sparkContext` APIs do not work over Connect.
- Hosts inside the network: `postgres:5432`, `rustfs:9000`, `iceberg-rest:8181`, `spark:15002`. On the laptop: Jupyter 8888, RustFS console 9001.
- Postgres reads `PG_USER` and `PG_PASSWORD` only when its volume is first created. Changing them in `.env` later breaks every login.
- Only one job may write to the lakehouse at a time, tests included. The Iceberg catalog uses SQLite, which allows one writer; a second one fails with "database is locked". The lock can then stay stuck, so every later write fails too, until `iceberg-rest` is restarted (its data is on a volume and survives).
- RustFS replaces MinIO, whose official images are no longer published.
- Timestamps are `timestamptz` and Spark runs in UTC. Stores trade 07:00 to 21:00 Nepal time (UTC+5:45).
- The generator uses simulated time that continues from `max(updated_at)`, so it does not match the real clock.
- The host's Python is too new for Spark 3.5. Run Python in the `jupyter` container. Its packages are managed with uv, not pip: `cd docker/jupyter && uv add <package>`, then `docker compose up -d --build jupyter`.

## Architecture

```
PostgreSQL pos_db --JDBC--> Spark jobs (jobs/) --> Iceberg bronze -> silver -> retail (files in RustFS)
                                                        ^
                                                        | Spark Connect
React (frontend/) --HTTP--> FastAPI + Claude Agent SDK (backend/) --MCP--> mcp_lakehouse/
```

Other planned folders: `sql/` (reconciliation queries), `notebooks/` (evidence), `config/` (health thresholds).

- **Stack:** Spark 3.5 (PySpark), Iceberg, PostgreSQL 16; TypeScript, React, Tailwind, Recharts. Jotai holds interface state, TanStack Query holds server state.
- **Job layout:** `jobs/common.py` (shared code), `jobs/bronze/` (one job for all 6 tables), `jobs/silver/` (one file per table, clean and reject logic), `jobs/gold/` (one file per dimension and fact). SQL lives in `.sql` files, not in the Python: each layer has a `sql/` folder (`jobs/bronze/sql/`, with `01_ddl.sql` and the queries), and `jobs/sql/` holds what all layers share. Python reads them with `common.read_sql`, which fills in placeholders such as `{table}`. A query file holds one statement and no closing `;`. Files are numbered in run order (`02_stores_source.sql`): DDL, then each table in load order, then the steps shared by every table. Adding a file in the middle means renumbering the later ones and their names in the Python. `initial_load.py` and `incremental_load.py` only call the layers in order. Folders keep the layer names; the schemas are `stg` (Bronze) and `tmp` (Silver). Silver tables are permanent despite the schema name; for half-finished work use Spark temporary views.
- **Jobs:** `initial_load.py`, `incremental_load.py` (watermarked MERGE), `trickle_append.py` (deliberately creates the small-file mess with plain INSERTs; don't "fix" it), `health_check.py` (reads `.snapshots`, `.files`, `.manifests`, times a standard query, appends to `table_health_log`).
- **MCP tools:** `get_table_health`, `get_health_history`, `plan_maintenance`, `run_maintenance`.
- **API:** `POST /chat`, `GET /conversations/{id}`, `GET /health/{table}/history`, `POST /plans/{id}/approve`.

## Rules that must hold

**Maintenance gate (the project fails if this breaks):**
- Enforced by backend database state, never only by the prompt. Plans live in PostgreSQL `app.maintenance_plans`: PROPOSED, APPROVED, EXECUTED or EXPIRED. They expire after 15 minutes.
- Only `POST /plans/{id}/approve`, called by the Confirm button, sets APPROVED. No MCP tool may do so.
- `run_maintenance` runs only an APPROVED, unexpired plan that has not run before. `plan_maintenance` changes nothing in the lakehouse.
- Only `fact_stock_movement` and `fact_purchase_order_line` can be maintained. Never `table_health_log`: it is append-only and feeds the chart.

**Copilot honesty:**
- Health numbers come only from tool results and are quoted with their check time.
- Thresholds live in `config/`, not in the prompt.
- Plans state what will be lost (e.g. time travel to expired snapshots). After a successful run, health is read again before reporting before/after.
- Every tool call is logged with input, output and duration.

**Data:**
- Three layers, each reading only the one before it:
  - `lakehouse.stg` (Bronze): the 6 source tables exactly as received, plus `_ingested_at`, `_source_table` and `_run_id`. Order lines also get `_order_updated_at`, because they have no `updated_at` of their own.
    Bronze continues from the newest `updated_at` it already holds, not from `etl_watermark`, so a failed Silver or Gold run does not make it copy rows twice. Stores, suppliers and products are compared with Bronze instead.
  - `lakehouse.tmp` (Silver): the same 6 tables cleaned (duplicates removed, signs fixed). It keeps unknown product IDs as sent.
  - `lakehouse.tmp.<table>_rejects`: one per Silver table (6). Holds each row left out of Silver, as received, plus `reject_reason` and `_rejected_at`.
  - `lakehouse.retail` (Gold): the spec's 7 tables plus `etl_watermark`, with the spec's exact names. Unknown products get `product_key = -1`. The load time column is `_loaded_at`, the name the spec uses.
- Reject: older copies of a duplicate, a missing key or required value, an unknown movement type, a store or supplier that does not exist, an order line without its header. Do not reject wrong signs (Silver fixes them) or unknown products (Gold maps them to `-1`), because that would change stock totals.
- For every table and batch: Bronze rows = Silver-accepted rows + rejected rows.
- `lakehouse.logs.etl_log` is append-only: one row per table per step (`source_to_bronze`, `bronze_to_silver`, `silver_to_gold`) with run_id, step, table_name, started_at, finished_at, rows_read, rows_written, rows_rejected, rows_fixed, status and error_message. A failed step is logged as FAILED. A run with no new data prints a message and writes no log row, so it creates no files.
- `trickle_append.py` skips Bronze and Silver and inserts straight into Gold, as the spec asks.
- Bronze, Silver, the reject tables and `etl_log` also collect small files, but the copilot must not maintain them (see the maintenance gate).
- Quantities are signed (sales, transfers out and write-offs are negative). Stock on hand = sum of movements per store and product.
- `fact_stock_movement`: MERGE on `movement_id`, partitioned by `days(movement_ts)`.
- `fact_purchase_order_line`: MERGE on `(po_id, line_no)`, partitioned by `months(order_date)`. Status changes update the existing line, never add a row.
- Deduplicate each batch before MERGE. Update `etl_watermark` (one row per source table) only after Gold succeeds.
- A rerun with no new source data must change nothing in any layer, including creating no new data files.
- Full column lists are on page 4 of the spec; any extra column must be justified.

**Planted defects:** the 6 in our own test data are listed in `docs/planted_defects.md`. The mentor's kit will bring different, undisclosed ones. Don't silently patch suspicious data or code: tell the user, and record symptom, proof and fix in the README.

## Workflow

- Never add, commit, push, or do anything else with git or GitHub unless the user asks. The branch, commit and PR rules below apply only when they do.
- One feature branch per milestone (e.g. `feature/m2-incremental-load`), merged to `main` by a pull request described in 2–3 lines.
- Commit messages say what changed and why, e.g. "Deduplicate batch before MERGE to keep reruns idempotent".
- The copilot (Milestones 5–7) does not start until the mentor signs off Milestones 1–4.
- The user must be able to defend every line in Q&A: keep code simple and explain non-obvious choices.
- While building, use the smaller, cheaper Claude model for the copilot; the larger one is for the final demo only (the API key has a spending cap).
