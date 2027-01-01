# Bronze ingestion

How rows get from PostgreSQL (`pos_db`) to the Bronze tables (`lakehouse.stg`). **Status: complete, tested and merged to `main` (1 January 2027).**

| | |
|---|---|
| **Goal** | Copy every source row exactly as it is, mistakes included |
| **Types** | Every source column is stored as text (`STRING`). Only the control columns have other types. |
| **Not its job** | Fixing, rejecting or removing duplicates. Silver does that. |
| **Run it** | `just bronze` (one load at a time) |
| **Check it** | `just log`, `just test-bronze`, `notebooks/bronze/` (one notebook per table, on the real data) and `notebooks/logs/01_etl_log.ipynb` |

## Files

| File | Job |
|---|---|
| `jobs/bronze/load_bronze.py` | Runs the SQL files in order and writes the log. Contains no SQL. |
| `jobs/bronze/sql/01_ddl.sql` | Creates the 6 tables |
| `jobs/bronze/sql/02_stores.sql` to `07_purchase_order_lines.sql` | One file per table, with all of its logic |
| `jobs/utils/common.py` | Connects to PostgreSQL, reads `.sql` files, writes the log |
| `jobs/utils/log_sql/` | Creates and fills `lakehouse.logs.etl_log` |
| `jobs/bronze/test_load_bronze.py` | 3 tests, in temporary tables and a temporary database |

## Steps for each table

| Step | Who | What happens |
|---|---|---|
| 1 | SQL | Turns every source column into text, then finds the new and changed rows (`new_<table>`, a temporary view) |
| 2 | SQL | Counts them |
| 3 | Python | **Nothing new? Stops here and writes nothing.** |
| 4 | SQL | Inserts them with the control columns |
| 5 | SQL | Counts the rows written in this run |
| 6 | Python | Compares both counts, then writes one row to `etl_log` |

## How new rows are found

| | Movements | The other 5 tables |
|---|---|---|
| **Size** | 2 million rows | Up to about 256,000 rows |
| **Question** | What arrived since last time? | What looks different from last time? |
| **Compared with** | Bronze rows from the newest `updated_at` onwards | The latest version of each ID in Bronze |
| **Method** | `EXCEPT ALL` | `LEFT ANTI JOIN` on **all** columns |

**Movements**, shortened:
```sql
SELECT ... FROM pos_db.public.stock_movements
WHERE updated_at >= (newest updated_at in Bronze) OR updated_at IS NULL
EXCEPT ALL
SELECT ... FROM lakehouse.stg.stock_movements
WHERE CAST(updated_at AS TIMESTAMP) >= (newest updated_at in Bronze) OR updated_at IS NULL
```

**The other tables**, shortened:
```sql
SELECT s.store_id FROM source_as_text s          -- pos_db.public.stores, every column as text
LEFT ANTI JOIN latest_in_bronze b
   ON s.store_id <=> b.store_id AND s.city <=> b.city AND ...every other column
```
Then all source rows with those IDs are added as the new version.

| Detail | Why |
|---|---|
| `>=` and not `>` | Another row can arrive with the same time as the newest one |
| `EXCEPT ALL` and not `EXCEPT` | It counts copies: 2 in the source - 2 in Bronze = 0 to add. Plain `EXCEPT` would lose real duplicates. |
| `<=>` and not `=` | `=` never matches two empty values, so those rows would be added on every run |
| Newest time **from Bronze** | The newest time in the source would skip everything that arrived since the last load |

## Why everything is text

| Source value | In Bronze | In Silver (planned) |
|---|---|---|
| `-3` (int) | `"-3"` | `-3` (int) |
| `2026-01-01 08:00:00.123456+00` | `"2026-01-01 08:00:00.123456"` (UTC) | timestamp |
| `9.50` (numeric) | `"9.50"` | decimal |
| `three`, if a source ever sends it | `"three"` | Rejected |

- Bronze can store any value, so a wrong type never stops the load. Silver converts the types and rejects what does not fit.
- Text sorts differently: `"10"` comes before `"9"`. Convert a column before sorting or comparing it. The movements query does this with `CAST(updated_at AS TIMESTAMP)`.

## Running it again (idempotency)

Idempotent means: running it again with no new data changes nothing.

