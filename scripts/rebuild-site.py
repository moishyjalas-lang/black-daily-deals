#!/usr/bin/env python3
"""The ONE rebuild. Every store's refresh runs this, in this order.

WHY THIS FILE EXISTS
--------------------
On 21 Dec the three refresh workflows ran the same rebuild three different
ways: refresh-products 37 steps, refresh-rakuten 36, refresh-geekbuying 8.
So the site you got depended on which store happened to refresh last.

They had drifted apart in ways that mattered:

  * refresh-geekbuying skipped place-catalog-subcategories.py. That is the
    exact script whose absence dropped 478 products off their shelves on
    18 Dec, the Diecast block included. Every Geekbuying refresh since has
    published a part-built site, and nothing said so.
  * refresh-geekbuying also skipped build-sitemap, check-links and
    check-all-committed -- the three checks that catch a bad publish.
  * refresh-products never ran build-departments.py, so departments.json
    could go stale after a CJ refresh while a Rakuten refresh fixed it.

Three copies of a 30-step list cannot be kept in step by hand, and nobody
noticed for weeks because a half-built site still looks like a site.

WHAT STAYS OUT, AND WHY
-----------------------
Only genuinely store-specific work stays in a store's own workflow:

  import-<store>.py             each store's feed is its own shape
  check-approved.py             reads CJ's advertiser approvals
  refresh-offers.py             reads CJ's advertiser sales and coupons
  recover-geekbuying-images.py  Geekbuying ships expiring Google-Docs URLs

Everything after the import is the same work whoever triggered it, so it
lives here. Adding a store is then an importer plus one call to this.

ORDER IS NOT ALPHABETICAL AND NOT ARBITRARY. The comments below came from
the workflow files and say what must run before what. track-prices writes
the history build-price-badges reads; stamp-types writes the type the type
pages are built from; place-catalog-subcategories puts products on shelves
the hubs then render. Moving a line here changes what the site looks like.
"""
import pathlib
import subprocess
import sys
import time
from dataclasses import dataclass, field

ROOT = pathlib.Path(__file__).resolve().parent.parent


@dataclass
class Step:
    script: str
    # A step that may fail without stopping the publish. Only for work that
    # ADDS something optional -- never for anything the pages are built from.
    tolerate: bool = False
    args: list = field(default_factory=list)


