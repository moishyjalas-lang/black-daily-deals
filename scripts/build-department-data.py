#!/usr/bin/env python3
"""Split the catalogue into one file per department.

THE PROBLEM THIS EXISTS FOR

`js/shared.js` loads `data/catalog.json` into the browser on every page that
renders a card. That file is **5.2 MB** at 5,372 products. A shopper on
/deals/appliances/ downloads all 2,322 perfumes to see 43 appliances.

It works today. It stops working at the scale MJ is aiming for: Walmart,
Amazon, Target and Costco together are tens of thousands of products, and at
20,000 that file is around 20 MB. On a phone that is not a slow page, it is a
broken one.

This is the only item on the pre-Walmart list that can break the site, which is
why it goes first.

WHAT THIS DOES, AND WHAT IT DELIBERATELY DOES NOT DO

It writes `data/by-dept/<slug>.json`, one per department, with the SAME record
shape as catalog.json -- not a slimmed one. Identical records mean a page that
switches to these files cannot discover a missing field at runtime, and the
diff that switches the loader stays one line instead of an audit of every
template. Slimming the records is a separate, later change that can be measured
on its own.

**Nothing reads these files yet.** They are generated and committed so the
switch in js/shared.js is a small, reversible change made with someone
watching, rather than a big one made in a hurry. Writing them costs a few
hundred KB in the repo and nothing at all on the site.

An index is written alongside so a reader can see what exists without a
directory listing, which a static host does not give.
"""
import json
import pathlib
import shutil
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "catalog.json"
OUT = ROOT / "data" / "by-dept"


def main() -> int:
    if not SRC.exists():
        print("no data/catalog.json; nothing to split")
        return 0

    rows = json.loads(SRC.read_text(encoding="utf-8"))
    if isinstance(rows, dict):
        rows = rows.get("products") or rows.get("items") or []
    if not rows:
        # Same rule as every other builder here: never replace good files with
        # the output of an empty read.
        print("catalog.json held no products; leaving data/by-dept untouched")
        return 0

    buckets = {}
    for p in rows:
        slug = (p.get("category") or "").strip() or "unsorted"
        buckets.setdefault(slug, []).append(p)

    # Rebuild the directory from scratch so a department that loses its last
    # product does not leave a stale file behind claiming it still has stock.
    # Exactly the failure the Pinterest feeds had on 18 Dec.
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    index, total_bytes = {}, 0
    for slug, items in sorted(buckets.items()):
        path = OUT / f"{slug}.json"
        text = json.dumps(items, separators=(",", ":"), sort_keys=True)
        path.write_text(text, encoding="utf-8")
        index[slug] = {"products": len(items), "bytes": len(text.encode())}
        total_bytes += len(text.encode())

    (OUT / "index.json").write_text(json.dumps({
        "note": "One file per department, same record shape as catalog.json. "
                "Written by scripts/build-department-data.py. Nothing reads "
                "these yet -- see the file's header before switching "
                "js/shared.js over to them.",
        "builtAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "data/catalog.json",
        "departments": index,
    }, indent=1, sort_keys=True) + "\n", encoding="utf-8")

    whole = len(SRC.read_bytes())
    biggest = max(index.items(), key=lambda kv: kv[1]["bytes"])
    print(f"{len(index)} department files, {total_bytes/1e6:.2f} MB in total")
    print(f"  whole catalogue today:        {whole/1e6:.2f} MB per page load")
    print(f"  biggest single department:    {biggest[1]['bytes']/1e6:.2f} MB "
          f"({biggest[0]}, {biggest[1]['products']} products)")
    print(f"  a typical department page:    "
          f"{sorted(v['bytes'] for v in index.values())[len(index)//2]/1e3:.0f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
