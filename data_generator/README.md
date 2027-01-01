# Running the data generator: every case

`generate.py` creates the test data in the source database, `pos_db`. It never touches the lakehouse.

Run it from the project folder. Every command below starts with:

```bash
docker compose exec jupyter python data_generator/generate.py
```

The numbers are for `SCALE=1`, starting from a fresh fill (2,007,215 movements, data ends 29 Dec 2026 21:00 Nepal time).

## Commands that work

| Arguments | What happens | Safe to repeat? |
|---|---|---|
| `--seed-all` | First fill: creates the tables and 12 months of data | Yes, it stops if data exists |
| `--seed-all --reset` | **Deletes all `pos_db` data**, then fills it again | Gives the same data, but added batches are lost |
| `--minutes 15` | Adds the next 15 minutes of movements | Adds more rows each time |
| `--minutes 30`, `45`, ... | Adds that many minutes, in 15-minute steps | Adds more rows each time |
| `--day` | Adds 14 trading hours of movements, plus purchase order changes | Adds more rows each time |

## Rows added, from a fresh fill

New rows go into the same tables. Stores, suppliers and products get no new rows, but each `--day` changes 1 store, 1 supplier and 5 products.

| Run | New movements | New orders | New order lines | Old orders changed | Data now ends (Nepal time) |
|---|---:|---:|---:|---:|---|
| `--minutes 15` | 100 | 0 | 0 | 0 | 30 Dec 07:15 |
| `--minutes 15`, twice | 100 + 98 = 198 | 0 | 0 | 0 | 30 Dec 07:30 |
| `--minutes 30` | 199 | 0 | 0 | 0 | 30 Dec 07:30 |
| `--day` | 5,446 | 85 | 703 | 99 | 30 Dec 21:00 |
| `--minutes 840` | 5,446 | 0 | 0 | 0 | 30 Dec 21:00 |
| `--day`, twice | 5,446 + 5,438 = 10,884 | 167 | 1,399 | 194 | 31 Dec 21:00 |
| `--minutes 15`, then `--day` | 100 + 5,414 = 5,514 | 82 | 710 | 174 | 31 Dec 07:15 |

- `--minutes 840` is as long as `--day`, but only `--day` changes purchase orders, stores, suppliers and products.
- `--day` always adds 14 trading hours. If the data ends in the middle of a day, it runs into the next day.
- `--minutes 15` twice is not the same as `--minutes 30` once: each run starts its own random sequence.

## Planted mistakes in new batches

New batches can also contain the defects listed in `docs/defects_and_handling.md`. A small batch may have none.

Movements damaged by one `--day` after a fresh fill:

| Sent twice | Missing value | Late | Unknown store | Unknown product | Unknown type | Wrong sign |
|---:|---:|---:|---:|---:|---:|---:|
| 23 | 5 | 47 | 4 | 8 | 5 | 10 |

## Commands that stop with a message

None of these change any data.

| Case | Message |
|---|---|
| `--seed-all` when data exists | `pos_db already has data. Add --reset to delete it and start again.` |
| `--minutes 15` or `--day` before the first fill | `pos_db is empty. Run --seed-all first.` |
| No arguments, or only `--reset` | `one of the arguments --seed-all --minutes --day is required` |
| Two modes, such as `--day --minutes 15` | `argument --minutes: not allowed with argument --day` |
| `--minutes 20`, `0` or `-15` | `--minutes must be a multiple of 15` |
| `--minutes abc` | `argument --minutes: invalid int value: 'abc'` |
| `--minutes` with no number | `argument --minutes: expected one argument` |
| `SCALE` is 0, or above 1 | `SCALE must be above 0 and at most 1` |

## Watch out for

- `--reset` works only with `--seed-all`. With `--minutes` or `--day` it is ignored, and the batch is still added.
- `SCALE` in `.env` also sets the batch size: `--minutes 15` adds about 100 movements at `SCALE=1`, but about 10 at `SCALE=0.1`. After changing it, run `docker compose up -d`. Existing data keeps its size until you use `--seed-all --reset`.
- Time is simulated. Each batch continues from the newest `updated_at`, skips closed hours (21:00 to 07:00) and ignores the real clock.
- Each run is saved in one go at the end. If it fails halfway, nothing from that run is kept.
- The same commands in the same order, at the same `SCALE`, always give the same data.

## Order for testing the load jobs

Bronze is built; the Silver and Gold steps are planned. The numbers are what Bronze reads.

| Step | Command | What the load job should then do |
|---|---|---|
| 1 | `--seed-all --reset` | Initial load reads 2,007,215 movements |
| 2 | nothing | Incremental load finds 0 new rows and changes nothing |
| 3 | `--minutes 15` | Incremental load reads 100 movements |
| 4 | `--day` | Incremental load reads 5,414 movements, 82 new orders and 174 changed orders |
| 5 | nothing | Incremental load again finds 0 new rows |

To check the source at any time:

```sql
SELECT count(*) AS movements, max(updated_at) AS data_ends FROM stock_movements;
```
