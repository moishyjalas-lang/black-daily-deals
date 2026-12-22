#!/usr/bin/env python3
"""The one rulebook item a static pass cannot check: broken pieces.

MJ, 20 Dec: "another thing what we have to look at is like broken pieces,
stuff that don't work... any button, pin or filter that does nothing when
you tap it."

So this opens real pages in a real browser, taps every pin, filter and
button, and reports the ones where nothing happened.

"Nothing happened" is the hard part. A button that is wired but whose
filter legitimately matches no products LOOKS the same as a dead one. So
this does not judge by "did something change" alone -- it reads what the
control claims (its data-min / data-max band, its filter value) and checks
the result against that claim. A pin for 50%+ that shows only 50%+ cards
passes. A pin that shows everything, or nothing, when it claims a band,
fails.

    python3 scripts/crawl-site-clicks.py                 # the standard sweep
    python3 scripts/crawl-site-clicks.py --all-shelves   # every shelf page
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://www.blackfridaydealseveryday.com"

# The consent banner sits at z-index 99999 over the whole viewport and
# silently eats the first click on every page. Four separate "the buttons
# are dead" reports traced back to it.
BANNER = ".ebf-cc-show >> text=Essential Only"
# The TraceMark original-work notice is injected by js/tracemark-notice.js
# and its card sits over the page, swallowing clicks exactly the way the
# consent banner did. On 20 Dec it ate every #fclear click and buried the
# run in Playwright retry noise. Its own button is the honest way to shut
# it: same path a shopper takes.
NOTICE = "#ebf-tm-ok"


def dismiss(page) -> None:
    """Clear both overlays before touching anything underneath.

    Both are injected by script after first paint, so a click fired the
    instant the DOM is ready finds nothing and the overlay then appears over
    the page. That did not matter while the pins sat low down; once they
    moved to the top of the page on 21 Dec the notice card landed straight
    on top of them and every run drowned in Playwright retries. So wait for
    each one to exist, then dismiss it, then confirm it has gone.
    """
    for sel in (BANNER, NOTICE):
        # count() is instant. wait_for_selector would spend its timeout on
        # every page where the overlay is simply absent, and this runs
        # before every click across 57 pages.
        try:
            if not page.locator(sel).count():
                continue
        except Exception:
            continue
        for _ in range(3):
            try:
                page.locator(sel).click(timeout=1500)
                page.wait_for_timeout(250)
            except Exception:
                pass
            try:
                if not page.locator(sel).is_visible():
                    break
            except Exception:
                break


def shown(page) -> list[int]:
    """The discount of every card the visitor can currently see."""
    return page.evaluate("""() => [...document.querySelectorAll('#deals .card')]
        .filter(c => c.offsetParent !== null)
        .map(c => parseInt(c.dataset.off ?? '-1', 10))""")


def check_pins(page, url: str, faults: list) -> int:
    """Tap each pin and check the cards against the band it claims."""
    # The index must be the pin's position among ALL .pinb elements, because
    # that is what locator.nth() counts. Taking it after .filter() made it the
    # position among the VISIBLE ones, so on any page with a pruned pin every
    # label was off by one: the band came from 'Prices' while the click landed
    # on Gold, and the sweep reported nine shelves broken that were fine.
    pins = page.evaluate("""() => [...document.querySelectorAll('.pinb')]
        .map((p, i) => ({i, vis: p.offsetParent !== null,
                         min: p.dataset.min ?? null, max: p.dataset.max ?? null,
                         label: (p.querySelector('img')?.alt || p.textContent || '').trim().slice(0,30)}))
        .filter(p => p.vis)""")
    tested = 0
    for pin in pins:
        # prune() re-runs after each tap and hides any level the remaining
        # cards cannot reach, so a pin that was visible when this list was
        # taken may be correctly gone by the time we reach it. Re-read it
        # now: a hidden pin is right behaviour, not a dead button. Reported
        # as "would not take a click" 10 times before this check existed.
        here = page.locator(".pinb").nth(pin["i"])
        try:
            if not here.is_visible():
                continue
        except Exception:
            continue
        try:
            dismiss(page)      # the notice can appear mid-run and sit on the pins
            here.click(timeout=4000)
            page.wait_for_timeout(350)
        except Exception as exc:
            faults.append((url, f"pin '{pin['label']}' would not take a click: {type(exc).__name__}"))
            continue
        tested += 1
        offs = [o for o in shown(page) if o >= 0]
        lo = int(pin["min"]) if pin["min"] else None
        hi = int(pin["max"]) if pin["max"] else None
        if lo is None:                      # the ALL DEALS pin
            if not offs:
                faults.append((url, f"pin '{pin['label']}' shows nothing at all"))
            continue
        if not offs:
            faults.append((url, f"pin '{pin['label']}' ({lo}%+) empties the page"))
            continue
        stray = [o for o in offs if o < lo or (hi is not None and o > hi)]
        if stray:
            band = f"{lo}-{hi}%" if hi else f"{lo}%+"
            faults.append((url, f"pin '{pin['label']}' claims {band} but shows "
                                f"{len(stray)} card(s) outside it (e.g. {stray[0]}%)"))
    return tested


def check_buttons(page, url: str, faults: list) -> int:
    """Tap the page's own controls and report the ones that do nothing."""
    before = page.url
    tested = 0
    # Selectors read off a live page, not guessed. The first version looked
    # for ".shelf-strip .arrow" and ".filters-toggle", neither of which this
    # site has, so it reported "0 buttons tapped" on every page and looked
    # like a pass. A check that silently matches nothing is worse than no
    # check. Subscribe is deliberately left alone: tapping it submits.
    spec = [
        (".strip-arrow", "shelf arrow", "the strip scrolls"),
    ]
    # Named so a missing control is reported rather than passing silently.
    # Presence is not the test. Until 20 Dec this only counted the element,
    # which would have passed an empty box that filtered nothing -- exactly
    # the failure the pin bar had for weeks. So tick the first option and
    # check every surviving card really is inside the band it claims.
    for sel, name in ((".filters-toggle, .filter-col, [data-filters-toggle]", "Filters"),):
        if not page.locator(sel).count():
            faults.append((url, f"NOT BUILT: no '{name}' control on this page"))
            continue
        rail = page.locator(sel).first
        if not rail.is_visible():
            # Hidden is correct when the cards carry nothing to filter on
            # (no price, one store). Only wrong if there is data to use.
            usable = page.evaluate(
                """() => [].slice.call(document.querySelectorAll('#deals .card'))
                     .filter(function(c){ return c.getAttribute('data-price'); }).length""")
            if usable > 3:
                faults.append((url, f"'{name}' hidden with {usable} priced cards"))
            continue
        # Put the pins back to All Deals first. check_pins above leaves the
        # last pin it tapped still lit, and the rail is a second axis: on
        # crafts/cutting-machines nothing is both 15-29% off AND under $25,
        # so the intersection is legitimately empty and this check would
        # call a working rail broken. Test the rail on its own.
        allpin = page.locator('.pinb[data-min="-1"]')
        if allpin.count():
            try:
                allpin.first.click(timeout=1500)
                page.wait_for_timeout(300)
            except Exception:
                pass
        box = page.locator("#fprice input[type=checkbox]")
        if not box.count():
            continue
        key = box.first.get_attribute("value")
        box.first.check()
        page.wait_for_timeout(450)
        leak = page.evaluate("""(k) => {
            var B = {'u25':[0,25],'25-50':[25,50],'50-100':[50,100],
                     '100-250':[100,250],'250':[250,null]}[k];
            if (!B) return {bad: 0, shown: -1};
            var bad = 0, shown = 0;
            document.querySelectorAll('#deals .card').forEach(function(c){
              if (c.hidden) return;
              shown++;
              var v = parseFloat(c.getAttribute('data-price'));
              if (isNaN(v) || v < B[0] || (B[1] !== null && v >= B[1])) bad++;
            });
            return {bad: bad, shown: shown};
        }""", key)
        if leak["shown"] == 0:
            faults.append((url, f"'{name}' price {key} hid every card"))
        elif leak["bad"]:
            faults.append((url,
                f"'{name}' price {key} still shows {leak['bad']} card(s) outside it"))
        # Dismiss FIRST. This is the one #fclear click in the file and it
        # was the only one not protected: dismiss() guards the pin clicks at
        # lines 111, 220 and 250, and this was missed. The notice is
        # injected after first paint, so it can appear partway through the
        # price-band loop and land on the button -- which is what killed the
        # nightly crawl on 21 Dec:
        #
        #   <div class="ebf-tm-card"> ... intercepts pointer events
        #   TimeoutError: Locator.click: Timeout 30000ms exceeded
        #
        # Playwright spent 30 seconds retrying a click that could never
        # land, and the whole crawl died on one page.
        dismiss(page)
        page.locator("#fclear").click()
        page.wait_for_timeout(300)
    for sel, name, expect in spec:
        loc = page.locator(sel)
        try:
            if not loc.count():
                continue
            btn = loc.last if "strip-arrow" in sel else loc.first
            if not btn.is_visible() or btn.is_disabled():
                continue
            # The strip scrolls, which changes scrollLeft rather than the
            # markup, so compare that too -- on .strip-rail, which is what
            # the page's own script scrolls. Reading .shelf-strip instead
            # reported the arrow dead on three sound pages, and sent me to
            # "fix" a 6px overflow that was never the real measurement.
            snap = page.evaluate("""() => {const s=document.querySelector('.strip-rail');
                return [document.body.innerHTML.length, s ? s.scrollLeft : -1];}""")
            dismiss(page)
            btn.click(timeout=4000)
            page.wait_for_timeout(500)
            tested += 1
            after = page.evaluate("""() => {const s=document.querySelector('.strip-rail');
                return [document.body.innerHTML.length, s ? s.scrollLeft : -1];}""")
            if after == snap and page.url == before:
                faults.append((url, f"'{name}' does nothing when tapped ({expect} expected)"))
        except Exception as exc:
            faults.append((url, f"'{name}' would not take a click: {type(exc).__name__}"))
    return tested


