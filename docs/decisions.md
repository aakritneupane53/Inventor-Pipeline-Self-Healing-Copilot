# Decisions and why we made them

The short list is in the [README](../README.md). This file keeps the reasons, the evidence and what each choice costs. Add new decisions here, and only the important ones to the README.

## Bronze loading

### 1. Bronze copies everything and fixes nothing
- **Why:** if we fixed rows while loading, we could no longer show what the source sent, or rebuild Silver after a mistake.
- **How:** duplicates, empty values and order lines without an order are all kept. Each row gets 4 control columns:

| Column | Why |
|---|---|
| `_ingested_at` | When we copied the row. Also shows which version is the latest. |
| `_source_table` | Where it came from |
| `_run_id` | Which run copied it. Matches `etl_log`. |
| `_row_number` | Its position in the run, so identical copies can be told apart |

### 2. Two ways to find new rows
| Tables | Method | Why |
|---|---|---|
| Movements (2 million rows) | Take rows from the newest `updated_at` in Bronze onwards, then `EXCEPT ALL` what Bronze already has | Comparing every row on each run is too slow. `EXCEPT ALL` counts copies, so a real duplicate is kept and a rerun adds nothing. Plain `EXCEPT` would merge duplicates. |
| The other 5 | Compare **all columns** with the latest version in Bronze (`LEFT ANTI JOIN`) | They are small, and four of them have no `updated_at`. Comparing only the ID would miss changed rows. |

- Comparisons use `<=>`, because `=` never matches two empty values, and such rows would be copied again on every run.
- If any row of an ID changed, all source rows with that ID are copied again as the new version.
- The starting point is the newest time really loaded, never the clock time. Otherwise a row that arrives later with an older time is skipped.

### 3. The source sets `updated_at` itself
- **Problem:** if someone edits an old sale and leaves `updated_at` as it was, Bronze never reads it again.
- **Fix:** a trigger in `data_generator/schema.sql` sets it on movements and orders. Orders are also compared whole, so they do not depend on it.

### 4. A rerun writes nothing
If there are no new rows, the job stops before the insert and writes no log row, so no new files are created. Each table's insert is saved fully or not at all, so after a failure you just run the job again.

### 5. Deleted rows are a known limitation
Accepted for now. The reason and the possible fixes are in [defects_and_handling.md](defects_and_handling.md).

### 6. Every source column is stored as text
- **Why:** Bronze should accept any value. With real types, one wrong value could stop the load or be lost. Silver converts the types and rejects what does not fit.
- **Cost:** every later query must convert numbers and times before using them.

## Code

### 7. SQL in `.sql` files, with real table names
- **Rule:** one file per table, holding all of its logic. Python connects, runs the queries in order and writes the log. It never builds or edits SQL.
- **How:** `common.connect_source` registers PostgreSQL as a Spark catalog, so SQL can read `pos_db.public.stores` by name.
- **The one value passed in** is `:run_id`, because it is different on every run.
- **Cost:** Spark now filters the movements itself. Before, Python put the time into the query and PostgreSQL sent only the newest rows. Measured with 2.3 million rows: the first load went from 39 to 58 seconds, and a rerun from 4 to 9 seconds. We chose readable SQL. (Storing everything as text came later. The first load then took 73 seconds.)

### 8. Shared code in `jobs/utils/`
`common.py` and the load log's SQL are used by all three layers, so they do not belong to Bronze.

## Environment

### 9. The catalog uses one SQLite connection
- **Problem:** loads sometimes failed with `database is locked`.
- **Cause:** the catalog opens 2 connections by default. After parallel calls, one kept its lock and blocked the other. In a test, 10 of 17 kinds of call left it locked.
- **Fix:** `CATALOG_CLIENTS: "1"` in `docker-compose.yml`. The same test then gave 0 of 17.

### 10. RustFS instead of MinIO
MinIO's official images are no longer published. RustFS uses the same S3 protocol.

### 11. One shared Spark server
Jupyter and the jobs all connect to it with Spark Connect. Two Spark servers would not fit in the 6 GB that Docker has.

## Design

### 12. Bronze, Silver and Gold
The brief asks only for the final tables. The extra layers keep a raw copy, show each defect before and after its fix, and let us rebuild Gold without reading PostgreSQL again. The cost is more tables (27 in total) and more small files.

### 13. Wrong signs and unknown products are not rejected
Those sales really happened. Dropping them would make the stock totals wrong.

## Not decided yet
- One row per store, supplier and product, or one row per version (SCD2)? The brief says one row. SCD2 would need `updated_at` on those three source tables and a refill.
- Which row does Silver keep when one ID comes twice in the same load with different values? Suggested: the last good version, or the first row if there is none. Reject the rest.
- Gold schema name: `retail` (required by the brief, suggested) or `tgt`.