| Run | Source | Rows added |
|---|---|---:|
| 1 | Sale 101 sent twice | 2 |
| 2 | Nothing new | **0** |
| 3 | Sale 102 arrives | 1 |
| 4 | Nothing new | **0** |

| Situation | What protects us |
|---|---|
| Nothing new | The job stops before the insert, so there are no new files and no log row |
| The load fails halfway | Each table's insert is saved fully or not at all. Run it again. |
| One table fails | The tables before it are already saved, and the next run skips their rows |
| Two loads at once | **Not protected.** Both could add the same rows. |

## Cases

| Case | What Bronze does |
|---|---|
| New row | Adds it |
| Any column changed | Adds the new version, keeps the old one |
| Movement edited, `updated_at` not changed | The source sets `updated_at` itself (a trigger in `data_generator/schema.sql`), so Bronze sees it |
| Same row sent twice | Keeps both |
| Empty ID or value, line without its order, unknown product | Keeps it |
| Late sale | Adds it, because it loads by arrival time (`updated_at`), not sale time |
| Row deleted from the source | **Not detected** |

All known limits are in [defects_and_handling.md](defects_and_handling.md#how-bronze-finds-new-rows).

## Control columns

| Column | Example | Meaning |
|---|---|---|
| `_ingested_at` | `2027-01-01 09:31:02` | When it was copied (UTC, real clock) |
| `_source_table` | `pos_db.stores` | Where it came from |
| `_run_id` | `20270101-093047` | Which run copied it. Same as in `etl_log`. |
| `_row_number` | `1` | Position in the run, so identical copies can be told apart |

## Results at full size (`SCALE=1`)

From a full run on a separate test database. The generator always creates the same data, so your numbers should match.

| Table | First load | After `just day` | Old versions kept | Missing rows |
|---|---:|---:|---:|---:|
| stores | 14 | +1 | 1 | 0 |
| suppliers | 83 | +1 | 1 | 0 |
| products | 2,030 | +5 | 5 | 0 |
| stock_movements | 2,007,215 | +5,446 | 0 | 0 |
| purchase_orders | 30,047 | +184 | 99 | 0 |
| purchase_order_lines | 255,214 | +1,512 | 809 | 0 |

A rerun added 0 rows, both after the first load and after the new day. All 6 tables have only text in their source columns, and turning the text back into real types gave exactly the source values. The first load took 73 seconds, a rerun about 10 seconds.

## Check it yourself

In a notebook, after `spark = SparkSession.builder.getOrCreate()`.

Each load that added rows is one snapshot. A rerun with nothing new adds no line here:
```python
spark.sql("""
    SELECT committed_at, summary['added-records'] AS rows_added
    FROM lakehouse.stg.stock_movements.snapshots
    ORDER BY committed_at
""").show()
```

Stores with more than one row in Bronze. These are changed stores, or duplicates from the source:
```python
spark.sql("""
    SELECT store_id, store_name, city, format, _run_id
    FROM lakehouse.stg.stores
    WHERE store_id IN (SELECT store_id FROM lakehouse.stg.stores GROUP BY store_id HAVING count(*) > 1)
    ORDER BY store_id, _ingested_at
""").show(truncate=False)
```

## Adding a new source table

1. Add its `CREATE TABLE` to `01_ddl.sql`.
2. Copy `02_stores.sql` to `08_<table>.sql`. Change the table, the columns and the ID. Every source column is `STRING`.
3. Add one `load(...)` line in `load_all`.
4. Add it to `TABLES` and `ROWS` in the tests, and update the expected counts.

Do not use `;` inside SQL comments: the file is split at each `;`.

## What Silver needs to know

- **Every source column is text.** Convert it first, and reject values that do not fit (`try_cast` gives NULL for them). Times are in UTC.
- Bronze holds **every version** of a row. Use only the latest version of each ID.
- Duplicates from the same load have the same `_run_id` and different `_row_number`. A second copy of a movement can also arrive in a later load.
- Stores, suppliers, products and order lines have no `updated_at`. For them, the latest `_ingested_at` is the newest version.
- `_ingested_at` is real clock time, but the data uses simulated time. Do not compare the two.

The reasons behind these choices are in [decisions.md](decisions.md).
