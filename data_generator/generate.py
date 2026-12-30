"""Fill pos_db with Kailash Mart data, then add new batches to it.

  python data_generator/generate.py --seed-all           first load: 12 months of data
  python data_generator/generate.py --minutes 15         one 15-minute batch of movements
  python data_generator/generate.py --day                one full trading day, plus purchase order changes

The random seed is fixed, so the same commands always give the same data.
Planted defects are listed in docs/planted_defects.md.
"""
import argparse
import itertools
import os
import random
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

STORES = [
    ("Kailash Mart Baneshwor", "Kathmandu", "Supermarket"), ("Kailash Mart Chabahil", "Kathmandu", "Supermarket"),
    ("Kailash Mart Kalanki", "Kathmandu", "Express"), ("Kailash Mart Balaju", "Kathmandu", "Express"),
    ("Kailash Mart Budhanilkantha", "Kathmandu", "Hypermarket"), ("Kailash Mart Jawalakhel", "Lalitpur", "Supermarket"),
    ("Kailash Mart Satdobato", "Lalitpur", "Express"), ("Kailash Mart Imadol", "Lalitpur", "Supermarket"),
    ("Kailash Mart Suryabinayak", "Bhaktapur", "Supermarket"), ("Kailash Mart Thimi", "Bhaktapur", "Express"),
    ("Kailash Mart Lakeside", "Pokhara", "Hypermarket"), ("Kailash Mart Mahendrapul", "Pokhara", "Supermarket"),
]
ITEMS = {
    "Staples": ["Basmati Rice", "Wheat Flour", "Red Lentils", "Mustard Oil", "Sugar"],
    "Snacks": ["Instant Noodles", "Potato Chips", "Biscuits", "Beaten Rice", "Peanuts"],
    "Beverages": ["Tea Leaves", "Instant Coffee", "Mango Juice", "Drinking Water", "Cola"],
    "Dairy": ["Milk", "Yoghurt", "Butter", "Paneer", "Ghee"],
    "Spices": ["Turmeric", "Cumin", "Chilli Powder", "Coriander", "Garam Masala"],
    "Personal Care": ["Bath Soap", "Shampoo", "Toothpaste", "Hair Oil", "Hand Wash"],
    "Cleaning": ["Detergent", "Dish Soap", "Floor Cleaner", "Bleach", "Scrub Pads"],
    "Household": ["Candles", "Light Bulbs", "Matches", "Paper Towels", "Storage Box"],
}
BRANDS = ["Himal", "Annapurna", "Sagar", "Everfresh", "Gorkha", "Lumbini", "Mithila", "Koshi", "Terai", "Yeti"]
SIZES = ["Mini", "Small", "Medium", "Large", "Family"]


def suppliers(rng):
    return [(i, f"Supplier {i:02d} Traders", rng.randint(2, 14)) for i in range(1, SUPPLIER_COUNT + 1)]


def products(rng):
    combos = itertools.product(((c, item) for c, items in ITEMS.items() for item in items), BRANDS, SIZES)
    return [
        (i, f"{brand} {item} {size}", category, brand, rng.randint(1, SUPPLIER_COUNT), rng.randint(10, 60))
        for i, ((category, item), brand, size) in enumerate(combos, 1)
    ]


def next_quarter(now):
    """Start of the next 15 minutes in which stores are open."""
    local = now.astimezone(NEPAL)
    if local.time() >= CLOSES:
        local += timedelta(days=1)
    elif local.time() >= OPENS:
        return local
    return datetime.combine(local.date(), OPENS, NEPAL)


