#!/usr/bin/env python3
"""Read a merchant's real catalogue and report what is in it. Write nothing.

Why this exists
---------------
On 7 Dec a new store was switched on and allowed to publish on its very
first run. Verb Products' feed had a row -- "Ghost Shampoo" -- where both
price columns said 10.00 and the discount field was blank. The price guard,
which exists so we never show an invented "was" price, refused it and the run
died. The guard was right. The mistake was mine: every test fixture had been
written by me, so it only ever contained shapes I had thought of, and a real
feed contains shapes nobody thought of.

MJ found out because GitHub emailed him "Run failed".

So a store gets LOOKED AT before it is switched on. This runs the real
parser, the real price guard and the real classifier over every row of the
real feed, counts what would happen, and writes nothing at all -- no
catalogue, no pages, no sitemap, no commit. A surprise turns up in a report
instead of in MJ's inbox.

    python3 scripts/inspect-feed.py <file.txt> [<file2.txt> ...]

It exits 0 even when it finds problems. Finding problems is the job; a
non-zero exit here would send exactly the email this is meant to prevent.
"""
import collections
import re
import importlib.util
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent


def _load(name, filename=None):
    spec = importlib.util.spec_from_file_location(name, HERE / (filename or name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def inspect(path, ir):
    mid, merchant, rows = ir.parse(str(path))
    name = merchant or mid

    print("=" * 66)
    print("%s   (MID %s)" % (name, mid))
    print("=" * 66)
    print("  %d rows in the file" % len(rows))

    known = mid in ir.MERCHANT_CATEGORIES
    held = mid in getattr(ir, "HELD_PENDING_GO", {})
    print("  registered to publish: %s%s"
          % ("yes" if known else "no", "  (held, mapped but switched off)" if held else ""))

    cat_map = ir.MERCHANT_CATEGORIES.get(mid) or getattr(ir, "HELD_PENDING_GO", {}).get(mid) or {}

    cats = collections.Counter()
    price_fail = collections.Counter()
    fail_examples = {}
    shapes = collections.Counter()
    avail = collections.Counter()
    unmapped_cats = collections.Counter()
    with_was = short = nolink = 0

    for row in rows:
        if len(row) < 26:
            short += 1
            continue
        title = (row[ir.I_TITLE] or "").strip()
        url = (row[ir.I_URL] or "").strip()
        if not (title and url.startswith("http")):
            nolink += 1
            continue

        adv = (row[ir.I_ADVCAT] or "").strip() or "(blank)"
        cats[adv] += 1
        if cat_map and adv not in cat_map:
            unmapped_cats[adv] += 1
        avail[(row[ir.I_AVAIL] or "").strip().lower() or "(blank)"] += 1

        # The REAL guard, on the REAL row. This is the whole point: it is the
        # exact code the import would run, so whatever it refuses here is
        # whatever would have stopped the run.
        try:
            price, was, _pct = ir.prices(row, title)
            if was:
                with_was += 1
            sale = (row[ir.I_SALE] or "").strip()
            retail = (row[ir.I_RETAIL] or "").strip()
            disc = (row[ir.I_DISCOUNT] or "").strip()
            shapes["sale+retail+discount" if (sale and retail and disc)
                   else "sale+retail, no discount" if (sale and retail)
                   else "retail only" if retail else "other"] += 1
        except SystemExit as e:
            first = str(e).splitlines()[0]
            price_fail[first] += 1
            fail_examples.setdefault(first, []).append(title[:58])

    print()
    print("  CATEGORIES IN THE FEED")
    for c, n in cats.most_common(12):
        mark = "  <-- NOT IN OUR MAP" if c in unmapped_cats else ""
        print("    %7d  %s%s" % (n, c[:44], mark))
    if len(cats) > 12:
        print("    ... and %d more" % (len(cats) - 12))

    print()
    print("  PRICES")
    for shape, n in shapes.most_common():
        print("    %7d  %s" % (n, shape))
    print("    %7d  carry a previous price we can stand behind" % with_was)

    print()
    if price_fail:
        total = sum(price_fail.values())
        print("  *** %d ROWS WOULD STOP THE IMPORT ***" % total)
        for reason, n in price_fail.most_common():
            print("    %7d  %s" % (n, reason))
            for ex in fail_examples[reason][:3]:
                print("             e.g. %s" % ex)
        print()
        print("    This is what an import would have hit. Nothing was written.")
    else:
        print("  PRICE GUARD: every row passes. Nothing here would stop an import.")

    # When a feed puts everything in ONE category -- Giftcards.com sends all
    # 7,367 rows as "Arts & Entertainment" -- the category list above says
    # nothing useful and a map cannot be written from it. The titles are then
    # the only thing left to sort by, so they have to be looked at too. Shows
    # the common leading words and a spread of real titles, because a map
    # guessed from three examples is a map that misses the other 7,364.
    if len(cats) <= 2 and len(rows) > 200:
        print()
        print("  ONE CATEGORY ONLY -- sorting will have to come from the titles")
        words = collections.Counter()
        titles = []
        prices = []
        for row in rows:
            if len(row) < 26:
                continue
            t = (row[ir.I_TITLE] or "").strip()
            if not t:
                continue
            titles.append(t)
            for w in re.findall(r"[A-Za-z&']+", t):
                if len(w) > 2:
                    words[w.lower()] += 1
            retail = (row[ir.I_RETAIL] or "").strip()
            try:
                prices.append(float(retail))
            except ValueError:
                pass
        print("    COMMONEST WORDS IN TITLES")
        for w, n in words.most_common(30):
            print("      %7d  %s" % (n, w))
        print()
        print("    A SPREAD OF REAL TITLES (every %dth row)"
              % max(1, len(titles) // 25))
        for t in titles[::max(1, len(titles) // 25)][:25]:
            print("      %s" % t[:78])
        if prices:
            prices.sort()
            print()
            print("    PRICES: low %.2f  median %.2f  high %.2f"
                  % (prices[0], prices[len(prices) // 2], prices[-1]))

    print()
    print("  OTHER")
    print("    %7d  rows too short to read" % short)
    print("    %7d  rows with no title or no link" % nolink)
    for a, n in avail.most_common(4):
        print("    %7d  availability: %s" % (n, a))
    if unmapped_cats:
        print("    %7d  rows in a category we have no mapping for"
              % sum(unmapped_cats.values()))
    print()
    return bool(price_fail or unmapped_cats)


def main():
    files = sys.argv[1:]
    if not files:
        raise SystemExit(__doc__)
    ir = _load("import_rakuten", "import-rakuten.py")

    print("LOOK FIRST -- reading real feeds, writing nothing\n")
    problems = []
    for f in files:
        path = pathlib.Path(f)
        if not path.exists():
            print("%s: absent" % path.name)
            continue
        try:
            if inspect(path, ir):
                problems.append(path.name)
        except SystemExit as e:
            print("%s: could not be read -- %s" % (path.name, e))
            problems.append(path.name)

    print("=" * 66)
    if problems:
        print("Feeds with something to look at: %s" % ", ".join(problems))
        print("Nothing was written and nothing was published.")
    else:
        print("Every feed read cleanly. Nothing was written either way.")
    # Always 0: finding a problem is this tool working, not failing.
    return 0


if __name__ == "__main__":
    sys.exit(main())
