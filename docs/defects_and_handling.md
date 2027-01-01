# Planted defects and how the pipeline handles them

Defects 1 to 8 are in the test data we generate ourselves. Defect 9 is not planted: you make it by editing a row by hand. The mentor's starter kit will have its own, which may differ.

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
| 9 | Row edited directly, `updated_at` not changed | Sale 101 goes from `-3` to `-5`, but `updated_at` still says Monday | Adds the new version and keeps the old one (see below) | Uses the newest version | Updates the existing row |

Defects 5 and 8 are not rejected, because those sales really happened. Dropping them would make the stock totals wrong.

## Defect 9: a row is edited, but `updated_at` is not

Bronze reads only movements with a recent `updated_at`. If someone changes an old sale and leaves `updated_at` as it was, Bronze would not read that row, and the change would be lost.

| Table | How the change is caught |
|---|---|
| Movements | The source sets `updated_at` to the newest time in the table (a trigger in `schema.sql`). Bronze reads from that time on, so it sees the row. |
| Orders | Bronze compares every column of the whole table, so it does not depend on `updated_at`. The source sets `updated_at` here too. |
| Stores, suppliers, products, order lines | They have no `updated_at`. Bronze compares every column of the whole table. |

Example, after the edit and the next load:

| Bronze row | quantity | updated_at |
|---|---:|---|
| Sale 101, old version | -3 | Monday |
| Sale 101, new version | -5 | newest time in the table |

To try it, edit one movement in `pos_db`, then load Bronze twice. The first load adds 1 movement, the second adds 0.

```sql
UPDATE stock_movements SET quantity = quantity - 1
WHERE movement_id = (SELECT movement_id FROM stock_movements WHERE quantity IS NOT NULL ORDER BY updated_at LIMIT 1);
```

If a row is edited twice between two loads, Bronze sees only the last edit.

## About the test data

- `notebooks/01_profiling.ipynb` finds and counts defects 1 to 8.
- Changes to existing rows (defect 3) happen only with `--day`.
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
- **Rows deleted from the source are not detected.** New and changed rows are handled, deleted ones are not. Example: store 5 is deleted from `pos_db`, but it stays in Bronze with nothing to show that it was deleted, so Silver and Gold would still use it.
  - Why we accept it: a store system normally corrects a sale by adding a row (such as an `ADJUSTMENT`), not by deleting it. Bronze picks up the added row.
  - How it could be handled: add an `_is_deleted` flag. For the 5 smaller tables, compare Bronze with the source and flag the IDs that are missing. For movements, the source sets the flag itself, or we read the database's change log (CDC), because comparing 2 million rows on every run is slow. Silver would then leave out the flagged rows.

## Still to decide

If one ID comes twice with different values and no `updated_at` (store 5 in Kathmandu and in Lalitpur), which row should Silver keep? Our data does not contain this case yet; the Bronze tests do.
