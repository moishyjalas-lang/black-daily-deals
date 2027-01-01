#!/usr/bin/env python3
"""Put a long job's work onto the newest main, instead of losing it.

THE FAULT, MEASURED 29 Dec 2026, run 52570970831
------------------------------------------------
The nightly shelf check spent 67 minutes asking Amazon about 32,598 products
and moved 979 of them. While it worked, the top-up published a new
data/amazon-asins.json. The rebase conflicted, publish.sh yielded, and all 979
moves were thrown away in a run that reported success.

It happened to the top-up on 1 Jan 2027, run 53174891472: 2,158 Amazon calls,
689 new products found, every one lost because discovery had published twice.

Yielding is right for a page that any run can rebuild. This file is not one:
each job that writes it holds decisions nobody else has. Four jobs write it
now (top-up, shelf check, coupons, discovery every three hours), so a job that
reads Amazon for an hour or two should expect the file to move underneath it.

WHAT THIS DOES
--------------
A three-way merge by product, which git cannot do because it merges by line:

    this job changed or added the product  -> this job's answer
    this job removed it (retired)          -> removed
    otherwise                              -> whatever main says now

Run it after the long read and before the rebuild. It moves the checkout to
the newest main. If it cannot, it puts the job's own file back and says so, so
the worst case is what happened before this existed.
"""
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
REL = "data/amazon-asins.json"
SEED = ROOT / REL


def order(row):
    # A product can have a department and no shelf yet: see discover-amazon.py.
    return (row.get("category") or "", row.get("subcategory") or "", row["asin"])


def merge(base, mine, latest):
    """Rows of `latest` with this job's own changes (base -> mine) on top."""
    was = {r["asin"]: r for r in base}
    now = {r["asin"]: r for r in mine}
    out = {r["asin"]: r for r in latest}
    for asin, row in now.items():
        if was.get(asin) != row:
            out[asin] = row
    for asin in was:
        if asin not in now:
            out.pop(asin, None)
    return sorted(out.values(), key=order)


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, check=True,
                          capture_output=True, text=True).stdout


def main():
    text = SEED.read_text(encoding="utf-8")
    mine = json.loads(text)
    base = json.loads(git("show", "HEAD:" + REL))
    try:
        git("fetch", "origin", "main")
        git("checkout", "HEAD", "--", REL)
        git("merge", "--ff-only", "FETCH_HEAD")
    except subprocess.CalledProcessError as e:
        SEED.write_text(text, encoding="utf-8")
        print("::warning::could not move to the newest main, carrying on "
              "from the old one: " + (e.stderr or "").strip()[:300])
        return 0
    latest = json.loads(SEED.read_text(encoding="utf-8"))
    rows = merge(base["asins"], mine["asins"], latest["asins"])
    if rows == sorted(latest["asins"], key=order):
        print("this run changed no product; main's file is left as it is")
        return 0
    doc = {**latest, "builtAt": mine.get("builtAt", latest.get("builtAt")),
           "counts": {"asins": len(rows)}, "asins": rows}
    SEED.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    print("merged onto the newest main: %d there, %d after this run's changes"
          % (len(latest["asins"]), len(rows)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
