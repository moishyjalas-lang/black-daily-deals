#!/usr/bin/env python3
"""
Deal-died alert.

Any deal we have made post pictures for has been posted, or is about to be.
If such a deal then drops out of the catalog, the feed no longer carries it --
it has ended or gone out of stock -- and every post we sent out is now pointing
at a dead page.

This writes data/ended-deals.json. Two things read it:

  * every deal page, which shows an "ended" banner instead of a live price
  * the Posting Hub, which warns on the posted cards that have died

No database and no key: the pictures in assets/post-images are the record of
what we posted.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "data" / "catalog.json"
IMAGES = ROOT / "assets" / "post-images"
OUT = ROOT / "data" / "ended-deals.json"

VARIANTS = ("pinterest", "instagram", "x", "shorts")


def posted_ids() -> set[str]:
    ids = set()
    if not IMAGES.exists():
        return ids
    for f in IMAGES.glob("*.png"):
        m = re.match(r"^(.*)-(" + "|".join(VARIANTS) + r")$", f.stem)
        if m:
            ids.add(m.group(1))
    return ids


def main():
    live = {str(i.get("id")) for i in json.loads(CATALOG.read_text())}
    posted = posted_ids()
    dead = sorted(posted - live)

    previous = {}
    if OUT.exists():
        try:
            previous = {d["id"]: d for d in json.loads(OUT.read_text()).get("ended", [])}
        except Exception:
            previous = {}

    now = dt.datetime.now(dt.timezone.utc).isoformat()
    ended = []
    for i in dead:
        # keep the date we first noticed, so "ended 3 days ago" stays true
        ended.append({"id": i, "noticed_at": previous.get(i, {}).get("noticed_at", now)})

    OUT.write_text(json.dumps(
        {"checked_at": now, "posted": len(posted), "ended": ended}, indent=1))
    print(f"posted deals: {len(posted)} | still live: {len(posted & live)} | ended: {len(dead)}")
    for d in ended[:10]:
        print(f"  ended: {d['id']} (first noticed {d['noticed_at'][:10]})")


if __name__ == "__main__":
    main()