def main() -> int:
    hubs = sorted(p.parent.name for p in (ROOT / "deals").glob("*/index.html"))
    shelves = sorted(str(p.parent.relative_to(ROOT / "deals"))
                     for p in (ROOT / "deals").glob("*/*/index.html"))
    if "--all-shelves" not in sys.argv:
        random.seed(20261220)
        shelves = random.sample(shelves, min(24, len(shelves)))
    pages = [f"/deals/{h}/" for h in hubs] + [f"/deals/{s}/" for s in shelves]

    faults: list = []
    pins = buttons = 0
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        for n, path in enumerate(pages, 1):
            try:
                page.goto(SITE + path, wait_until="domcontentloaded", timeout=30000)
                dismiss(page)
                # Amazon cards arrive from Supabase a beat after the page.
                page.wait_for_timeout(1800)
            except Exception as exc:
                faults.append((path, f"page would not load: {type(exc).__name__}"))
                continue
            # A page MJ built himself (Beauty) carries its own filter column
            # and its own markup, not the .card grid these checks read. Judge
            # only the pages the hub builder wrote.
            if not page.evaluate("() => !!document.querySelector('#deals .card')"):
                print(f"  (skipped {path}: custom page, no built grid)", flush=True)
                continue
            pins += check_pins(page, path, faults)
            buttons += check_buttons(page, path, faults)
            if n % 10 == 0:
                print(f"  ...{n}/{len(pages)} pages, {len(faults)} fault(s) so far", flush=True)
        browser.close()

    print(f"\ntapped {pins} pins and {buttons} buttons across {len(pages)} pages")
    if not faults:
        print("  OK     every pin and button did what it claims")
    else:
        print(f"  FOUND  broken pieces: {len(faults)}")
        for where, what in faults[:14]:
            print(f"           {where}  ->  {what}")
        if len(faults) > 14:
            print(f"           ... and {len(faults) - 14} more")

    out = ROOT / "data" / "crawl-clicks-report.json"
    out.write_text(json.dumps({"pages": len(pages), "pins": pins,
                               "buttons": buttons, "faults": faults}, indent=1),
                   encoding="utf-8")
    print(f"full list in {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
