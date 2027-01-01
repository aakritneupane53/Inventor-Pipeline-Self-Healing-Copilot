import random
import uuid
from collections import Counter
from datetime import date, datetime, timedelta

from generate import (CATALOG, CLOSES, NEPAL, OPENS, PRODUCT_COUNT, PRODUCT_IDS, QUARTER, STORE_IDS, SUPPLIER_COUNT,
                      SUPPLIER_IDS, movements, new_id, new_order, next_quarter, order_rows, products, progress_order,
                      suppliers)

START = datetime(2026, 1, 1, 7, tzinfo=NEPAL)


def batch(count=20_000):
    stock = {}
    return movements(random.Random(1), START, count, stock), stock


def test_same_seed_gives_same_rows():
    assert batch() == batch()


def test_batch_ends_on_the_quarter_and_never_sells_missing_stock():
    rows, stock = batch()
    times = [r[6] for r in rows if r[6]]
    assert max(times) == START + QUARTER and min(times) > START
    assert min(stock.values()) >= 0


def test_catalog_gives_the_right_number_of_unique_names():
    supplier_rows, product_rows = suppliers(random.Random(1)), products(random.Random(1))
    assert len({r[1] for r in supplier_rows}) == len(supplier_rows) == SUPPLIER_COUNT
    assert len({r[1] for r in product_rows}) == len(product_rows) == PRODUCT_COUNT
    assert {r[2] for r in product_rows} == set(CATALOG["categories"])
    assert {r[3] for r in product_rows} == set(CATALOG["brands"])


def test_ids_are_uuid4():
    assert uuid.UUID(new_id(random.Random(1))).version == 4


def test_every_movement_defect_is_planted():
    rows, _ = batch(150_000)  # large, because some defects are rare
    assert max(Counter(r[0] for r in rows if r[0]).values()) == 2  # 1
    assert max(Counter(map(tuple, rows)).values()) == 2  # 1, as an exact copy
    assert all(any(r[column] is None for r in rows) for column in range(7))  # 2
    assert any(r[5] and r[5] < START for r in rows)  # 3
    assert {r[1] for r in rows} - {None, *STORE_IDS}  # 4
    assert {r[2] for r in rows} - {None, *PRODUCT_IDS}  # 5
    assert any(r[3] == "RETURN" for r in rows)  # 7
    assert any(r[3] == "SALE" and r[4] and r[4] > 0 for r in rows)  # 8


def test_every_order_defect_is_planted():
    rng = random.Random(1)
    lead_times, costs = dict.fromkeys(SUPPLIER_IDS, 5), dict.fromkeys(PRODUCT_IDS, 10.0)
    orders = [new_order(rng, date(2026, 1, 1), START, lead_times, costs) for _ in range(20_000)]
    headers, lines = order_rows(rng, orders)
    assert max(Counter(h[0] for h in headers if h[0]).values()) == 2  # 1
    assert max(Counter((l[0], l[1]) for l in lines if l[0] and l[1]).values()) == 2  # 1
    assert any(None in h for h in headers) and any(None in l for l in lines)  # 2
    assert {h[1] for h in headers} - {None, *SUPPLIER_IDS} and {h[2] for h in headers} - {None, *STORE_IDS}  # 4
    assert {l[2] for l in lines} - {None, *PRODUCT_IDS}  # 5
    assert {l[0] for l in lines} - {None} - {h[0] for h in headers}  # 6


def test_next_quarter_skips_closed_hours():
    assert next_quarter(datetime(2026, 1, 1, 12, 15, tzinfo=NEPAL)).hour == 12
    after_close = next_quarter(datetime.combine(date(2026, 1, 1), CLOSES, NEPAL))
    assert after_close == datetime.combine(date(2026, 1, 2), OPENS, NEPAL)


def test_order_moves_forward_only_once_due():
    rng, day = random.Random(1), date(2026, 1, 1)
    order, lines = new_order(rng, day, START, {"s": 5}, {p: 10.0 for p in range(1, 20)})
    assert not progress_order(rng, order, lines, day, START)
    later = START + timedelta(days=5)
    assert progress_order(rng, order, lines, day + timedelta(days=5), later)
    assert order[5] != "OPEN" and order[6] == later
