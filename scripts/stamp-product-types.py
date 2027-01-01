#!/usr/bin/env python3
"""File every product under its product type, once, in the database.

WHY (31 Dec 2026)

Type pages showed Amazon stock from data/amazon-types.json: a committed list
of ASINs per type, rebuilt from TODAY'S discounts. Every price move changed
the file, every changed file changed the type pages, and the pages were stale
the moment prices moved again. The gate kept catching pages "rebuilt and not
committed" because the build could never be reproduced an hour later.

A product's type is a fact about the product, not about today's price. So it
is decided here, once, and stored as catalog_items.product_type. The page
asks the live table for "deals of this type, now", and the rules -- in stock,
15%+ off, proven above 70% -- are applied live, in one place, by deals_live.

WHAT IS STORED

Only our classification (a type slug) against the product's id. Amazon titles
are read from the 24-hour price table, used to decide the type, and dropped,
exactly as build-amazon-types.py always did (Operating Agreement 2(h)).

Only rows whose type changed are sent, through the ingest door (GitHub's own
signed identity -- no secret stored anywhere). A product the classifier can no
longer place has its type cleared, so nothing lingers on the wrong page.
"""
import json
import os
import re
import pathlib
import sys
import urllib.parse
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from collections import Counter

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import product_types as pt   # noqa: E402
import ingest                # noqa: E402
# The shelf rules, one definition. The shelves keep the stock they were
# designed for, only no longer limited to today's discounts.
import shelf_rules as subcats  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
BASE = "https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1"
KEY = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j")
PAGE = 1000
# Types with at least this many classified products get a type page. Counted
# on the catalogue, not on today's discounts, so the set of pages moves only
# when the catalogue does.
MIN_FOR_PAGE = 8
TYPES_FILE = ROOT / "data" / "amazon-types.json"


def _read(req):
    # A 500/502/503/504 is the database failing to finish a normally fast
    # read (run 53147937856, 1 Jan: a 13 ms count hit the 3 s limit while the
    # database was busy). Reading is safe to repeat, so try twice more before
    # letting the run fail. A 4xx is a real fault and fails at once.
    import time
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code not in (500, 502, 503, 504) or attempt == 2:
                raise
            print("  read answered %d, retrying in %ds" % (e.code, (5, 15)[attempt]))
            time.sleep((5, 15)[attempt])


def get_all(path):
    out, offset = [], 0
    while True:
        req = urllib.request.Request(BASE + path, headers={
            "apikey": KEY, "Authorization": "Bearer " + KEY, "Accept": "application/json",
            "Range-Unit": "items", "Range": "%d-%d" % (offset, offset + PAGE - 1)})
        rows = _read(req)
        out.extend(rows)
        if len(rows) < PAGE or offset > 400000:
            return out
        offset += PAGE


def read_shelf_names():
    """{'dept/slug': display name} from each shelf page's data-sub."""
    import html as _html
    out = {}
    for page in (ROOT / "deals").glob("*/*/index.html"):
        m = re.search(r'data-sub="([^"]*)"', page.read_text(encoding="utf-8", errors="replace")[:400000])
        if m:
            out["%s/%s" % (page.parent.parent.name, page.parent.name)] = _html.unescape(m.group(1))
    return out


shelf_names = {}


