# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Status

The spec is `docs/Capstone_Project_2_Inventory_Maintenance_Copilot.pdf`; the architecture and rules below come from it and describe the target. Update this section as milestones land.

### Start here (last updated 2027-01-01, end of day)

**Bronze is done and merged to `main`** (pull request #1, commit `4b3063e`). All 12 tests passed on that commit. Current branch: `feature/silver-layer`, with no Silver code yet.

1. **Ask whether the mentor's starter kit has arrived.** The user expects it soon. Do not copy it over the project: keep it in a separate folder and compare first (table and column names, which tables have `updated_at`, generator commands, Docker services and ports). Until then our stack, schema and generator are stand-ins, so keep the PDF's table and column names.
2. **Settle the open questions** below. Only the second can affect `stores` onwards; none blocks `stock_movements`.
3. **Explain the plan for Silver's `stock_movements`**, wait for the user's go-ahead, then build it. Nothing about the plan has been discussed yet.

**Points the Silver plan must answer** (the rules are under "Data" below and in `docs/defects_and_handling.md`):
- Bronze is all text: convert with `try_cast`, and reject values that do not fit.
- How Silver knows which Bronze rows are new, so that a rerun changes nothing.
- Bronze holds old versions of changed rows as well as real duplicates. Silver keeps the newest per ID.
- Rows with an empty `updated_at` exist: decide which copy is newest, or reject them.
- Same style as Bronze: one static `.sql` file per table in `jobs/silver/sql/`, tests in throwaway tables, a `just silver` command, simple notebooks in `notebooks/silver/`.

**Open questions for the user**
- One row per store, supplier and product, or one row per version (SCD2)? The user wants SCD2, the brief says one row, and they may ask the mentor. SCD2 needs `updated_at` on those three source tables and a refill.
- Which row to keep when one ID comes twice in the same load with different values? Suggested: the last good version, or the first row if there is none, and reject the rest.
- Gold schema name: `retail` (required by the brief, recommended) or `tgt` (the user's idea).

**Done**
- [x] Docker stack, data generator with 8 planted defects, uuid4 IDs and no rules in the source tables.
- [x] Day 1 profiling (`notebooks/01_profiling.ipynb`).
- [x] Milestone 1 design: Bronze, Silver and Gold, with reject tables and a load log (27 lakehouse tables). The mentor left this choice to us.
- [x] Bronze: static `.sql` files, all source columns as text, reruns add nothing. Tested at full size on a separate test database.
- [x] Check notebooks: `notebooks/bronze/` (one per table) and `notebooks/logs/01_etl_log.ipynb`, one fixed SQL query per cell. The user wants them simple enough to explain.
- [x] Real data on the user's Windows laptop (other devices start empty): 12 months plus one extra day, loaded into Bronze with no row missing. The user fills the real tables themselves; do not seed or load them for them.
- [x] Decided: deleted source rows stay a known limitation. Do not build `_is_deleted` unless asked.

**Not started:** Silver, Gold, `initial_load.py` and `incremental_load.py` (Milestones 1 and 2), then Milestones 3 to 7.

**Small leftovers:** `03_products.ipynb` and `05_purchase_orders.ipynb` have no saved results, and `01_etl_log.ipynb` has extra cells without results. Offered, not agreed: a `.gitattributes` file with `* text=auto eol=lf`.

**Where things are written down**

| File | Holds |
|---|---|
| `README.md` | Only what a reader needs: setup, commands, layers, key decisions, defects, tech stack. Keep it short. |
| `docs/setup.md` | Containers, networking, volumes, settings, folders, common problems. Update it when `docker-compose.yml` or the folders change. |
| `docs/new-device-setup.md` | Step by step setup on a new laptop (macOS or Windows), with the expected row counts. Update it when the setup steps change. |
| `docs/bronze-ingestion.md` | How Bronze works, its results, how to add a table, and what Silver needs to know. Read it before building Silver. |
| `docs/decisions.md` | Every decision with its reason, evidence and cost. Add new ones here. |
| `docs/defects_and_handling.md` | Each defect per layer, and Bronze's known limits |
| `data_generator/README.md` | Every generator command and the rows it adds |
| `docs/Kailash_Mart_...Notes.md` | The user's study notes |

The user works on more than one device (Windows with WSL, and probably macOS). On a new device, follow `docs/new-device-setup.md`: `.env` and the data are not in git. Check what this device's tables hold (`just log`) before relying on the row counts in the documents.

## Commands

The `justfile` has short names for the common ones (`just` lists them). Add a recipe there, and a row to the README's command table, for each new job.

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

To read an Iceberg manifest file, download avro-tools once and use it in the `spark` container:

```bash
curl -fL -o tools/avro-tools.jar https://repo1.maven.org/maven2/org/apache/avro/avro-tools/1.12.0/avro-tools-1.12.0.jar
docker compose exec spark java -jar /opt/tools/avro-tools.jar tojson <file.avro>
```

Never run `docker compose down -v`, `--reset` or `just reseed` without asking: both delete data.

## Environment facts

- One Spark Connect server (`spark`) does all Spark work. Jupyter and jobs are clients through `SPARK_REMOTE`; never start a second Spark, because Docker has only about 6 GB. RDD and `sparkContext` APIs do not work over Connect.
- Hosts inside the network: `postgres:5432`, `rustfs:9000`, `iceberg-rest:8181`, `spark:15002`. On the laptop: Jupyter 8888, RustFS console 9001.
- Postgres reads `PG_USER` and `PG_PASSWORD` only when its volume is first created. Changing them in `.env` later breaks every login.
- Only one load may run at a time, tests included: two at once could add the same new rows twice. Keep `CATALOG_CLIENTS: "1"` for `iceberg-rest`; without it the SQLite catalog can get stuck on "database is locked" (`docker compose restart iceberg-rest` clears it and keeps the data).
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
- **Job layout:** `jobs/utils/common.py` (shared code; jobs use `from utils import common`), `jobs/utils/log_sql/` (creates and fills `etl_log`), `jobs/bronze/` (one job for all 6 tables), `jobs/silver/` (one file per table, clean and reject logic), `jobs/gold/` (one file per dimension and fact). SQL lives in `.sql` files, not in the Python: each layer has a `sql/` folder (`jobs/bronze/sql/`, with `01_ddl.sql` and one file per table). A table's file holds all its logic, even if that repeats code from another file. Files are numbered in load order (`02_stores.sql`). `common.read_sql` splits a file at each `;`, so do not use `;` in comments. The SQL is static: it names its real tables (`pos_db.public.stores`, `lakehouse.stg.stores`) and Python never builds or edits it. Python only connects (`common.connect_source` makes `pos_db` readable in Spark SQL), runs the queries in order, and passes values such as `:run_id` as parameters. `initial_load.py` and `incremental_load.py` only call the layers in order. Folders keep the layer names; the schemas are `stg` (Bronze) and `tmp` (Silver). Silver tables are permanent despite the schema name; for half-finished work use Spark temporary views.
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
  - `lakehouse.stg` (Bronze): the 6 source tables exactly as received, with **every source column stored as `STRING`** (the user's rule; SQL uses `CAST(... AS STRING)`), plus `_ingested_at`, `_source_table`, `_row_number` and `_run_id`. Nothing is fixed or rejected here. Silver converts the types and joins order lines to their orders.
    Bronze continues from the newest `updated_at` it already holds, not from `etl_watermark`, so a failed Silver or Gold run does not make it copy rows twice. Movements: read from the newest time on (or with no time), then `EXCEPT ALL` what Bronze has. The other 5 tables: read whole, then anti join on all columns against the latest version in Bronze. In the source, a trigger sets `updated_at` on movements and orders when an update does not.
    Known limits: a movement that appears later with an `updated_at` older than the newest loaded is missed. In the other 5 tables, an identical second copy that appears in a later run is not recorded, and a new row without an ID makes all rows without an ID be copied again. Deleted rows are not recorded in any table.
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

**Planted defects:** the 8 in our own test data are listed in `docs/defects_and_handling.md`, with how each layer handles them. The mentor's kit will bring different, undisclosed ones. Don't silently patch suspicious data or code: tell the user, and record symptom, proof and fix in the README.

## Workflow

- Never add, commit, push, or do anything else with git or GitHub unless the user asks. The branch, commit and PR rules below apply only when they do.
- If `git status` in WSL shows nearly every file as changed, only the line endings differ (Windows git rewrote them). Check with `git diff --ignore-space-at-eol`. Do not commit that; the user should use git from WSL only.
- One feature branch per milestone (e.g. `feature/m2-incremental-load`; the user splits Milestone 1 by layer), merged to `main` by a pull request described in 2–3 lines.
- Commit messages say what changed and why, e.g. "Deduplicate batch before MERGE to keep reruns idempotent".
- The copilot (Milestones 5–7) does not start until the mentor signs off Milestones 1–4.
- The user must be able to defend every line in Q&A: keep code simple and explain non-obvious choices.
- While building, use the smaller, cheaper Claude model for the copilot; the larger one is for the final demo only (the API key has a spending cap).