STEPS = [
    Step("build-catalog.py"),
    # Straight after the catalogue and BEFORE anything deletes a page.
    # 23 Dec: a Geekbuying refresh deleted 157 Diecast deal pages, because
    # every store's refresh runs this same rebuild and build-deal-pages.py
    # removes the page of any product no longer in the catalogue. A feed
    # file that is merely ABSENT is skipped with a log line, and one small
    # store vanishing never moves build-catalog's 30% global shrink guard.
    # This refuses the whole rebuild instead, naming the store that went.
    Step("check-store-floors.py"),
    # A new store brings subcategories the browse list has never
    # heard of. Without this they hold products and have no chip,
    # which is invisible rather than broken. Runs on every refresh
    # for that reason.
    Step("sync-catalog-js.py"),
    # Split the catalogue into one file per department. A shopper
    # on /deals/appliances/ currently downloads all 5,372 products
    # -- 5.2 MB -- to see 43 appliances, and that is the one thing
    # on the list that genuinely breaks at Walmart/Amazon/Target
    # scale. Nothing reads these files yet; they are built and
    # committed so switching js/shared.js over is a small
    # reversible change made deliberately. Must run after build-
    # catalog.py, which writes the catalogue it splits.
    Step("build-department-data.py"),
    # Record what the prices did BEFORE the pages are built, so a
    # page can show today's movement on the day it happens. Only
    # writes a point when a price actually changed.
    Step("track-prices.py"),
    # Our own badge: today is the lowest price we have recorded.
    # Must run after track-prices, which writes the history it
    # reads.
    Step("build-price-badges.py"),
    # Fragrance filters, read out of product titles.
    Step("build-facets.py"),
    # Write each product's type onto the product (crib, blender,
    # dog bed) BEFORE any page is built, because the type pages and
    # the plan sections are built from it. A product whose type
    # cannot be settled gets no type and lands in data/types-
    # review.json for a person -- it is never pushed to the nearest
    # type.
    Step("stamp-types.py"),
    # One honest sentence per product, from our own recorded
    # prices. Must run after track-prices.py, which writes the
    # history it reads.
    Step("build-price-verdicts.py"),
    # What we do NOT sell: the kinds of product the dictionary
    # knows and the catalogue has none of. This is the affiliate-
    # target list, and it writes itself from the data rather than
    # from anyone's opinion.
    Step("stock-gaps.py"),
    # The same product at two of our shops, and which is cheaper.
    # This is the only saving on the site that needs no price
    # history: both prices are live, so the gap is checkable by
    # clicking two links.
    Step("match-offers.py"),
    # Department hubs BEFORE the deal pages: each deal page's
    # breadcrumb asks the filesystem whether its department has a
    # hub yet, so the hubs have to exist first. The categories page
    # is rebuilt for the same reason -- its cards link to a hub
    # when there is one. Pull whatever the EBF collect bookmark has
    # put in the pick inbox and rebuild data/ebay-picks.json from
    # it. This is what makes a click on that bookmark reach the
    # site with no further step: collect, and the next refresh
    # publishes it.  It reads a public view with the site's own
    # publishable key, so there is no secret to add here. It
    # refuses to write a picks file with fewer than 20 items, so an
    # inbox outage leaves the existing picks alone rather than
    # emptying the departments.
    Step("promote-picks.py", tolerate=True),
    # Put the eBay and Amazon picks on their subcategory shelves.
    # search.html already filters the grid by x.subcategory; the
    # picks simply never carried one, which is why 175 of the 226
    # subcategories were empty while the stock stood one level
    # above them. Must run AFTER promote-picks.py rewrites the
    # picks file and BEFORE anything reads it.
    Step("place-picks-subcategories.py"),
    # The catalog's own products needed this too, not just the
    # picks: 583 of them sat in a department with no shelf, so 107
    # shelves looked empty while their stock was sitting one level
    # up.
    Step("place-catalog-subcategories.py"),
    # Fill thin subcategories with the partners we have no API for.
    # Runs AFTER place-picks-subcategories.py, not before: that
    # script moves some picks between departments, and this one
    # matches a pick to a shelf INSIDE its department. Built first,
    # it looked for Keurigs under `appliances`, which has no small-
    # appliance shelf, and wrote an empty band for home|Small
    # Kitchen Appliances.
    Step("build-category-fillers.py"),
    Step("build-department-hubs.py"),
    # The showroom is built INTO deals/beauty/, so it MUST run
    # after the hub builder or the hub silently overwrites it.
    Step("build-showroom.py"),
    Step("build-category-html.py"),
    Step("build-departments.py"),
    # Remember every deal page that exists right now, BEFORE the
    # rebuild wipes deal/. A product that has just dropped out of
    # the Rakuten feed is only on disk until the next line runs.
    # This workflow ran without these two lines for a while, which
    # is how pages Google had already indexed could turn into 404s
    # overnight.
    Step("build-ended-pages.py"),
    Step("build-deal-pages.py"),
    # Put the ended pages back. A deal that has finished keeps its
    # URL and says so, instead of 404ing every post and search
    # result that ever pointed at it.
    Step("build-ended-pages.py"),
    Step("build-feeds.py"),
    # Pinterest reads one RSS feed per department and turns every
    # item into a Pin by itself. The feeds are files on the site,
    # so if they are not rebuilt here they freeze: the boards would
    # keep publishing the same deals for ever, including ones that
    # have ended. Runs right after build-feeds.py, from the same
    # rebuilt catalogue.
    Step("build-pinterest-feeds.py"),
    # The seasonal hub recomputes its own statistics from the
    # catalogue, so it has to run after the catalogue is rebuilt
    # and before the sitemap is written.
    Step("build-black-friday.py"),
    # Job 12. Reads data/catalog.json for feed-store items at 80%+, so it has
    # to run after the catalogue is rebuilt and before the sitemap, same as
    # build-black-friday.py above. Amazon's glitches are read live in the
    # browser, so nothing here depends on a price fetch.
    Step("build-glitch-shelf.py"),
    Step("build-about.py"),
    # The EBF Daily Bests: one pick from every department written
    # INTO index.html. These two were missing from this workflow
    # until 6 Dec 2026, and that is what made this run fail while
    # the CJ one passed: both write product links into index.html,
    # so a Rakuten refresh that changed the catalogue left the
    # homepage pointing at products whose deal pages had just been
    # removed. The link check below then correctly refused to
    # publish. Keep this list in step with refresh-products.yml --
    # if a build script writes into index.html, BOTH refresh
    # workflows have to run it. Every department, three real deals
    # each, written into index.html. Must run before build-daily-
    # bests.py: both edit index.html, and the showcase anchors
    # itself above the Daily Bests block.
    Step("build-department-showcase.py"),
    Step("build-daily-bests.py"),
    # The homepage gift-planner section: real per-department counts
    # written into index.html, for the same reason.
    Step("build-gift-plans-section.py"),
    # The sitemap is built last, from what is actually on disk, so
    # it can exclude the ended pages (which carry noindex) and give
    # every URL an honest lastmod. A page per product type --
    # /type/crib/, /type/blender/.  Moved here on 4 Dec 2026. It
    # used to run immediately after match-offers.py, which is
    # BEFORE promote-picks.py and before build-ended-pages.py --
    # the steps that decide which deals are still live. So the type
    # pages were built from a view of the catalogue that had not
    # finished changing, and then linked to deals that were
    # archived seconds later in the same job. That is where Daily
    # self-check #72's '17 internal links point at a page that does
    # not exist' came from; committing the pages (the other half of
    # this branch) would have shipped the wrong pages faithfully.
    # Still before build-sitemap.py, which is the one ordering rule
    # this step has: the sitemap reads each page's robots meta, so
    # the pages must exist and be final first.
    Step("build-type-pages.py"),
    # Rewrites the bare-department block in _redirects from the hubs that now
    # exist, so a department added by this very rebuild answers at
    # /electronics/ and not only at /deals/electronics/. Cheap, and it must
    # run wherever the gate runs it or check-rebuild-list.py goes red.
    Step("autofill-types.py"),
    Step("build-amazon-types.py"),
    Step("build-amazon-subcats.py"),
    Step("build-everyday-items.py"),
    Step("build-coupons-page.py"),
    Step("build-redirects.py"),
    Step("build-sitemap.py"),
]


