# Kailash Mart: Self-Healing Inventory Pipeline and Maintenance Copilot

Loads stock and purchasing data from PostgreSQL into Iceberg tables through Bronze, Silver and Gold layers. It then reproduces the small-file problem, and gives an AI copilot tools to report table health and clean up **only after a person presses Confirm**.

**Status:** the environment, data generator and Bronze load are built and tested. Silver is next. Gold, the copilot and the dashboard are not built yet.

## Setup

You need Docker (about 6 GB of memory, 10 GB of disk) and [just](https://github.com/casey/just) (Ubuntu: `sudo apt install just`).

1. Run `cp .env.example .env` and fill in every value except `SCALE` and `ANTHROPIC_API_KEY`. The S3 secret key needs at least 8 characters. Set the PostgreSQL user and password before the first start: changing them later breaks the login.
2. Start everything, fill the source database, and load Bronze:
   ```bash
   just up
   just seed
   just bronze
   ```
3. Run `just bronze` again. Every table should say `no new rows`.
4. Open Jupyter and run `notebooks/01_profiling.ipynb` to see the source data and its defects.

`SCALE=0.1` gives about 200,000 movements, `SCALE=1` gives 2,000,000.

| What | Address |
|---|---|
| Jupyter (log in with `JUPYTER_TOKEN`) | http://127.0.0.1:8888 |
| RustFS console (log in with the S3 keys) | http://127.0.0.1:9001/rustfs/console/ |
| PostgreSQL, database `pos_db` | `127.0.0.1:5432` |

## Commands

| Command | What it does |
|---|---|
| `just up` / `just stop` | Starts or stops everything, keeps the data |
| `just ps` | Shows which services are running |
| `just seed` | Fills the empty source database with 12 months of data |
| `just reseed` | **Deletes all source data** and fills it again. Asks first. |
| `just minutes 15` | Adds a small batch of movements |
| `just day` | Adds a trading day, plus changes to orders, stores, suppliers and products |
| `just bronze` | Loads new and changed rows into Bronze. Run only one load at a time. |
| `just log` | Shows how many rows each load added |
| `just test` | Runs all tests |
| `just restart-catalog` | Fixes `database is locked`, keeps the data |

`docker compose down -v` deletes all data.

Setting up on a new laptop, step by step: [docs/new-device-setup.md](docs/new-device-setup.md). Containers, networking, folders and common problems: [docs/setup.md](docs/setup.md).

## Data layers

```
pos_db -> lakehouse.stg -> lakehouse.tmp -> lakehouse.retail
          Bronze           Silver           Gold
          exact copy       cleaned          final tables
```

Rows left out of Silver go to `lakehouse.tmp.<table>_rejects` with the reason. Every step writes to `lakehouse.logs.etl_log`. For every load of a table, Bronze rows = Silver rows + rejected rows.

Example: sale 101 is sent twice with quantity `+3`, for product 2003, which does not exist.

| Layer | What is stored |
|---|---|
| Bronze | 2 rows, `+3`, product 2003 |
| Silver | 1 row, `-3`, product 2003 |
| Rejects | 1 row, `+3`, reason `duplicate` |
| Gold | 1 row, `-3`, product key `-1` ("Unknown") |

## Key decisions

| Decision | Why |
|---|---|
| Bronze copies every row as it is, plus 4 control columns | We can always show what the source sent, and rebuild the later layers from it |
| Bronze stores every source column as text | It accepts any value, so a wrong type never stops the load. Silver converts the types. |
| A rerun adds nothing | If there are no new rows, the job stops before writing |
| All SQL is in `.sql` files with real table names | Easy to read: SQL holds the logic, Python only runs it |
| Wrong signs are fixed and unknown products kept, not rejected | Those sales really happened, so dropping them would make stock totals wrong |
| The catalog uses one SQLite connection | With the default of two, loads failed with `database is locked` |

**How Bronze handles each case:**

| Case | What happens |
|---|---|
| New row | Added |
| Changed row, any column | Added as a new version, the old one is kept |
| Changed movement, `updated_at` not changed | The source sets `updated_at` itself, so it is picked up |
| Same row sent twice | Both kept, Silver removes one |
| Empty ID or value | Kept |
| Load runs again, nothing new | Nothing is written |
| Load fails halfway | Logged as FAILED. Run it again. |
| Row deleted from the source | **Not detected** (known limitation) |

Movements (2 million rows) are read from the newest `updated_at` in Bronze onwards. The other tables are small, so every column is compared.

How it works in detail: [docs/bronze-ingestion.md](docs/bronze-ingestion.md). Reasons and costs: [docs/decisions.md](docs/decisions.md).

## Defects and how they are handled

Bronze copies mistakes as they are. Silver and Gold will fix or reject them.

| # | Defect | Handled in | How |
|---|---|---|---|
| 1 | Duplicate records | Silver | Keep the newest per ID, reject the others |
| 2 | Missing ID or required value | Silver | Reject |
| 3 | Arrives late or changes later | Bronze (built) | Movements: load by arrival time (`updated_at`), not sale time. Other tables: compare every column. |
| 4 | Store or supplier does not exist | Silver | Reject |
| 5 | Product does not exist | Gold | Keep, link to the "Unknown" product (`-1`) |
| 6 | Order line without its order | Silver | Reject |
| 7 | Unknown movement type | Silver | Reject |
| 8 | Wrong sign (a sale of `+3`) | Silver | Change to `-3` and count the fix in `etl_log` |
| 9 | Row edited in the source, `updated_at` not changed | Source and Bronze (built) | Movements: the source sets `updated_at` itself. Other tables: compare every column. |

**Known limitation:** rows deleted from the source stay in Bronze, with nothing to show that they were deleted.

Examples, other limits and possible fixes: [docs/defects_and_handling.md](docs/defects_and_handling.md).

## Tech stack

Spark 3.5.8, Iceberg 1.10.1 with its REST catalog, RustFS 1.0.7, PostgreSQL 16, Python 3.11 (packages locked with uv).

RustFS replaces the MinIO named in the brief, because MinIO's official images are no longer published. Both use the S3 protocol.