def shelf_membership(cat, titles):
    """{(store, id): sorted list of 'dept/slug'} for every catalogue row.

    Amazon: every shelf whose words all appear in the title, within Amazon's
    own department for the product; a product no title matched goes on
    Amazon's own browse shelf if that shelf exists. Feed products: the shelf
    their own feed filed them under. No discount test -- membership is a fact
    about the product; deals_live decides what is a deal right now.
    """
    all_shelves = subcats.shelves()
    exists = set("%s/%s" % s for s in all_shelves)
    # one-word product nouns the curated type dictionary knows
    nouns = {w for phrase, _ in pt.PHRASE_TABLE if " " not in phrase.strip()
             for w in [phrase.strip().lower()]}
    stem = lambda w: w[:-1] if w.endswith("s") and len(w) > 3 else w
    noun_stems = {stem(w) for w in nouns}
    rules = []
    for dept, slug in all_shelves:
        key = "%s/%s" % (dept, slug)
        words = subcats.words_of(slug)
        if words:
            rules.append((key, dept, subcats.pattern_for(words), words))
        # "Laptops & Desktops" means laptops OR desktops. The slug loses the
        # "&", so the shelf's own name is read from its page. Requiring every
        # word of an "A & B" shelf in one title meant almost no title ever
        # matched, and products fell back to whatever browse shelf Amazon
        # gave them -- the HP laptop on Backup & File Management (31 Dec).
        # A part counts only if it is specific: a phrase of two or more
        # words, or one word the type dictionary knows as a product. So
        # "Office & PDF" does not catch every laptop with Office 365 in it.
        name = shelf_names.get(key, "")
        parts = [p for p in re.split(r"\s*(?:&|,|\band\b)\s*", name) if p.strip()]
        if len(parts) > 1:
            for part in parts:
                pw = subcats.words_of(subcats.slugify(part))
                if not pw or pw == words:
                    continue
                if len(pw) >= 2 or stem(pw[0]) in noun_stems:
                    rules.append((key, dept, subcats.pattern_for(pw), pw))

    # inverted index on word stems, so each shelf only tests likely titles
    index, keys = {}, []
    for c in cat:
        k = (c["store"], c["external_id"])
        if c["store"] != "Amazon" or k not in titles:
            continue
        i = len(keys); keys.append(k)
        for w in set(re.findall(r"[a-z0-9]+", titles[k].lower())):
            index.setdefault(stem(w), set()).add(i)
    dept_of = {(c["store"], c["external_id"]): c.get("category") for c in cat}

    out = {}
    for key, dept, pats, words in rules:
        cand = index.get(stem(words[0]), set())
        for i in cand:
            k = keys[i]
            d = dept_of.get(k)
            if d and d != dept:          # Amazon filed it elsewhere
                continue
            if all(p.search(titles[k]) for p in pats):
                out.setdefault(k, set()).add(key)

    for c in cat:
        k = (c["store"], c["external_id"])
        sub = c.get("subcategory")
        if not c.get("category") or not sub:
            continue
        home = "%s/%s" % (c["category"], subcats.slugify(sub))
        if home not in exists:
            continue
        if c["store"] == "Amazon":
            if k in titles and k not in out:
                out[k] = {home}          # Amazon's own browse shelf, as fallback
        else:
            out[k] = {home}              # the feed's own filing
    return {k: sorted(v) for k, v in out.items()}


