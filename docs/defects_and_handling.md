# Planted defects and how the pipeline handles them

These 8 defects are in the test data we generate ourselves. The mentor's starter kit will have its own, which may differ.

To make them possible, the source tables have no unique, not-null, foreign-key or allowed-value rules. IDs are uuid4 values; the short IDs below are only examples.

## What each layer does

| Layer | Job | Status |
|---|---|---|
| Bronze | Copies every source row exactly as it is, mistakes included. Fixes and rejects nothing. | Built |
| Silver | Fixes what can be fixed. Moves the rest to `<table>_rejects` with a reason. | Planned |
| Gold | Links rows to stores, suppliers and products. | Planned |

For every table, Bronze rows = Silver rows + rejected rows, so no row disappears without a reason.

## The defects

| # | Defect | Example | Bronze | Silver (planned) | Gold (planned) |
|---|---|---|---|---|---|
| 1 | Duplicate ID | Sale 101 is sent twice | Keeps both | Keeps the newest, rejects the other | One row: MERGE on the ID |
| 2 | Missing ID or required value | A sale with no quantity | Keeps it | Rejects it | Never sees it |
| 3 | Arrives late or changes later | Sold Monday, arrives Wednesday; an order goes from OPEN to RECEIVED | Loads it in the next run; a change is added as a new version | Uses the newest version | Updates the existing row |
| 4 | Store or supplier does not exist | A sale in store 99 | Keeps it | Rejects it | Never sees it |
| 5 | Unknown product | A sale of product 2003 | Keeps it | Keeps it | Links it to the "Unknown" product, `-1` |
| 6 | Order line without its order | A line for missing order 900 | Keeps it | Rejects it | Never sees it |
| 7 | Unknown movement type | `RETURN` | Keeps it | Rejects it | Never sees it |
| 8 | Wrong sign | A sale of `+3` instead of `-3` | Keeps `+3` | Changes it to `-3` and counts it in `etl_log` | Uses `-3` |

Defects 5 and 8 are not rejected, because those sales really happened. Dropping them would make the stock totals wrong.

## Rows planted

Counts are for a fresh `--seed-all` at `SCALE=1`. `notebooks/01_profiling.ipynb` shows the evidence.

| # | Stores | Suppliers | Products | Movements | Orders | Order lines |
|---|---:|---:|---:|---:|---:|---:|
| 1. Duplicate ID | 1 | 2 | 20 | 7,583 | 112 | 526 |
| 2. Missing value | 1 | 1 | 5 | 3,034 | 62 | 270 |
| 3. Late | - | - | - | 15,324 | - | - |
| 4. Unknown store or supplier | - | - | 5 | 1,581 | 30 | - |
| 5. Unknown product | - | - | - | 3,068 | - | 278 |
| 6. Line without its order | - | - | - | - | - | 689 |
| 7. Unknown type | - | - | - | 1,526 | - | - |
| 8. Wrong sign | - | - | - | 4,568 | - | - |

- **Changes (defect 3)** happen only with `--day`. Each day changes 1 store, 1 supplier, 5 products and about 100 orders with their lines.
- **3,861 of the 7,583 repeated movements are exact copies.** The others have a later `updated_at`.
- **The 689 lines belong to 79 orders:** some were left out on purpose, and some lost their `po_id` (defect 2).
- In stores, suppliers and products, the bad rows are extra rows. Damaging a real store would make all of its sales wrong too.
- Purchase orders and RECEIPT movements are generated separately, so their quantities are not meant to match.

## How Bronze finds new rows

| Tables | Method |
|---|---|
| Movements | Too big to compare whole. Read rows from the newest `updated_at` in Bronze onwards, and rows with none. Leave out the copies Bronze already has. |
| Stores, suppliers, products, orders, order lines | Read the whole table. Compare **all columns** with the latest version in Bronze, and add what differs. |

The source sets `updated_at` itself when a movement or order is changed without it (a trigger in `schema.sql`), so that no change is missed.

Always continue from the newest `updated_at` really loaded, never from the clock time. Otherwise rows that arrive later with an older time are skipped.

Running Bronze again with no new data adds nothing.

**Known limits:**
- A movement that appears later with an `updated_at` older than the newest one loaded is missed.
- In the other 5 tables, an identical second copy that appears in a later run is not recorded. A new row without an ID makes all rows without an ID be copied again.
- Rows deleted from the source are not recorded.

## Still to decide

If one ID comes twice with different values and no `updated_at` (store 5 in Kathmandu and in Lalitpur), which row should Silver keep? Our data does not contain this case yet; the Bronze tests do.
