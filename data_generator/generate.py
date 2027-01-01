"""Fill pos_db with Kailash Mart data, then add new batches to it.

  python data_generator/generate.py --seed-all           first load: 12 months of data
  python data_generator/generate.py --minutes 15         one 15-minute batch of movements
  python data_generator/generate.py --day                one full trading day, plus purchase order changes

The random seed is fixed, so the same commands always give the same data.
Store, supplier and product names are in catalog.json.
Planted defects are listed in docs/defects_and_handling.md.
"""
import argparse
import itertools
import json
import os
import random
import uuid
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

SEED = 42
NEPAL = timezone(timedelta(hours=5, minutes=45))
FIRST_DAY, DAYS = date(2025, 12, 30), 365
OPENS, CLOSES = time(7), time(21)
QUARTER = timedelta(minutes=15)
QUARTERS_PER_DAY = 56  # 07:00 to 21:00
PRODUCT_COUNT, SUPPLIER_COUNT = 2000, 80
MOVEMENT_COLUMNS = "movement_id, store_id, product_id, movement_type, quantity, movement_ts, updated_at"

CATALOG = json.loads((Path(__file__).parent / "catalog.json").read_text())
STORES = CATALOG["stores"]


def new_id(rng):
    """A uuid4 made from our own random stream, so the same seed gives the same IDs."""
    return str(uuid.UUID(int=rng.getrandbits(128), version=4))


def fixed_ids(name, count):
    rng = random.Random(f"{SEED}:{name}")
    return [new_id(rng) for _ in range(count)]


STORE_IDS, SUPPLIER_IDS = fixed_ids("stores", len(STORES)), fixed_ids("suppliers", SUPPLIER_COUNT)
PRODUCT_IDS = fixed_ids("products", PRODUCT_COUNT)
# Used in movements and orders, but missing from stores, suppliers and products (defects 4 and 5).
UNKNOWN_STORES, UNKNOWN_SUPPLIERS = fixed_ids("unknown stores", 2), fixed_ids("unknown suppliers", 2)
UNKNOWN_PRODUCTS = fixed_ids("unknown products", 5)


def suppliers(rng):
    names = itertools.product(CATALOG["supplier_types"], CATALOG["supplier_names"])
    return [(i, f"{name} {kind}", rng.randint(2, 14)) for i, (kind, name) in zip(SUPPLIER_IDS, names)]


def products(rng):
    """Pick PRODUCT_COUNT different brand, item and size combinations out of all the possible ones."""
    combos = [(category, brand, f"{brand} {item} {size}")
              for category, c in CATALOG["categories"].items()
              for item, brand, size in itertools.product(c["items"], CATALOG["brands"], c["sizes"])]
    # Its own random stream, so editing the catalog does not change the movements and orders.
    picked = random.Random(f"{SEED}:products").sample(combos, PRODUCT_COUNT)
    return [(i, name, category, brand, rng.choice(SUPPLIER_IDS), rng.randint(10, 60))
            for i, (category, brand, name) in zip(PRODUCT_IDS, picked)]


def with_defects(rng, rows, copies, no_id):
    """Stores, suppliers, products: add repeated rows (defect 1) and rows without an ID (defect 2).

    They are extra rows. Damaging a real store would make all of its sales wrong too.
    """
    return rows + rng.sample(rows, copies) + [(None, *row[1:]) for row in rng.sample(rows, no_id)]


def products_without_supplier(rng, rows):
    """Defect 4: extra products whose supplier does not exist."""
    return [(new_id(rng), f"{name} (new)", category, brand, rng.choice(UNKNOWN_SUPPLIERS), level)
            for _, name, category, brand, _, level in rng.sample(rows, 5)]


def next_quarter(now):
    """Start of the next 15 minutes in which stores are open."""
    local = now.astimezone(NEPAL)
    if local.time() >= CLOSES:
        local += timedelta(days=1)
    elif local.time() >= OPENS:
        return local
    return datetime.combine(local.date(), OPENS, NEPAL)