def run(step, n, total):
    label = f"[{n}/{total}] {step.script}"
    cmd = [sys.executable, str(ROOT / "scripts" / step.script), *step.args]
    started = time.time()
    proc = subprocess.run(cmd, cwd=ROOT)
    took = time.time() - started
    if proc.returncode == 0:
        print(f"{label:52} ok ({took:.1f}s)", flush=True)
        return True
    if step.tolerate:
        print(f"::warning::{step.script} failed ({proc.returncode}) and is "
              f"allowed to -- it only adds optional content", flush=True)
        return True
    print(f"{label:52} FAILED ({proc.returncode}) after {took:.1f}s", flush=True)
    print(f"::error::{step.script} failed. The rebuild stops here rather than "
          f"publishing a site built from half a pipeline.", flush=True)
    return False


def main(argv):
    only = None
    if "--only" in argv:
        only = argv[argv.index("--only") + 1].split(",")
    skip = set()
    if "--skip" in argv:
        skip = set(argv[argv.index("--skip") + 1].split(","))

    steps = [s for s in STEPS if s.script not in skip]
    if only:
        steps = [s for s in steps if s.script in only]

    missing = [s.script for s in steps
               if not (ROOT / "scripts" / s.script).exists()]
    if missing:
        print("::error::these steps are listed but not in scripts/: "
              + ", ".join(missing))
        return 1

    print(f"Rebuilding the site -- {len(steps)} steps")
    started = time.time()
    for n, step in enumerate(steps, 1):
        if not run(step, n, len(steps)):
            return 1
    print(f"\nrebuild complete in {time.time() - started:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
