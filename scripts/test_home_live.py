#!/usr/bin/env python3
"""The homepage Daily Bests comes from the database, live -- and nothing bakes
or reshuffles feed products back into it.

WHY THIS REPLACED test_reshuffle.py, 30 Dec 2026

The rail used to be baked into index.html every morning from the feed file by
scripts/build-daily-bests.py, then reshuffled every hour in the browser by
js/reshuffle.js -- also from the feed file, "never an Amazon product". Tested
like a shopper on 30 Dec it held 24 deals, none from Amazon, ten at 0% off: a
movie, flowers, a steakhouse gift card, a $1,350 installation service. Its own
subtitle claimed "chosen fresh every hour".

Now the rail ships empty and js/home-live.js fills it from homepage_live
(everyday essentials and high-demand items, 15%+ off, rechecked live, one day
on the front page). These checks hold that contract so a later change cannot
quietly put the old behaviour back.
"""
import io
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
INDEX = (ROOT / "index.html").read_text(encoding="utf-8")
BUILDER = (ROOT / "scripts" / "build-daily-bests.py").read_text(encoding="utf-8")
LIVE = (ROOT / "js" / "home-live.js").read_text(encoding="utf-8")


def block():
    m = re.search(r"<!-- BEGIN EBF Daily Bests.*?<!-- END EBF Daily Bests -->", INDEX, re.S)
    assert m, "the Daily Bests block is missing from index.html"
    return m.group(0)


def test_rail_ships_empty():
    b = block()
    assert 'data-live="homepage"' in b, "the rail is not marked for the live filler"
    assert 'class="card"' not in b, \
        "cards are baked into the homepage again -- they must come from homepage_live"


def test_page_loads_the_live_filler_and_not_the_feed_reshuffle():
    assert re.search(r'<script src="/js/home-live\.js\?v=[0-9a-f]+" defer></script>', INDEX), \
        "index.html does not load js/home-live.js"
    assert not re.search(r'<script[^>]+reshuffle\.js', INDEX), \
        "index.html still loads js/reshuffle.js, which refills the rail from the feed file"


def test_filler_reads_the_database_view():
    assert "homepage_live" in LIVE, "js/home-live.js no longer reads homepage_live"
    assert "catalog.json" not in LIVE, "js/home-live.js reads the feed file"


def test_builder_does_not_bake_cards_or_claim_hourly():
    assert "{cards}" not in BUILDER, "build-daily-bests.py bakes cards into the rail again"
    assert "every hour" not in block(), \
        "the section claims to change every hour; it changes daily and rechecks live"


def test_filler_never_shows_an_empty_rail():
    assert "section.hidden = true" in LIVE, \
        "with nothing live and nothing cached the section must hide, not show an empty rail"


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
    print(f"  ok  {len(fns)} homepage-live checks")
