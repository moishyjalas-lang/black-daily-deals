#!/usr/bin/env python3
"""Back up price_history into the repo, because it is the one thing we cannot rebuild.

WHY THIS TABLE AND NOT THE OTHERS

Almost everything in that database regenerates. Products come from
data/amazon-asins.json and the catalogue files. Live prices come from Amazon
and rebuild themselves within a day. Lose live_prices and you lose a few
hours of API calls, not information.

price_history is different. It is the record of what things HAVE cost, built
up one reading at a time, and nothing can recreate it. It is also what
scripts/build-price-badges.py reads to say "the lowest price we have
recorded" -- so losing it does not just lose data, it makes a claim on the
site unprovable. You would be left starting the record again from today and
telling shoppers about a low point you can no longer demonstrate.

32,397 rows on 23 Dec 2026, going back to the start of the project.

WHY INTO THE REPO

It needs no secrets: the table reads through the same publishable key the
site itself ships, so this runs anywhere with no credentials to leak or
rotate. And git gives versioning and an offsite copy for free -- if the
database is lost, the file is in GitHub; if a bad write corrupts the table,
yesterday's copy is one `git show` away.

WHY IT IS BYTE-STABLE

Rows are sorted and the gzip header's timestamp is zeroed, so a day that
added no readings produces a byte-identical file and git records nothing.
Without that, a daily backup of a mostly-unchanging table would add a new
blob every single day and bloat the repository for no information -- and
would be exactly the churn that killed the Rakuten run on 22 Dec.
"""
import csv
import gzip
import io
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "backups" / "price-history.csv.gz"

BASE = "https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1"
KEY = "sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j"  # read-only, public by design
PAGE = 1000

COLS = ["id", "product_key", "price", "seen_at"]


def fetch_all():
    """Page through the whole table. PostgREST caps a response, so this asks
    for a window at a time and stops when a short page comes back."""
    rows, offset = [], 0
    while True:
        url = ("%s/price_history?select=%s&order=id.asc&limit=%d&offset=%d"
               % (BASE, ",".join(COLS), PAGE, offset))
        req = urllib.request.Request(
            url, headers={"apikey": KEY, "accept": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            batch = json.loads(r.read().decode())
        rows.extend(batch)
        if len(batch) < PAGE:
            return rows
        offset += PAGE
        if offset > 5_000_000:               # a runaway guard, not a limit
            raise RuntimeError("price_history is larger than this script expects")


def main():
    try:
        rows = fetch_all()
    except (urllib.error.URLError, OSError, ValueError) as e:
        print("Could not read price_history:", str(e)[:200])
        print("Nothing written -- the previous backup is left untouched.")
        return 1

    if not rows:
        print("price_history came back empty.")
        print("REFUSING to overwrite the backup with nothing. If the table is")
        print("genuinely empty that is itself the emergency, not this file.")
        return 1

    # Sorted and with no gzip timestamp, so an unchanged table produces an
    # unchanged file and git has nothing to record.
    rows.sort(key=lambda r: (r.get("id") or 0))
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLS, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({c: r.get(c) for c in COLS})
    raw = buf.getvalue().encode("utf-8")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    out = io.BytesIO()
    with gzip.GzipFile(fileobj=out, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(raw)
    blob = out.getvalue()

    if OUT.exists() and OUT.read_bytes() == blob:
        print("price_history backup: %d rows, unchanged since the last run"
              % len(rows))
        return 0

    OUT.write_bytes(blob)
    print("price_history backup: %d rows, %d KB raw -> %d KB gzipped"
          % (len(rows), len(raw) // 1024, len(blob) // 1024))
    print("  ->", OUT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
