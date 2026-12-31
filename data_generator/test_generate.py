import random
from collections import Counter
from datetime import date, datetime, timedelta

from generate import (CATALOG, CLOSES, NEPAL, OPENS, PRODUCT_COUNT, QUARTER, SUPPLIER_COUNT, movements, new_order,
                      next_quarter, products, progress_order, suppliers)

START = datetime(2026, 1, 1, 7, tzinfo=NEPAL)


def batch(count=20_000):
    stock = {}
    return movements(random.Random(1), START, count, stock, 1), stock


def test_same_seed_gives_same_rows():
    assert batch() == batch()


def test_batch_ends_on_the_quarter_and_never_sells_missing_stock():
    rows, stock = batch()
    assert max(r[6] for r in rows) == START + QUARTER
    assert min(r[6] for r in rows) > START
    assert min(stock.values()) >= 0


def test_catalog_gives_the_right_number_of_unique_names():
    supplier_rows, product_rows = suppliers(random.Random(1)), products(random.Random(1))
    assert len({r[1] for r in supplier_rows}) == len(supplier_rows) == SUPPLIER_COUNT
    assert len({r[1] for r in product_rows}) == len(product_rows) == PRODUCT_COUNT
    assert {r[2] for r in product_rows} == set(CATALOG["categories"])
    assert {r[3] for r in product_rows} == set(CATALOG["brands"])


def test_every_movement_defect_is_planted():
    rows, _ = batch()
    assert max(Counter(r[0] for r in rows).values()) == 2
    assert any(r[5] < START for r in rows)
    assert any(r[3] == "SALE" and r[4] > 0 for r in rows)
    assert any(r[2] > 2000 for r in rows)


def test_next_quarter_skips_closed_hours():
    assert next_quarter(datetime(2026, 1, 1, 12, 15, tzinfo=NEPAL)).hour == 12
    after_close = next_quarter(datetime.combine(date(2026, 1, 1), CLOSES, NEPAL))
    assert after_close == datetime.combine(date(2026, 1, 2), OPENS, NEPAL)


def test_order_moves_forward_only_once_due():
    rng, day = random.Random(1), date(2026, 1, 1)
    order, lines = new_order(rng, 1, day, START, {1: 5}, {p: 10.0 for p in range(1, 20)})
    assert not progress_order(rng, order, lines, day, START)
    later = START + timedelta(days=5)
    assert progress_order(rng, order, lines, day + timedelta(days=5), later)
    assert order[5] != "OPEN" and order[6] == later