def movements(rng, start, count, stock, next_id):
    """One 15-minute batch. `stock` holds the true stock, so nothing is sold that is not there."""
    rows = []
    # The last event sits exactly on the end, so MAX(updated_at) tells the next run where to continue.
    seconds = sorted(rng.randint(1, 900) for _ in range(count - 1)) + [900]
    for second in seconds:
        ts = start + timedelta(seconds=second)
        store, product = rng.randint(1, len(STORES)), rng.randint(1, PRODUCT_COUNT)
        on_hand = stock.get((store, product), 0)
        kind = rng.choices(["SALE", "RECEIPT", "TRANSFER_OUT", "WRITE_OFF"], [82, 10, 4, 4])[0]
        quantity = {"SALE": rng.randint(1, 6), "RECEIPT": rng.randint(20, 60),
                    "TRANSFER_OUT": rng.randint(5, 15), "WRITE_OFF": rng.randint(1, 4)}[kind]
        if kind != "RECEIPT" and on_hand < quantity:
            kind, quantity = "RECEIPT", rng.randint(20, 60)
        signed = quantity if kind == "RECEIPT" else -quantity
        stock[store, product] = on_hand + signed
        row = [next_id + len(rows), store, product, kind, signed, ts, ts]
        rows.append(row)
        if kind == "TRANSFER_OUT":
            other = rng.choice([s for s in range(1, len(STORES) + 1) if s != store])
            stock[other, product] = stock.get((other, product), 0) + quantity
            rows.append([next_id + len(rows), other, product, "TRANSFER_IN", quantity, ts, ts])
        elif kind == "SALE":
            plant_defect(rng, row, rows, start + QUARTER)
    # A resent row repeats an earlier movement_id, which leaves a harmless gap in the numbering.
    return rows


def plant_defect(rng, row, rows, end):
    """Damage about 2% of sales. Each sale gets at most one defect."""
    roll = rng.random()
    if roll < 0.005:  # defect 1: the till sends the same movement again
        rows.append(row[:6] + [min(row[6] + timedelta(seconds=rng.randint(5, 300)), end)])
    elif roll < 0.015:  # defect 2: the sale happened days ago but only arrives now
        row[5] -= timedelta(days=rng.randint(1, 3))
    elif roll < 0.018:  # defect 3: the sale has a positive quantity
        row[4] = -row[4]
    elif roll < 0.020:  # defect 5: the product is not in the products table
        row[2] = PRODUCT_COUNT + rng.randint(1, 5)


def new_order(rng, po_id, day, ts, lead_times, costs):
    supplier = rng.choice(sorted(lead_times))
    order = [po_id, supplier, rng.randint(1, len(STORES)), day, day + timedelta(days=lead_times[supplier]), "OPEN", ts]
    lines = [[po_id, n, p, rng.randint(1, 20) * 12, 0, costs[p]]
             for n, p in enumerate(rng.sample(sorted(costs), rng.randint(4, 13)), 1)]
    return order, lines


def progress_order(rng, order, lines, day, ts):
    """Move one unfinished order forward. Defect 4: only the header's updated_at shows it, lines have none."""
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
    return {p: round(rng.uniform(20, 900), 2) for p in range(1, PRODUCT_COUNT + 1)}


def seed_all(cur, scale, reset):
    cur.execute((Path(__file__).parent / "schema.sql").read_text())
    if cur.execute("SELECT EXISTS (SELECT FROM stores)").fetchone()[0]:
        if not reset:
            raise SystemExit("pos_db already has data. Add --reset to delete it and start again.")
        cur.execute("TRUNCATE stores, suppliers, products, stock_movements, purchase_orders, purchase_order_lines")

    rng = random.Random(SEED)
    supplier_rows = suppliers(rng)
    copy_rows(cur, "stores", [(i, *s) for i, s in enumerate(STORES, 1)])
    copy_rows(cur, "suppliers", supplier_rows)
    copy_rows(cur, "products", products(rng))

    first_open = datetime.combine(FIRST_DAY, OPENS, NEPAL)
    days = [FIRST_DAY + timedelta(days=d) for d in range(DAYS)]
    stock, next_id = {}, 1
    with cur.copy(f"COPY stock_movements ({MOVEMENT_COLUMNS}) FROM STDIN") as copy:
        for store, product in itertools.product(range(1, len(STORES) + 1), range(1, PRODUCT_COUNT + 1)):
            stock[store, product] = rng.randint(40, 120)
            copy.write_row((next_id, store, product, "RECEIPT", stock[store, product], first_open, first_open))
            next_id += 1
        for day in days:
            for q in range(QUARTERS_PER_DAY):
                start = datetime.combine(day, OPENS, NEPAL) + q * QUARTER
                rows = movements(rng, start, batch_size(scale), stock, next_id)
                next_id += len(rows)
                for row in rows:
                    copy.write_row(row)

    lead_times, costs = {s[0]: s[2] for s in supplier_rows}, unit_costs()
    orders, open_orders = [], []
    for day, count in zip(days, orders_per_day(scale)):
        ends = [datetime.combine(day, OPENS, NEPAL) + (q + 1) * QUARTER for q in range(QUARTERS_PER_DAY)]
        for order, lines in open_orders:
            progress_order(rng, order, lines, day, rng.choice(ends))
        fresh = [new_order(rng, len(orders) + i, day, rng.choice(ends), lead_times, costs) for i in range(1, count + 1)]
        orders += fresh
        open_orders = [o for o in open_orders + fresh if o[0][5] in ("OPEN", "PARTIAL")]
    copy_rows(cur, "purchase_orders", (order for order, _ in orders))
    copy_rows(cur, "purchase_order_lines", (line for _, lines in orders for line in lines))


