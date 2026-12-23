#!/usr/bin/env python3
"""
Refuse a catalogue build that has quietly dropped a store.

Why this exists
---------------
23 Dec 2026, 23:48. A **Geekbuying** refresh deleted **157 Diecast** deal
pages. Not a bug in Geekbuying's importer -- the design. Every store's
refresh runs the SAME full rebuild, and build-deal-pages.py removes the page
of any product no longer in data/catalog.json ("stale pages must not outlive
their product"). So whichever store refreshes last decides what the whole
site contains.

That is safe only while every OTHER store's feed file is still on disk and
still complete. build-catalog.py already refuses a file that is present but
broken, and refuses a catalogue 30% smaller than the last good one. Neither
covers the case that actually bites:

  * a feed file that is simply ABSENT is reported "(absent)" and skipped,
  * and one small store vanishing never moves the total by 30%.

Corel has 20 products. Corel could disappear completely, every Corel deal
page would be deleted, every shelf card pointing at one would break, and the
global shrink guard would not move. MJ's words: "every store every plugin we
add it shouldn't be taken away from the other one".

What this does
--------------
Remembers how many live products each store had at the last good build, in
data/store-counts.json. Before any page is deleted, it compares today with
that record and REFUSES the build if a store has collapsed.

It is deliberately asymmetric:

  * a store GROWING is never an error,
  * a store that was never recorded is never an error (new stores are fine),
  * a store below MIN_TRACKED products is not guarded -- it is too small for
    a percentage to mean anything, so only total disappearance counts.

Run it straight after build-catalog.py and before anything deletes a page.
It needs no network.

Exit 1 refuses the build. Exit 0 updates the record.
"""

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CATALOG = ROOT / "data" / "catalog.json"
RECORD = ROOT / "data" / "store-counts.json"

# A store holding fewer than this is judged only on "did it vanish entirely",
# because losing 2 of 3 products is noise, not a collapse.
MIN_TRACKED = 10

# How much of its remembered size a store may lose before this refuses.
# 0.60 means: keeping 40% or more is fine, losing more than 60% is not.
MAX_LOSS = 0.60


def load_catalog():
    if not CATALOG.exists():
        print("::error::data/catalog.json does not exist -- nothing to check")
        return None
    try:
        doc = json.loads(CATALOG.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        print("::error::data/catalog.json will not parse: %s" % e)
        return None
    items = doc if isinstance(doc, list) else (
        doc.get("products") or doc.get("items") or [])
    return [i for i in items if isinstance(i, dict)]


def counts(items):
    out = {}
    for i in items:
        s = (i.get("store") or "").strip()
        if s:
            out[s] = out.get(s, 0) + 1
    return out


def main():
    items = load_catalog()
    if items is None:
        return 1

    today = counts(items)
    print("catalogue holds %d products across %d stores" % (len(items), len(today)))

    if not RECORD.exists():
        RECORD.write_text(json.dumps({"stores": today}, indent=2, sort_keys=True),
                          encoding="utf-8")
        print("  no record yet -- wrote the first one, nothing to compare")
        return 0

    try:
        before = json.loads(RECORD.read_text(encoding="utf-8")).get("stores", {})
    except (json.JSONDecodeError, OSError):
        print("  record unreadable -- rewriting it, nothing to compare")
        RECORD.write_text(json.dumps({"stores": today}, indent=2, sort_keys=True),
                          encoding="utf-8")
        return 0

    gone, collapsed = [], []
    for store, was in sorted(before.items()):
        now = today.get(store, 0)
        if was >= 1 and now == 0:
            gone.append((store, was))
        elif was >= MIN_TRACKED and now < was * (1 - MAX_LOSS):
            collapsed.append((store, was, now))

    if gone or collapsed:
        print()
        print("::error::a store has dropped out of the catalogue. Refusing to")
        print("::error::rebuild, because the next step deletes the deal page of")
        print("::error::every product that is no longer here -- that is how one")
        print("::error::store's refresh wipes another store off the site.")
        print()
        for store, was in gone:
            print("  GONE       %-28s %d -> 0" % (store, was))
        for store, was, now in collapsed:
            print("  COLLAPSED  %-28s %d -> %d  (lost %.0f%%)"
                  % (store, was, now, 100 * (was - now) / was))
        print()
        print("  Check that store's feed file was written by its importer.")
        print("  An ABSENT feed file is reported '(absent)' by build-catalog.py")
        print("  and skipped, which is exactly what this catches.")
        print("  If the store is genuinely retired, remove it from")
        print("  data/store-counts.json and run again.")
        return 1

    grew = [(s, before.get(s, 0), n) for s, n in today.items()
            if s not in before or n > before.get(s, 0)]
    print("  every remembered store is still here")
    if grew:
        print("  %d store(s) grew or are new:" % len(grew))
        for s, b, n in sorted(grew, key=lambda x: -(x[2] - x[1]))[:6]:
            print("    %-28s %d -> %d" % (s, b, n))

    RECORD.write_text(json.dumps({"stores": today}, indent=2, sort_keys=True),
                      encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