def movements(rng, start, count, stock):
    """One 15-minute batch. `stock` holds the true stock, so nothing is sold that is not there."""
    rows = []
    # The last event sits exactly on the end, so MAX(updated_at) tells the next run where to continue.
    seconds = sorted(rng.randint(1, 900) for _ in range(count - 1)) + [900]
    for second in seconds:
        ts = start + timedelta(seconds=second)
        store, product = rng.choice(STORE_IDS), rng.choice(PRODUCT_IDS)
        on_hand = stock.get((store, product), 0)
        kind = rng.choices(["SALE", "RECEIPT", "TRANSFER_OUT", "WRITE_OFF"], [82, 10, 4, 4])[0]
        quantity = {"SALE": rng.randint(1, 6), "RECEIPT": rng.randint(20, 60),
                    "TRANSFER_OUT": rng.randint(5, 15), "WRITE_OFF": rng.randint(1, 4)}[kind]
        if kind != "RECEIPT" and on_hand < quantity:
            kind, quantity = "RECEIPT", rng.randint(20, 60)
        signed = quantity if kind == "RECEIPT" else -quantity
        stock[store, product] = on_hand + signed
        row = [new_id(rng), store, product, kind, signed, ts, ts]
        rows.append(row)
        if kind == "TRANSFER_OUT":
            other = rng.choice([s for s in STORE_IDS if s != store])
            stock[other, product] = stock.get((other, product), 0) + quantity
            rows.append([new_id(rng), other, product, "TRANSFER_IN", quantity, ts, ts])
        elif kind == "SALE" and second < 900:  # the last event stays clean, because it marks the end
            plant_defect(rng, row, rows, start + QUARTER)
    return rows


def plant_defect(rng, row, rows, end):
    """Damage about 2.4% of sales, each at most once. The numbers are the ones in docs/defects_and_handling.md."""
    roll = rng.random()
    if roll < 0.005:  # 1: the till sends the same movement again, at the same time or a little later
        later = timedelta(seconds=rng.choice([0, rng.randint(5, 300)]))
        rows.append(row[:6] + [min(row[6] + later, end)])
    elif roll < 0.015:  # 3: the sale happened days ago but only arrives now
        row[5] -= timedelta(days=rng.randint(1, 3))
    elif roll < 0.018:  # 8: the sale has a positive quantity
        row[4] = -row[4]
    elif roll < 0.020:  # 5: the product is not in the products table
        row[2] = rng.choice(UNKNOWN_PRODUCTS)
    elif roll < 0.021:  # 4: the store is not in the stores table
        row[1] = rng.choice(UNKNOWN_STORES)
    elif roll < 0.022:  # 7: a movement type we do not know
        row[3] = "RETURN"
    elif roll < 0.024:  # 2: one value is missing
        row[rng.randrange(7)] = None


def order_rows(rng, orders):
    """Split orders into header rows and line rows, and damage about 1% of them on the way."""
    headers, all_lines = [], []
    for order, lines in orders:
        header, roll = list(order), rng.random()
        if roll < 0.003:  # 1: the order is there twice
            headers.append(list(header))
        elif roll < 0.005:  # 2: one value is missing. Not expected_date: the generator itself needs it
            header[rng.choice([0, 1, 2, 3, 5, 6])] = None
        elif roll < 0.006:  # 4: the store or supplier does not exist
            column, unknown = rng.choice([(1, UNKNOWN_SUPPLIERS), (2, UNKNOWN_STORES)])
            header[column] = rng.choice(unknown)
        if not 0.006 <= roll < 0.008:  # 6: the lines arrive without their order
            headers.append(header)
        for line in map(list, lines):
            roll = rng.random()
            if roll < 0.002:  # 1: the line is there twice
                all_lines.append(list(line))
            elif roll < 0.003:  # 2: one value is missing
                line[rng.randrange(6)] = None
            elif roll < 0.004:  # 5: the product is not in the products table
                line[2] = rng.choice(UNKNOWN_PRODUCTS)
            all_lines.append(line)
    return headers, all_lines


def new_order(rng, day, ts, lead_times, costs):
    po_id, supplier = new_id(rng), rng.choice(sorted(lead_times))
    order = [po_id, supplier, rng.choice(STORE_IDS), day, day + timedelta(days=lead_times[supplier]), "OPEN", ts]
    lines = [[po_id, n, p, rng.randint(1, 20) * 12, 0, costs[p]]
             for n, p in enumerate(rng.sample(sorted(costs), rng.randint(4, 13)), 1)]
    return order, lines


def progress_order(rng, order, lines, day, ts):
    """Move one unfinished order forward. Defect 3: lines change too, but have no updated_at."""
    if order[4] > day:
        return False
    if order[5] == "OPEN":
        status = rng.choices(["RECEIVED", "PARTIAL", "CANCELLED"], [70, 25, 5])[0]
    elif rng.random() < 0.5:
        status = "RECEIVED"
    else:
        return False
    order[5], order[6] = status, ts
    for line in lines:
        if status == "RECEIVED":
            line[4] = line[3]
        elif status == "PARTIAL":
            line[4] = line[3] // 2
    return True


