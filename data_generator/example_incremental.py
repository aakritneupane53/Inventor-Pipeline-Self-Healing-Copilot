"""WRONG ON PURPOSE (planted defect 6). Do not copy this into jobs/.

It runs without errors, but it saves the clock time as its bookmark instead of the newest
updated_at it really read. Rows that arrive later with an older updated_at are never loaded.
"""
import os
from datetime import datetime, timezone
from pathlib import Path

import psycopg

BOOKMARK = Path("/tmp/example_bookmark.txt")

since = BOOKMARK.read_text() if BOOKMARK.exists() else "1970-01-01T00:00:00+00:00"
with psycopg.connect(host="postgres", dbname="pos_db",
                     user=os.environ["PG_USER"], password=os.environ["PG_PASSWORD"]) as conn:
    count = conn.execute("SELECT count(*) FROM stock_movements WHERE updated_at > %s", (since,)).fetchone()[0]

BOOKMARK.write_text(datetime.now(timezone.utc).isoformat())  # the defect
print(f"Loaded {count} movements changed since {since}")
