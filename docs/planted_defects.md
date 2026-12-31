# Planted defects in our own test data

These 6 defects are in the data and example code we made ourselves. The mentor's starter kit will have its own, which may differ.
Counts are for a fresh `--seed-all` at `SCALE=1`. The guards are built in later milestones.

| # | Defect | Example | Rows | Planned guard |
|---|---|---|---:|---|
| 1 | The same movement is sent twice | Movement 101 arrives at 10:00 and again at 10:03 | 7,740 | Bronze keeps both; Silver keeps the newest and the older copy goes to `stock_movements_rejects`; Gold uses MERGE on `movement_id` |
| 2 | A sale arrives 1 to 3 days late | `movement_ts` is Monday, `updated_at` is Wednesday | 15,544 | Load by `updated_at`, not `movement_ts` |
| 3 | A sale has a positive quantity | `+3` instead of `-3`, so stock goes up | 4,726 | Silver corrects the sign by movement type; `etl_log` records how many |
| 4 | A purchase order changes, but only its header shows it | Status becomes RECEIVED; the lines have no `updated_at` | all lines | Find changed lines through the header |
| 5 | The product does not exist in `products` | `product_id` 2003 | 3,097 | Silver keeps the ID; Gold points it to an "Unknown" product (`-1`), so no key is null |
| 6 | Example code skips rows: `data_generator/example_incremental.py` | It saves the clock time as its bookmark, so rows with an older `updated_at` never load | n/a | Save the newest `updated_at` really loaded |

`notebooks/01_profiling.ipynb` shows the evidence for 1 to 5.

Purchase orders and RECEIPT movements are generated separately, so their quantities are not meant to match.