def copy_rows(cur, target, rows):
    with cur.copy(f"COPY {target} FROM STDIN") as copy:
        for row in rows:
            copy.write_row(row)


def unit_costs():
    rng = random.Random(f"{SEED}:costs")
    return {p: round(rng.uniform(20, 900), 2) for p in PRODUCT_IDS}


def seed_all(cur, scale, reset):
    if reset:
        cur.execute("DROP TABLE IF EXISTS stores, suppliers, products, stock_movements,"
                    " purchase_orders, purchase_order_lines")
    cur.execute((Path(__file__).parent / "schema.sql").read_text())
    if cur.execute("SELECT EXISTS (SELECT FROM stores)").fetchone()[0]:
        raise SystemExit("pos_db already has data. Add --reset to delete it and start again.")

    rng = random.Random(SEED)
    supplier_rows, product_rows = suppliers(rng), products(rng)
    store_rows = [(i, *s) for i, s in zip(STORE_IDS, STORES)]
    copy_rows(cur, "stores", with_defects(rng, store_rows, copies=1, no_id=1))
    copy_rows(cur, "suppliers", with_defects(rng, supplier_rows, copies=2, no_id=1))
    copy_rows(cur, "products", with_defects(rng, product_rows, copies=20, no_id=5))
    copy_rows(cur, "products", products_without_supplier(rng, product_rows))

    first_open = datetime.combine(FIRST_DAY, OPENS, NEPAL)
    days = [FIRST_DAY + timedelta(days=d) for d in range(DAYS)]
    stock = {}
    with cur.copy(f"COPY stock_movements ({MOVEMENT_COLUMNS}) FROM STDIN") as copy:
        for store, product in itertools.product(STORE_IDS, PRODUCT_IDS):
            stock[store, product] = rng.randint(40, 120)
            copy.write_row((new_id(rng), store, product, "RECEIPT", stock[store, product], first_open, first_open))
        for day in days:
            for q in range(QUARTERS_PER_DAY):
                start = datetime.combine(day, OPENS, NEPAL) + q * QUARTER
                for row in movements(rng, start, batch_size(scale), stock):
                    copy.write_row(row)

    lead_times, costs = {s[0]: s[2] for s in supplier_rows}, unit_costs()
    orders, open_orders = [], []
    for day, count in zip(days, orders_per_day(scale)):
        ends = [datetime.combine(day, OPENS, NEPAL) + (q + 1) * QUARTER for q in range(QUARTERS_PER_DAY)]
        for order, lines in open_orders:
            progress_order(rng, order, lines, day, rng.choice(ends))
        fresh = [new_order(rng, day, rng.choice(ends), lead_times, costs) for _ in range(count)]
        orders += fresh
        open_orders = [o for o in open_orders + fresh if o[0][5] in ("OPEN", "PARTIAL")]
    headers, lines = order_rows(rng, orders)
    copy_rows(cur, "purchase_orders", headers)
    copy_rows(cur, "purchase_order_lines", lines)


def batch_size(scale):
    # Opening stock and transfer pairs bring the total up to about 2,000,000 at scale 1.
    return max(2, round(1_900_000 * scale / (DAYS * QUARTERS_PER_DAY)))