def main():
    dry = "--dry-run" in sys.argv
    # --list-only: write the type page list, send nothing (for a local build;
    # the database write needs GitHub's identity and happens in the workflow)
    list_only = "--list-only" in sys.argv
    # --db-only: write the database, leave the type page list alone (for the
    # discovery job: only stamp-product-types.yml changes the list, because
    # only it rebuilds the type pages that go with it)
    db_only = "--db-only" in sys.argv
    # FULL OR NEW-ONLY (31 Dec 2026, Supabase egress).
    # A full run reads all ~43k catalogue rows and all ~43k titles. This ran
    # about 21 times a day (its own schedule, after every feed refresh, after
    # each discovery) and was a large part of the data that put Supabase over
    # its free quota. A product's type is a fact about the product, so it only
    # needs deciding when the product is new -- or when the rules change.
    #   full     : --full, STAMP_FULL=1, or the 07:xx UTC run (once a day,
    #              which also re-tries untyped products and picks up any rule
    #              change within a day; run with --full right after changing
    #              product_types.py or shelf_rules.py to apply it at once)
    #   new-only : every other run -- products first seen in the last 8 hours
    #              (runs are at most 6 hours apart), plus their titles
    full = ("--full" in sys.argv or os.environ.get("STAMP_FULL") == "1"
            or datetime.now(timezone.utc).hour == 7)
    if full:
        # titles live 24 hours in live_prices; the catalogue holds the shelf
        titles = {(r["store"], r["external_id"]): r["title"]
                  for r in get_all("/live_prices?select=store,external_id,title&title=not.is.null&order=store,external_id")}
        cat = get_all("/catalog_items?select=store,external_id,category,subcategory,product_type,shelves&order=store,external_id")
    else:
        since = (datetime.now(timezone.utc) - timedelta(hours=8)).strftime("%Y-%m-%dT%H:%M:%SZ")
        cat = get_all("/catalog_items?select=store,external_id,category,subcategory,product_type,shelves"
                      "&first_seen=gte." + since + "&order=store,external_id")
        titles = {}
        ids = sorted({c["external_id"] for c in cat})
        for i in range(0, len(ids), 100):
            chunk = ",".join('"%s"' % x.replace('"', '') for x in ids[i:i + 100])
            for r in get_all("/live_prices?select=store,external_id,title&title=not.is.null"
                             "&external_id=in.(" + urllib.parse.quote(chunk, safe=',"') + ")&order=store,external_id"):
                titles[(r["store"], r["external_id"])] = r["title"]
        wanted = {(c["store"], c["external_id"]) for c in cat}
        titles = {k: v for k, v in titles.items() if k in wanted}
    print("  %s run: %d catalogue rows, %d with a fresh title"
          % ("full" if full else "new-only", len(cat), len(titles)))

    old_shelves = {(c["store"], c["external_id"]): sorted(c.get("shelves") or []) for c in cat}
    shelf_names.update(read_shelf_names())
    shelves = shelf_membership(cat, titles)
    print("  %d product(s) on at least one shelf" % len(shelves))

    changes, status, counts = [], Counter(), Counter()
    for c in cat:
        title = titles.get((c["store"], c["external_id"]))
        if not title:
            # no fresh title: keep what we decided before, never guess
            if c.get("product_type") and c["store"] == "Amazon":
                counts[c["product_type"]] += 1
            status["no title"] += 1
            continue
        got = pt.classify_type(title, c.get("category") or None, c.get("subcategory") or None, c["store"])
        new = got["type"] if got and got.get("status") in ("ok", "provisional") else None
        status[(got or {}).get("status") or "none"] += 1
        # the page list is for pages carried by the live Amazon band, so it
        # counts Amazon products; feed types get pages from their own pools
        if new and c["store"] == "Amazon":
            counts[new] += 1
        k = (c["store"], c["external_id"])
        shelf = shelves.get(k, [])
        if new != c.get("product_type") or shelf != old_shelves.get(k, []):
            changes.append({"store": c["store"], "external_id": c["external_id"],
                            "product_type": new, "shelves": shelf or None})

    print("  classified: %s" % dict(status))
    print("  %d product(s) changed type" % len(changes))
    if dry:
        for ch in changes[:15]:
            print("     ", ch)
    elif list_only:
        print("  --list-only: database not written")
    elif changes:
        n = ingest.send("catalog_items.upsert", changes)
        print("  written: %d" % n)

    if not full:
        # A new-only run saw a few hundred products, not the catalogue. The
        # counts for the page list come from the database instead, after the
        # write above: one row per type (catalog_amazon_type_counts).
        counts = Counter({r["product_type"]: r["products"]
                          for r in get_all("/catalog_amazon_type_counts?select=product_type,products")})
    # The page list: types with enough classified products. Sorted, no counts,
    # so this file changes only when a type crosses the line.
    pages = sorted(t for t, n in counts.items() if n >= MIN_FOR_PAGE and t in pt.TYPES)
    doc = {"note": ("Product types that have a page because enough products in the catalogue "
                    "are filed under them. No prices, no titles, no ASINs: each page reads its "
                    "deals live from the database. Changes only when a type crosses "
                    + str(MIN_FOR_PAGE) + " products."),
           "min_products": MIN_FOR_PAGE, "types": pages}
    text = json.dumps(doc, indent=1) + "\n"
    if db_only:
        print("  --db-only: type page list left to stamp-product-types.yml")
    elif not dry and (not TYPES_FILE.exists() or TYPES_FILE.read_text(encoding="utf-8") != text):
        TYPES_FILE.write_text(text, encoding="utf-8")
        print("  type page list now %d type(s)" % len(pages))
    else:
        print("  type page list unchanged (%d)" % len(pages))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
