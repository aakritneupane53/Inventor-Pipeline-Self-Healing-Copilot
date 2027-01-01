# Kailash Mart Capstone Project 2
## Architecture and Data Pipeline Study Notes

**Project:** Self-Healing Inventory Pipeline and Maintenance Copilot  
**Purpose of these notes:** Explain the project and the implementation ideas discussed so far in simple English.  
**Source:** *Capstone Project 2: Self-Healing Inventory Pipeline and Maintenance Copilot* (10-page project brief), plus our discussion.

> **Important distinction**  
> These notes separate **requirements written in the project brief** from **the Medallion Architecture we chose to add**. The brief specifies the final Iceberg data model and pipeline behaviour, but it does not explicitly require Bronze and Silver layers or Airflow.

---

## Contents

1. [Project in simple English](#1-project-in-simple-english)
2. [Business problem](#2-business-problem)
3. [The two systems](#3-the-two-systems)
4. [Architecture and component responsibilities](#4-architecture-and-component-responsibilities)
5. [Source data](#5-source-data)
6. [The assignment's required Iceberg data model](#6-the-assignments-required-iceberg-data-model)
7. [Data pipeline implementation](#7-data-pipeline-implementation)
8. [Medallion Architecture design](#8-medallion-architecture-design)
9. [Incremental loading, watermarks and MERGE](#9-incremental-loading-watermarks-and-merge)
10. [How to run the pipeline without Airflow](#10-how-to-run-the-pipeline-without-airflow)
11. [Small-file problem and Iceberg maintenance](#11-small-file-problem-and-iceberg-maintenance)
12. [AI maintenance copilot](#12-ai-maintenance-copilot)
13. [Local setup and disk-location notes](#13-local-setup-and-disk-location-notes)
14. [Suggested project structure](#14-suggested-project-structure)
15. [Key terms glossary](#15-key-terms-glossary)
16. [Important decisions and open points](#16-important-decisions-and-open-points)

---

## 1. Project in simple English

The project has two main responsibilities:

1. **Build an inventory data pipeline.** Read stock and purchasing data from PostgreSQL, process it with Spark, and store it in Apache Iceberg tables.
2. **Build an AI maintenance copilot.** Let an AI assistant inspect Iceberg table health, explain problems and propose maintenance. A human must approve a specific plan before maintenance can run.

A simple description is:

- **Pipeline:** moves and manages the business data.
- **Copilot:** checks the condition of the lakehouse and helps maintain it.

The copilot does not replace the data pipeline. They are two connected parts of the same project.

## 2. Business problem

Kailash Mart is a fictional retail company with 12 grocery and household stores across Kathmandu, Lalitpur, Bhaktapur and Pokhara.

Every 15 minutes, each store sends stock movement information, such as:

- Goods received from suppliers.
- Products sold to customers.
- Products transferred between stores.
- Products written off because they are damaged or expired.

The company also stores purchasing information, including purchase orders and their lines.

The old ingestion process has been appending many small batches to the lakehouse for months. Nobody has run Iceberg maintenance. The 7 a.m. stock-on-hand report has become slower, and storage use keeps increasing.

The company wants:

- Reliable loading that does not lose or duplicate movements.
- A copilot that reports table health using real measurements.
- Maintenance that runs only after a person approves the exact plan.

If the copilot runs maintenance without approval, or invents health measurements it did not read, the project fails.

## 3. The two systems

### A. Data engineering system — Week 1

Build and test the pipeline that moves data from PostgreSQL into Iceberg.

```text
PostgreSQL (source database)
        |
        | JDBC
        v
Apache Spark / PySpark
        |
        | writes
        v
Apache Iceberg lakehouse
```

Spark reads the source tables, processes records and writes the destination Iceberg tables.

### B. AI application — Week 2

Build the application that lets a person ask questions about table health and request maintenance.

```text
React dashboard
      |
      | HTTP
      v
FastAPI backend + Claude Agent SDK
      |
      | MCP
      v
MCP server and tools
      |
      | Spark Connect
      v
Spark / Iceberg environment
```

The React dashboard provides the chat interface, health chart and Confirm button. FastAPI manages the application and agent. The MCP server gives the agent tools to inspect health, read history, prepare a plan and run approved maintenance.

---

## 4. Architecture and component responsibilities

| Component | Simple responsibility |
|---|---|
| PostgreSQL (`pos_db`) | Holds the original source business data. |
| JDBC | Allows Spark to read data from PostgreSQL. |
| Apache Spark / PySpark | Reads, transforms, validates and writes data. |
| Apache Iceberg | Provides table storage and table metadata such as snapshots and manifests. |
| MinIO | Provides object storage for data and metadata files in the local environment. |
| Iceberg REST catalog | Helps Spark identify and manage Iceberg tables. |
| Spark Connect | Allows an external application to submit Spark work without starting its own separate Spark session. |
| React | Displays charts, chat and the confirmation interface. |
| FastAPI | Provides backend endpoints and coordinates the agent/application. |
| Claude Agent SDK | Lets the AI agent understand a request and use available tools. |
| MCP server | Provides tools the AI agent can call. |
| PostgreSQL application tables | Store maintenance plans and their approval/execution state, as required by the brief. |

### Three communication terms

- **JDBC:** used by Spark to connect to PostgreSQL.
- **HTTP:** used by the React frontend to communicate with FastAPI.
- **MCP:** used by the AI agent to communicate with its tool server.

### Important approval rule

Only the Confirm-button approval endpoint can change a maintenance plan to `APPROVED`. The agent or an MCP tool must not be able to approve a plan by itself. The backend must enforce this rule; it must not depend only on the AI prompt.

---

## 5. Source data

The project brief describes six source tables in PostgreSQL:

| Source table | Approximate rows | Description |
|---|---:|---|
| `stores` | 12 | Store city and format. |
| `suppliers` | 80 | Supplier name and lead time. |
| `products` | 2,000 | Product, category, brand, supplier and reorder level. |
| `stock_movements` | 2,000,000 | Stock movement events, quantities and timestamps. |
| `purchase_orders` | 30,000 | Purchase order status changes. |
| `purchase_order_lines` | 250,000 | Products and quantities on each order line. |

The row counts add up to approximately 2.28 million records across the six source tables. The largest table is `stock_movements`.

Important source fields include:

- `movement_id`
- `store_id`
- `product_id`
- `movement_type`
- `quantity`
- `movement_ts`
- `updated_at`

The movement types include `RECEIPT`, `SALE`, `TRANSFER_IN`, `TRANSFER_OUT` and `WRITE_OFF`.

The data generator has two modes:

- `--minutes 15`: generates one 15-minute micro-batch of movements.
- `--day`: generates a full day's data.

The brief also says the source data and starter code contain six deliberate defects. Examples of defect types include duplicate events, out-of-order data and status changes. The exact defects are not listed; they must be discovered and documented with evidence.

---

## 6. The assignment's required Iceberg data model

The brief says the required tables live in `lakehouse.retail`. It specifies seven main tables:

| Table | Grain | Purpose | Partitioning |
|---|---|---|---|
| `dim_date` | One row per calendar day | Calendar attributes. | None |
| `dim_store` | One row per store | Store attributes. | None |
| `dim_product` | One row per product | Product attributes. | None |
| `dim_supplier` | One row per supplier | Supplier attributes. | None |
| `fact_stock_movement` | One row per movement | Inventory movement facts. | `days(movement_ts)` |
| `fact_purchase_order_line` | One row per purchase order line | Purchasing facts. | `months(order_date)` |
| `table_health_log` | One row per table per health check | Historical health measurements. | None |

The assignment also separately requires an `etl_watermark` Iceberg table for incremental processing. It is an additional control table, not one of the seven business/health tables above.

### Important business rules

1. Quantities are signed. Sales, transfers out and write-offs are negative. Stock on hand for a store and product is the sum of its movements.
2. A purchase order status change updates the existing line; it does not create a second row.
3. `table_health_log` is append-only. Maintenance must never modify it.

### Foreign keys and dimensions

The fact tables refer to dimension records. For example, a stock movement should resolve to a valid store and product. The initial-load milestone requires zero null foreign keys in both fact tables.

---

## 7. Data pipeline implementation

The required data engineering work has four main jobs, followed by maintenance:

| Job | Responsibility |
|---|---|
| `initial_load.py` | Load historical source data and create/populate the required Iceberg model. |
| `incremental_load.py` | Load new and changed records using watermarks and MERGE. |
| `trickle_append.py` | Deliberately create many small appends to reproduce the small-file problem. |
| `health_check.py` | Read Iceberg metadata, time a standard query and append measurements to `table_health_log`. |

### 7.1 Initial load

**Goal:** populate the lakehouse with the existing historical data for the first time.

A simplified sequence is:

1. Start/configure a Spark session with access to the Iceberg catalog and PostgreSQL JDBC driver.
2. Read the six source tables from PostgreSQL using JDBC.
3. Profile the source data and understand its columns, types, keys and date ranges.
4. Create the required Iceberg tables with explicit `CREATE TABLE ... USING iceberg` DDL.
5. Prepare dimensions and facts, including resolving dimension keys.
6. Write the prepared data into Iceberg.
7. Validate row counts, stock totals and foreign keys.

Example: read one source table with Spark JDBC.

```python
source_df = (
    spark.read
    .format("jdbc")
    .option("url", jdbc_url)
    .option("dbtable", "stock_movements")
    .option("user", pg_user)
    .option("password", pg_password)
    .option("driver", "org.postgresql.Driver")
    .load()
)
```

This produces a Spark DataFrame. A DataFrame is a table-like collection of records that Spark can process.

Simplified example of an Iceberg table definition:

```sql
CREATE TABLE IF NOT EXISTS lakehouse.retail.fact_stock_movement
(
    movement_id BIGINT,
    movement_ts TIMESTAMP,
    date_key INT,
    store_key INT,
    product_key INT,
    movement_type STRING,
    quantity BIGINT,
    _loaded_at TIMESTAMP
)
USING iceberg
PARTITIONED BY (days(movement_ts));
```

Simplified write example:

```python
prepared_df.writeTo(
    "lakehouse.retail.fact_stock_movement"
).append()
```

These are teaching examples, not a complete runnable job. The actual source columns, types, joins, catalog configuration and table DDL must be checked against the mentor's starter kit.

**Initial-load checks required by the brief:**

- All seven required tables exist with the specified partitioning.
- The partition specifications are visible in `DESCRIBE TABLE EXTENDED`.
- Stock on hand per store matches the equivalent PostgreSQL calculation, or every difference is explained.
- Both fact tables have zero null foreign keys.

### 7.2 Incremental load

**Goal:** after the initial load, process only source records that are new or changed since the previous successful run.

Example:

- Monday: PostgreSQL contains 2,000,000 movements. The initial load copies them.
- Tuesday: 5,000 new movements arrive. The incremental job should process those new movements, not reload the entire history.

The brief requires:

- One watermark per source table in `etl_watermark`.
- Watermarks update only after the load succeeds.
- `MERGE` into `fact_stock_movement` using `movement_id`.
- `MERGE` into `fact_purchase_order_line` using `(po_id, line_no)`.
- Duplicates inside each incoming batch must be removed before MERGE.
- A purchase order changing from `OPEN` to `RECEIVED` must update its existing lines in Iceberg.

A watermark is like a bookmark: it records how far a job has processed. If the job fails, the watermark must not move forward in a way that causes unprocessed records to be skipped.

A watermark column might be based on an `updated_at` field, but the correct choice depends on the source schema and update behaviour. The exact extraction logic cannot be finalised until the starter kit/source schema is available.

The assignment's idempotency test is important: running the incremental job twice with no new source changes should leave row counts, stock totals and data files unchanged.

### 7.3 Trickle append: intentionally create the small-file problem

This is a controlled experiment, not the normal final loading pattern.

The brief requires `trickle_append.py` to:

1. Run the data generator in `--minutes 15` mode.
2. Append each micro-batch to `fact_stock_movement` using a plain INSERT/append.
3. Run at least 60 batches, representing 15 simulated hours.
4. Run a health check after every 10 batches.

The purpose is to demonstrate that frequent small appends can create many small data files, manifests and snapshots.

For at least seven health measurements, take a baseline measurement before the first batch and then measure after every ten batches through batch 60.

### 7.4 Health check job

The job reads Iceberg metadata tables for the target fact table:

- `.snapshots`
- `.files`
- `.manifests`

It also times a standard query: stock on hand by store for the last seven days.

It appends one row per check to `table_health_log`, including measurements such as:

- `checked_at`
- `table_name`
- `snapshot_count`
- `data_file_count`
- `avg_file_size_mb`
- `manifest_count`
- `total_records`
- `sample_query_seconds`

The health log is historical evidence for the dashboard chart. It must be append-only and excluded from maintenance.

---

## 8. Medallion Architecture design

> **Decision (30 December 2026):** we use all three layers. The mentor left this choice to us. Gold is `lakehouse.retail`.

We discussed whether the pipeline could be divided into Bronze, Silver and Gold instead of extracting from PostgreSQL and cleaning/transforming everything in one Spark job.

**Yes. The first proposed approach is the correct Medallion pattern:** each layer is stored in the lakehouse, and Spark reads from one layer, processes it and writes to the next layer.

```text
PostgreSQL
    |
    | JDBC extraction with Spark
    v
BRONZE Iceberg tables  (raw/source-preserving data)
    |
    | Spark reads Bronze
    v
SILVER Iceberg tables  (cleaned and validated data)
    |
    | Spark reads Silver
    v
GOLD Iceberg tables    (business-ready dimensions and facts)
```

The alternative idea — preparing Bronze, Silver and Gold inside PostgreSQL and then copying the final result into Iceberg — is not the normal Medallion lakehouse design. It would put the transformations in the source database and would not preserve Bronze/Silver as Iceberg lakehouse layers.

### 8.1 Bronze — preserve what arrived

Bronze is the raw landing layer.

Typical work:

- Read PostgreSQL source tables through JDBC.
- Store every source column as text, so that any value is accepted. Silver applies the real types.
- Preserve source records, including duplicates and suspicious values, so they can be investigated later.
- Add the ingestion time.
- Append each extracted batch to the matching Bronze Iceberg table.

Table names:

- `stores`
- `suppliers`
- `products`
- `stock_movements`
- `purchase_orders`
- `purchase_order_lines`

We add control columns: `_ingested_at` (when), `_source_table` (from where), `_row_number` (position in its run, to tell identical copies apart) and `_run_id` (which run). There is no source file name, because the source is a database table, not a file.

### 8.2 Silver — clean and validate

Silver reads Bronze tables using Spark. It does not need to reconnect to PostgreSQL for every transformation.

Typical work:

- Apply data types and standard formats.
- Remove duplicate business records using a defined deterministic rule.
- Check required fields and valid values.
- Check that referenced stores/products/suppliers exist.
- Separate invalid records into rejection/quarantine tables with reasons.
- Resolve changed purchase order lines so each `(po_id, line_no)` remains one current row.

Example concept:

```python
bronze_df = spark.table(
    "lakehouse.stg.stock_movements"
)

valid_df = bronze_df.filter("quantity IS NOT NULL")
rejected_df = bronze_df.filter("quantity IS NULL")
```

**In this project:** Silver removes duplicate movements, fixes signs and keeps unknown product IDs as sent. Each Silver table has its own reject table, such as `stock_movements_rejects`. It holds the row as received, plus `reject_reason` and `_rejected_at`.

| Problem | What happens |
|---|---|
| Older copy of a duplicate | Rejected: `duplicate` |
| Missing key or required value | Rejected |
| Unknown movement type | Rejected |
| Store or supplier does not exist | Rejected |
| Order line without its header | Rejected |
| Wrong sign | Fixed, not rejected |
| Unknown product | Kept; Gold uses the "Unknown" product |

**Check:** Bronze rows = Silver rows + rejected rows.

The code above is only a simple illustration. A real job should write rejected records to a rejection table and use deterministic duplicate handling. `dropDuplicates()` alone may not guarantee which version is retained when duplicate records have different update timestamps.

### 8.3 Gold — business-ready model

Gold reads Silver tables and applies business modelling:

- Build dimensions.
- Resolve surrogate keys.
- Build fact tables.
- Apply the business definitions required for reporting.

For this assignment, the Gold outputs should preserve the exact required final table names and structure in `lakehouse.retail`, such as `dim_store`, `dim_product`, `fact_stock_movement` and `fact_purchase_order_line`.

### Load log — what happened between layers

`lakehouse.logs.etl_log` gets one row per table for each step: source to Bronze, Bronze to Silver, and Silver to Gold. One table with a `step` column covers all three, so a whole run can be read in one query.

It records the run ID, step, table, start and end time, rows read, written, rejected and fixed, the status, and the error message if a step fails. A run with no new data writes no log row, because the brief says such a run must create no new data files.

**Rejects or log?** A reject table answers "which rows were left out, and why?". The log answers "did each step work, and how many rows moved?".

### 8.4 Layout we use

The project brief specifies the seven final tables in `lakehouse.retail`; it does **not** explicitly require Bronze and Silver namespaces. Therefore:

- Keep the required Gold/final outputs in `lakehouse.retail`.
- Add `lakehouse.stg` (Bronze) and `lakehouse.tmp` (Silver) as our own enhancement. Both hold permanent tables.
- Do not rename or replace the required final tables.

Layout:

```text
lakehouse.stg
    stores
    suppliers
    products
    stock_movements
    purchase_orders
    purchase_order_lines

lakehouse.tmp
    stores
    suppliers
    products
    stock_movements
    purchase_orders
    purchase_order_lines
    stores_rejects
    suppliers_rejects
    products_rejects
    stock_movements_rejects
    purchase_orders_rejects
    purchase_order_lines_rejects

lakehouse.logs
    etl_log

lakehouse.retail
    dim_date
    dim_store
    dim_product
    dim_supplier
    fact_stock_movement
    fact_purchase_order_line
    table_health_log
    etl_watermark
```

### 8.5 Does each layer need a different Spark session?

No. The same configured Spark session can read from PostgreSQL, read/write Iceberg Bronze, read/write Iceberg Silver and read/write Iceberg Gold. Separate Python jobs can still be used for clean code organisation and independent execution.

The key requirement is that each job uses the correct Spark/Iceberg catalog configuration and that the next stage only processes data successfully committed by the previous stage.

---

## 9. Incremental loading, watermarks and MERGE

### What is incremental loading?

Instead of repeatedly reading all historical records, the pipeline reads only records created or changed since the last successful run.

### What is a watermark?

A watermark is a saved processing position, often based on a source update timestamp or another reliable change-tracking value.

Example:

| Run | Source total | Newly detected records | Action |
|---|---:|---:|---|
| Initial load | 2,000,000 | 2,000,000 | Load history. |
| Next run | 2,005,000 | 5,000 | Process new records. |
| Following run | 2,008,000 | 3,000 | Process new records. |

This is an illustration, not actual project data.

The exact watermark strategy depends on the source schema. A simple timestamp watermark can miss records if timestamps are late, duplicated or updated out of order. A robust design may use an overlap/lookback window plus key-based deduplication, or a composite watermark, depending on the source guarantees.

### What does MERGE do?

MERGE matches incoming records to existing target records:

- If a matching key exists, update the existing target row when appropriate.
- If no matching key exists, insert a new row.

For this project:

- Stock movement key: `movement_id`.
- Purchase order line key: `(po_id, line_no)`.

MERGE helps prevent the same movement from being inserted repeatedly and allows purchase order status changes to update existing lines.

### What does idempotent mean?

An operation is idempotent when running it again with the same input does not create additional changes.

For this capstone, if no new source data has appeared, running the incremental job twice should not change row counts, stock totals or create additional data files.

### Watermark update timing

The brief says watermarks are updated only after the load succeeds. With our three layers, the watermark moves only after Gold succeeds, so a successful Bronze write is never mistaken for a finished load. Each stage should be restartable without duplicating already committed output.

---

## 10. How to run the pipeline without Airflow

Airflow is **not explicitly required** by the project brief.

There are two separate ideas:

- **Pipeline execution/orchestration:** which jobs run, and in what order.
- **Scheduling:** when the pipeline starts.

We use one folder per layer, and `initial_load.py` and `incremental_load.py` run the layers in order. The general idea is a Python controller that runs separate jobs in sequence:

```text
initial_load.py
    |
    +--> bronze/load_bronze.py
    |
    +--> silver/  (one file per table)
    |
    +--> gold/    (one file per dimension and fact)
```

Illustrative Python pattern:

```python
def main():
    run_bronze_job()
    run_silver_job()
    run_gold_job()

if __name__ == "__main__":
    main()
```

The actual implementation should check each job's exit status and stop if a previous stage fails. It should also log the run ID, batch ID, start/end time, counts and errors.

Ways to start a job:

1. **Manual:** run `python jobs/incremental_load.py` when needed.
2. **Operating system scheduler:** Windows Task Scheduler or Linux `cron` can start the script at a configured time.
3. **Airflow or another orchestrator:** optional if the mentor requires it or if the project is extended.

The project brief requires running the generator in day mode and executing the incremental job at least once every working day from Day 3 to Day 9. It does not prescribe a scheduler product. Follow the mentor's expected execution method if one is specified separately.

### Two kinds of automation

- **Data pipeline automation:** automatically extracts, processes and loads new/changed data.
- **Maintenance automation:** executes an approved Iceberg maintenance plan.

Both are part of the project. Maintenance is not the only automation requirement.

---

## 11. Small-file problem and Iceberg maintenance

### What is the small-file problem?

Imagine a warehouse receiving many tiny boxes instead of a smaller number of well-organised large boxes. Finding the required item becomes less efficient.

In a lakehouse, frequent small appends can create many small data files. Iceberg also tracks table state through snapshots and metadata/manifests. A query may need to plan work across many files, increasing overhead even if the query returns the same business records.

The assignment intentionally asks you to reproduce this problem with at least 60 small-batch appends.

### Required maintenance procedures

| Iceberg procedure | What it addresses | Important point |
|---|---|---|
| `rewrite_data_files` | Many small data files | Combines/reorganises data files. Explain the chosen target file size. |
| `rewrite_manifests` | Many small manifests | Reorganises manifests, which can reduce planning overhead. |
| `expire_snapshots` | Snapshot and metadata build-up | Old snapshots become unavailable for time travel after expiry. |
| `remove_orphan_files` | Files not referenced by valid snapshots | Use a safety window (`older_than`) to avoid deleting files that may still be needed. |

The brief says to run these procedures on `fact_stock_movement` through `CALL lakehouse.system.*` and then run the health check again.

### Evidence required

Record actual before-and-after values for:

- Snapshot count.
- Data file count.
- Average file size.
- Manifest count.
- Standard query execution time.

Also prove that:

- The standard stock-on-hand query returns exactly the same totals before and after maintenance.
- A time-travel query to an expired snapshot produces an error; capture that error in the README.

Maintenance should improve storage organisation/performance without changing the business result.

---

## 12. AI maintenance copilot

The AI part uses tools to inspect table health and propose maintenance.

### MCP tools required by the brief

| Tool | Purpose |
|---|---|
| `get_table_health` | Read live Iceberg metadata and return metrics, thresholds, status, failed threshold, snapshot ID and read time. |
| `get_health_history` | Read prior measurements from `table_health_log`. |
| `plan_maintenance` | Prepare a plan with procedures, parameters, expected effects and what may be lost. Save it as `PROPOSED`; do not change the lakehouse. |
| `run_maintenance` | Execute only a plan that is `APPROVED` and has not already run. Record the result. |

### Plan states

The brief requires plans to be stored in PostgreSQL in `app.maintenance_plans` with these states:

- `PROPOSED`
- `APPROVED`
- `EXECUTED`
- `EXPIRED`

Plans expire after 15 minutes.

Only `POST /plans/{id}/approve`, called by the Confirm button, can set a plan to `APPROVED`. The run tool must refuse a proposed, expired, already executed or disallowed plan.

Only these tables can be maintained:

- `fact_stock_movement`
- `fact_purchase_order_line`

Health thresholds belong in a configuration file, not only in the AI prompt.

### Example user interaction

1. User asks: “Is the stock movement table healthy?”
2. Agent calls `get_table_health` and reports the real metrics with the check time.
3. User asks: “Clean it up.”
4. Agent calls `plan_maintenance` and presents the proposed plan, including what may be lost.
5. User reviews the plan and presses Confirm.
6. The backend approves that exact plan.
7. The agent/tool calls `run_maintenance`.
8. The application performs a fresh health check and reports before-and-after measurements.

The agent must not say maintenance is complete until the execution tool reports success.

---

## 13. Local setup and disk-location notes

The project brief's starter kit is expected to include Docker Compose services such as Spark with Iceberg, the Iceberg REST catalog, MinIO, PostgreSQL and Jupyter.

The brief recommends:

- Docker Desktop.
- 16 GB RAM recommended (8 GB free at minimum).
- 20 GB free disk space.

### Project on D: and Docker storage on C:

Keeping the project folder on `D:` is fine. However, Docker Desktop may still store container images, containers and volume data on `C:`. Moving the project folder alone does not move Docker's internal storage.

If Docker Desktop's disk image is moved to `D:`, use the supported Docker Desktop settings/migration process rather than manually moving or deleting Docker's internal files.

Before storage migration, back up important persistent data (especially database volumes). Avoid Factory Reset, uninstalling Docker or running destructive prune commands as part of a normal migration.

A possible folder arrangement is:

```text
D:\
├── Kailash-Inventory-Project\
│   ├── docker-compose.yml
│   ├── jobs\
│   ├── notebooks\
│   └── ...
└── DockerData\  (only if Docker Desktop is configured to use this location)
```

The exact Docker Desktop settings depend on the installed version and storage backend. Confirm the current setting before assuming where Docker data is stored.

---

## 14. Suggested project structure

This is the planned structure. It is not the mentor's original starter-kit structure.

```text
kailash-inventory/
│
├── docker-compose.yml
├── .env.example
├── .gitignore
├── README.md
│
├── jobs/
│   ├── utils/                 (common.py: shared code; log_sql/: the load log)
│   ├── bronze/                (one job for all 6 tables; queries in bronze/sql/)
│   ├── silver/                (one file per table; queries in silver/sql/)
│   ├── gold/                  (one file per dimension and fact; queries in gold/sql/)
│   ├── initial_load.py        (runs the layers in order)
│   ├── incremental_load.py
│   ├── trickle_append.py
│   └── health_check.py
│
├── sql/
│   └── reconciliation.sql
│
├── notebooks/
│   └── 01_profiling.ipynb
│
├── config/
│   └── settings.py
│
├── mcp_lakehouse/
├── backend/
├── frontend/
├── tools/
└── docs/
```

Keep secrets in `.env`, ensure `.env` is ignored by Git, and never commit API keys or database passwords.

---

## 15. Key terms glossary

| Term | Simple meaning |
|---|---|
| Data pipeline | A set of steps that moves and processes data. |
| Lakehouse | A data platform that combines data-lake storage with table/warehouse-style management. |
| Iceberg | A table format that manages data files and table metadata such as snapshots and manifests. |
| Spark | A distributed data processing engine. |
| PySpark | Python API for using Spark. |
| DataFrame | A table-like structure that Spark reads and transforms. |
| JDBC | A standard way for applications such as Spark to connect to databases. |
| Medallion Architecture | A layered data design: Bronze (raw), Silver (cleaned), Gold (business-ready). |
| Bronze | Raw/source-preserving data layer. |
| Silver | Cleaned, validated and standardised data layer. |
| Gold | Business-ready dimensions, facts and outputs. |
| Dimension table | Stores descriptive information, such as products or stores. |
| Fact table | Stores measurable business events, such as stock movements or purchase order lines. |
| Partition | A way to organise table data by values such as date. |
| Incremental load | Process only data that is new or changed since a prior run. |
| Watermark | Saved position that indicates how far processing has progressed. |
| MERGE | Match incoming records to target records to insert new rows or update existing rows. |
| Idempotency | Re-running the same operation does not create extra changes. |
| Snapshot | A recorded state/version of an Iceberg table. |
| Manifest | Metadata describing data files in an Iceberg table. |
| Compaction | Rewriting many small data files into fewer, larger files. |
| Orphan file | A file in storage that is no longer referenced by a valid table snapshot. |
| MCP | A standard protocol for connecting AI applications to external tools and context. |
| FastAPI | Python framework for building backend APIs. |
| Scheduler | A tool that starts a job at a chosen time or interval. |
| Orchestration | Controlling which jobs run, in what order and with what dependencies. |

---

## 16. Important decisions and open points

### What the assignment clearly requires

- PostgreSQL is the source database.
- Spark/PySpark performs the data jobs.
- Iceberg is the lakehouse table format.
- Seven specified business/health tables must be created with the required partition specifications.
- Initial load, incremental load, small-file reproduction, health checks and maintenance must be demonstrated.
- Incremental loading must use watermarks and MERGE for the two fact tables.
- The AI copilot must report real health measurements and require human approval for maintenance.

### What we chose to add

- Add Bronze, Silver and Gold Iceberg layers.
- Add one reject table per Silver table, and one load log shared by all steps.
- Keep the assignment's required final tables in `lakehouse.retail`.
- Use one folder per layer in `jobs/`, with one file per Silver and Gold table. Short runner scripts fix the order.
- Optionally use Windows Task Scheduler or cron to start the job.

### What must be confirmed when the starter kit arrives

1. Exact PostgreSQL column names, data types, primary keys and update behaviour.
2. Docker Compose service names, ports, credentials and volume configuration.
3. Spark and Iceberg catalog configuration.
4. How source watermarks should be calculated, especially for late or updated records.
5. Whether the mentor expects a particular job execution method or scheduler.

### Current working principle

Do not invent source columns or assume the starter kit configuration. First inspect the actual source schema and provided project files. Then implement and test each job against the real environment.

---

## Quick recap

- **PostgreSQL** is the source of the business data.
- **Spark** reads and processes the data.
- **Iceberg** stores the resulting tables and metadata.
- **Bronze → Silver → Gold** are the three layers we use, each stored in Iceberg.
- **Incremental loading** keeps the lakehouse updated without reloading all historical data.
- **Watermarks and MERGE** help track progress and prevent duplicate records.
- **Each job runs its layers in order**; Airflow is not explicitly mandated.
- **A scheduler** can start the job, but scheduling and processing are separate concerns.
- **The maintenance copilot** reads health, proposes a plan and executes only after human approval.

**Core idea:** Build a reliable data pipeline first. Then build an AI assistant that can inspect and safely maintain the Iceberg lakehouse.