def orders_per_day(scale):
    total = round(30_000 * scale)
    return [total * (d + 1) // DAYS - total * d // DAYS for d in range(DAYS)]


def add_batches(cur, scale, quarters, with_orders):
    if not cur.execute("SELECT to_regclass('stock_movements') IS NOT NULL").fetchone()[0]:
        raise SystemExit("pos_db is empty. Run --seed-all first.")
    now = cur.execute("SELECT max(updated_at) FROM stock_movements").fetchone()[0]
    if now is None:
        raise SystemExit("pos_db is empty. Run --seed-all first.")
    rng = random.Random(f"{SEED}:{now.astimezone(timezone.utc).isoformat()}")
    stock = {(s, p): q for s, p, q in cur.execute(
        "SELECT store_id::text, product_id::text,"
        " coalesce(sum(CASE movement_type WHEN 'SALE' THEN -abs(quantity) ELSE quantity END), 0)"
        " FROM stock_movements GROUP BY 1, 2")}

    ends, batch = [], []
    for _ in range(quarters):
        start = next_quarter(now)
        batch += movements(rng, start, batch_size(scale), stock)
        now = start + QUARTER
        ends.append(now)
    copy_rows(cur, f"stock_movements ({MOVEMENT_COLUMNS})", batch)
    print(f"Added {len(batch)} movements, up to {now:%Y-%m-%d %H:%M} Nepal time")
    if with_orders:
        add_order_changes(cur, rng, scale, ends)
        change_details(cur, rng)


def add_order_changes(cur, rng, scale, ends):
    day = ends[-1].astimezone(NEPAL).date()
    changed = 0
    unfinished = cur.execute(
        "SELECT DISTINCT ON (po_id) po_id, supplier_id, store_id, order_date, expected_date, status, updated_at"
        " FROM purchase_orders WHERE po_id IS NOT NULL AND status IN ('OPEN', 'PARTIAL') AND expected_date <= %s ORDER BY po_id", (day,)).fetchall()
    for order in map(list, unfinished):
        lines = [list(line) for line in cur.execute(
            "SELECT po_id, line_no, product_id, qty_ordered, qty_received, unit_cost FROM purchase_order_lines"
            " WHERE po_id = %s AND qty_ordered IS NOT NULL ORDER BY line_no", (order[0],))]
        if progress_order(rng, order, lines, day, rng.choice(ends)):
            changed += 1
            cur.execute("UPDATE purchase_orders SET status = %s, updated_at = %s WHERE po_id = %s",
                        (order[5], order[6], order[0]))
            cur.executemany("UPDATE purchase_order_lines SET qty_received = %s WHERE po_id = %s AND line_no = %s",
                            [(line[4], line[0], line[1]) for line in lines])

    lead_times = dict(cur.execute("SELECT supplier_id::text, lead_time_days FROM suppliers"
                                  " WHERE supplier_id IS NOT NULL").fetchall())
    count, costs = max(1, round(30_000 * scale / DAYS)), unit_costs()
    fresh = [new_order(rng, day, rng.choice(ends), lead_times, costs) for _ in range(count)]
    headers, lines = order_rows(rng, fresh)
    copy_rows(cur, "purchase_orders", headers)
    copy_rows(cur, "purchase_order_lines", lines)
    print(f"Added {len(headers)} purchase orders and {len(lines)} lines, changed the status of {changed}")


def change_details(cur, rng):
    """Defect 3: one store, one supplier and five products change. These tables have no updated_at to show it."""
    cur.execute("UPDATE stores SET format = format || ' (new)' WHERE store_id = %s", (rng.choice(STORE_IDS),))
    cur.execute("UPDATE suppliers SET lead_time_days = lead_time_days + 1 WHERE supplier_id = %s",
                (rng.choice(SUPPLIER_IDS),))
    for product in rng.sample(PRODUCT_IDS, 5):
        cur.execute("UPDATE products SET reorder_level = reorder_level + 5 WHERE product_id = %s", (product,))
    print("Changed 1 store, 1 supplier and 5 products")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--seed-all", action="store_true")
    mode.add_argument("--minutes", type=int)
    mode.add_argument("--day", action="store_true")
    parser.add_argument("--reset", action="store_true", help="with --seed-all: delete existing pos_db data first")
    args = parser.parse_args()
    if args.minutes is not None and (args.minutes <= 0 or args.minutes % 15):
        parser.error("--minutes must be a multiple of 15")
    scale = float(os.environ.get("SCALE") or 0.1)
    if not 0 < scale <= 1:
        parser.error("SCALE must be above 0 and at most 1")

    import psycopg  # here so the tests run without a database driver

    with psycopg.connect(host=os.environ.get("PG_HOST", "postgres"), dbname="pos_db",
                         user=os.environ["PG_USER"], password=os.environ["PG_PASSWORD"]) as conn:
        cur = conn.cursor()
        if args.seed_all:
            seed_all(cur, scale, args.reset)
            for table in ("stores", "suppliers", "products", "stock_movements", "purchase_orders", "purchase_order_lines"):
                print(f"{table:22}{cur.execute(f'SELECT count(*) FROM {table}').fetchone()[0]:>10,}")
        else:
            add_batches(cur, scale, QUARTERS_PER_DAY if args.day else args.minutes // 15, args.day)


if __name__ == "__main__":
    main()
