#!/usr/bin/env python3
"""Two kinds of silent drift, both found on 27 Dec, both invisible to the
other checks because the data was valid and only the site was wrong.

1. SHELF SLUGS.  data/category-tree.json and the folders under deals/ disagreed
   on 182 of 636 slugs: the tree wrote `models-and-kits`, the builder wrote
   `deals/collectibles-art/models-kits/`. Anything that took a slug from the
   tree pointed at a folder that does not exist, which is how 314 product cards
   got a data-sub naming a shelf nobody can open. The same ampersand has now
   been got wrong in BOTH directions on three separate nights, so it is checked
   here rather than remembered.

2. LOAD-MORE TAILS.  deals/<dept>/more/more.json says how many pages
   js/shelf-more.js will fetch. The builder only cleaned up the page files when
   a shelf's overflow fell to zero, so a shelf that shrank from 7 pages to 6
   left page-7.json behind: 14 such files held 224 cards, 44 of them pointing
   at deal pages that no longer exist. Nobody saw them, because the loader
   stops at `pages` -- but the obvious "fix" of raising the count to match the
   files would have published those 44 as clickable 404s.

Both checks read the folders on disk, never a slug rebuilt from a name.
Rebuilding the slug from the name IS the bug.
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

bad = []


def shelf_slugs_on_disk():
    out = {}
    for dept in sorted((ROOT / "deals").iterdir()):
        if dept.is_dir():
            out[dept.name] = {p.name for p in dept.iterdir()
                              if p.is_dir() and (p / "index.html").exists()}
    return out


def check_data_sub(disk):
    """Every data-sub on a department page must name a real folder."""
    n = 0
    for f in sorted((ROOT / "deals").glob("*/index.html")):
        dept = f.parent.name
        have = disk.get(dept, set())
        for m in re.finditer(r'data-sub="([a-z0-9-]+)"', f.read_text(encoding="utf-8")):
            n += 1
            if m.group(1) not in have:
                bad.append("deals/%s/index.html: data-sub=\"%s\" has no folder "
                           "deals/%s/%s/" % (dept, m.group(1), dept, m.group(1)))
    return n


def check_ptype_shelf(disk):
    """Every shelf in data/ptype-shelf.json must be a real folder."""
    f = ROOT / "data" / "ptype-shelf.json"
    if not f.exists():
        return 0
    m = json.loads(f.read_text(encoding="utf-8")).get("shelf_of", {})
    for ptype, target in sorted(m.items()):
        parts = target.split("/")
        if len(parts) != 2 or parts[1] not in disk.get(parts[0], set()):
            bad.append("data/ptype-shelf.json: %s -> %s, which is not a built "
                       "shelf" % (ptype, target))
    return len(m)


def check_more_pages():
    """No page-N.json beyond what more.json promises."""
    n = 0
    # Both levels: departments have a more/ dir and so do individual shelves
    # (deals/health/vitamins-supplements/more/ among them). The first version
    # of this check globbed only the department level and would have missed
    # eight of the stale files the 27 Dec cleanup deleted.
    indexes = sorted((ROOT / "deals").glob("*/more/more.json")) + \
              sorted((ROOT / "deals").glob("*/*/more/more.json"))
    for mj in indexes:
        d = mj.parent
        try:
            pages = int(json.loads(mj.read_text(encoding="utf-8")).get("pages") or 0)
        except (ValueError, json.JSONDecodeError):
            bad.append("%s is not readable" % mj.relative_to(ROOT))
            continue
        n += 1
        for pf in sorted(d.glob("page-*.json")):
            try:
                idx = int(pf.stem.split("-")[1])
            except (ValueError, IndexError):
                continue
            if idx > pages:
                bad.append("%s is never fetched: more.json promises %d pages. "
                           "Delete it -- do NOT raise the count."
                           % (pf.relative_to(ROOT), pages))
            elif idx < 1:
                bad.append("%s is not a page number" % pf.relative_to(ROOT))
        for want in range(1, pages + 1):
            if not (d / ("page-%d.json" % want)).exists():
                bad.append("%s/page-%d.json is promised by more.json and missing"
                           % (d.relative_to(ROOT), want))
    return n


def main():
    disk = shelf_slugs_on_disk()
    shelves = sum(len(v) for v in disk.values())
    subs = check_data_sub(disk)
    types = check_ptype_shelf(disk)
    mores = check_more_pages()

    print("  %d shelf folders on disk across %d departments" % (shelves, len(disk)))
    print("  %d data-sub attributes, %d ptype mappings, %d load-more indexes"
          % (subs, types, mores))

    if bad:
        print("  ! %d problem(s):" % len(bad))
        for b in bad[:25]:
            print("  !   %s" % b)
        if len(bad) > 25:
            print("  !   ... and %d more" % (len(bad) - 25))
        return 1
    print("  every shelf reference resolves to a folder that exists, and every "
          "load-more page is one the loader will ask for")
    return 0


if __name__ == "__main__":
    sys.exit(main())