def batch_size(scale):
    # Opening stock and transfer pairs bring the total up to about 2,000,000 at scale 1.
    return max(2, round(1_900_000 * scale / (DAYS * QUARTERS_PER_DAY)))


def orders_per_day(scale):
    total = round(30_000 * scale)
    return [total * (d + 1) // DAYS - total * d // DAYS for d in range(DAYS)]


def add_batches(cur, scale, quarters, with_orders):
    if not cur.execute("SELECT to_regclass('stock_movements') IS NOT NULL").fetchone()[0]:
        raise SystemExit("pos_db is empty. Run --seed-all first.")
    now, next_id = cur.execute("SELECT max(updated_at), max(movement_id) + 1 FROM stock_movements").fetchone()
    if now is None:
        raise SystemExit("pos_db is empty. Run --seed-all first.")
    rng = random.Random(f"{SEED}:{now.astimezone(timezone.utc).isoformat()}")
    stock = {(s, p): q for s, p, q in cur.execute(
        "SELECT store_id, product_id, sum(CASE movement_type WHEN 'SALE' THEN -abs(quantity) ELSE quantity END)"
        " FROM stock_movements GROUP BY 1, 2")}

    ends, batch = [], []
    for _ in range(quarters):
        start = next_quarter(now)
        rows = movements(rng, start, batch_size(scale), stock, next_id)
        next_id += len(rows)
        batch += rows
        now = start + QUARTER
        ends.append(now)
    copy_rows(cur, f"stock_movements ({MOVEMENT_COLUMNS})", batch)
    print(f"Added {len(batch)} movements, up to {now:%Y-%m-%d %H:%M} Nepal time")
    if with_orders:
        add_order_changes(cur, rng, scale, ends)


def add_order_changes(cur, rng, scale, ends):
    day = ends[-1].astimezone(NEPAL).date()
    changed = 0
    unfinished = cur.execute(
        "SELECT po_id, supplier_id, store_id, order_date, expected_date, status, updated_at FROM purchase_orders"
        " WHERE status IN ('OPEN', 'PARTIAL') AND expected_date <= %s ORDER BY po_id", (day,)).fetchall()
    for order in map(list, unfinished):
        lines = [list(line) for line in cur.execute(
            "SELECT po_id, line_no, product_id, qty_ordered, qty_received, unit_cost FROM purchase_order_lines"
            " WHERE po_id = %s ORDER BY line_no", (order[0],))]
        if progress_order(rng, order, lines, day, rng.choice(ends)):
            changed += 1
            cur.execute("UPDATE purchase_orders SET status = %s, updated_at = %s WHERE po_id = %s",
                        (order[5], order[6], order[0]))
            cur.executemany("UPDATE purchase_order_lines SET qty_received = %s WHERE po_id = %s AND line_no = %s",
                            [(line[4], line[0], line[1]) for line in lines])

    lead_times = dict(cur.execute("SELECT supplier_id, lead_time_days FROM suppliers").fetchall())
    first_id = cur.execute("SELECT max(po_id) + 1 FROM purchase_orders").fetchone()[0]
    count, costs = max(1, round(30_000 * scale / DAYS)), unit_costs()
    fresh = [new_order(rng, first_id + i, day, rng.choice(ends), lead_times, costs) for i in range(count)]
    copy_rows(cur, "purchase_orders", (order for order, _ in fresh))
    copy_rows(cur, "purchase_order_lines", (line for _, lines in fresh for line in lines))
    print(f"Added {count} purchase orders, changed the status of {changed}")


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
