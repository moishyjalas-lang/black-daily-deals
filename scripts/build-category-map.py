#!/usr/bin/env python3
"""The mapping table: a store's own category -> our node.

Adding a store should mean adding rows here and nothing else. That only works
if the rows are real, so every row in the file this writes comes from a
merchant category name we have actually seen in a live feed. Nothing is
invented, and a store whose importer does not sort by category path says so
rather than being filled with plausible-looking rows.

WHAT EACH SOURCE ACTUALLY GIVES US, read from the importers on 8 Dec:

  Rakuten    real category strings per merchant, straight out of the feed's
             advertiser-category column. These are the rows worth having:
             "Undersink RO System", "Replacement for G3P800", "Fragrance".
  CJ         no usable category path. import-cj.py sorts on the product TITLE
             with regular expressions, because the CJ feeds we carry put
             nothing dependable in their category column. So there are no
             store paths to record, and pretending otherwise would fill this
             file with rows that match nothing.
  Banggood   the direct API returns a category id per product; the importer
             caps per category rather than naming them. Recorded as pending.
  eBay       listings are hand-picked today, so a listing's eBay category is
             chosen by a person, not mapped. Pending the Browse API.
  Amazon     no product data at all until the 10-sales gate opens.

The honest shape of this file today is: Rakuten real and complete, everyone
else named with the reason their rows are missing. That is more useful than a
full-looking table that quietly does nothing.
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import category_tree  # noqa: E402

OUT = ROOT / "data" / "category-map.json"

# Which of our nodes each Rakuten merchant map points at. The merchant maps in
# import-rakuten.py are keyed by the feed's own category names and give
# (department, subcategory) pairs, which is exactly a mapping table already --
# this reads them rather than restating them, so the two cannot drift apart.
RAKUTEN_MERCHANTS = [
    ("53552", "Anker SOLIX", "ANKER_CATEGORY"),
    ("216", "FragranceNet.com", "FRAGRANCENET_CATEGORY"),
    ("49434", "Verb Products", "VERB_CATEGORY"),
    ("53950", "Waterdrop", "WATERDROP_CATEGORY"),
]

PENDING = [
    ("CJ Affiliate", "sorted on product title, not category path -- the feeds "
                     "we carry do not populate a dependable category column"),
    ("Banggood", "direct API returns a category id; the importer caps per "
                 "category rather than naming them"),
    ("eBay", "listings are hand-picked today; mapping starts when Browse API "
             "access is granted"),
    ("Amazon", "no product data until 10 qualifying sales in 30 days"),
]


def main():
    sys.path.insert(0, str(ROOT / "scripts"))
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "imp_rak", ROOT / "scripts" / "import-rakuten.py")
    rak = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rak)

    depts, subs = category_tree.index()
    rows, unknown = [], []
    for mid, store, attr in RAKUTEN_MERCHANTS:
        cat_map = getattr(rak, attr)
        for store_path, dest in sorted(cat_map.items()):
            if dest is None:
                rows.append({"store": store, "store_id": mid,
                             "store_category": store_path,
                             "node": None, "action": "drop"})
                continue
            d, s = dest
            node = subs.get((d, s))
            if node is None:
                unknown.append("%s: %s -> %s / %s" % (store, store_path, d, s))
                continue
            rows.append({"store": store, "store_id": mid,
                         "store_category": store_path,
                         "node": node["id"], "action": "map"})

    if unknown:
        print("These merchant maps point at shelves the tree does not have:")
        for u in unknown:
            print("   " + u)
        return 1

    OUT.write_text(json.dumps({
        "note": "A store's own category -> our node id. Rows come from real "
                "feed category names, never invented. Add a store by adding "
                "rows; no code changes.",
        "rows": rows,
        "pending": [{"store": s, "why": w} for s, w in PENDING],
    }, indent=1), encoding="utf-8")

    mapped = sum(1 for r in rows if r["action"] == "map")
    print("category map: %d rows (%d map, %d drop) across %d stores"
          % (len(rows), mapped, len(rows) - mapped,
             len({r["store"] for r in rows})))
    print("  %d stores pending, each with its reason" % len(PENDING))
    print("  -> %s" % OUT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
