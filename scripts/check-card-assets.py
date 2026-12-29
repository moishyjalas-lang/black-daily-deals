#!/usr/bin/env python3
"""Every page that shows a deal card must load the card's CSS and JS.

MJ, 22 Dec, three times: "everywhere where there's a card on the
website everywhere has to have that card design".

It kept coming back because the check was done by eye, page by page,
and a page added later -- or a page whose edit was lost in a rebase,
which is exactly what happened to black-friday/index.html -- simply
never got the two lines. glitch/index.html never had them at all.

So this reads every page instead. A page that mentions any card class
in its markup or in a script it inlines must link both assets.
"""
import re
import sys
import pathlib

root = pathlib.Path(__file__).resolve().parent.parent

# the class names a deal card goes by on this site
CARD = re.compile(r'''class\s*=\s*["'][^"']*\b(deal-card|bf-card|amz-card)\b'''
                  r'''|className\s*=\s*["'](?:card|deal-card)["']'''
                  r'''|<a class="card"''')

# A bare className="card" is NOT proof of a deal card. posts/hub (MJ's own
# noindex posting tool) builds a plain div.className="card" as a LAYOUT row,
# and this check flagged it on 23 Dec, wanting shopper card CSS on an internal
# page that has no products on it at all.
#
# A real deal card always carries one of these inside it -- ebf-card.js reads
# them by name (.shot img / .card-img-wrap img, .price, .store). An element
# with none of them is a box that happens to be called "card".
# NB: bare "shot" is deliberately NOT below. On a real card .shot is the
# WRAPPER round the photo (ebf-card.js reads ".shot img"); posts/hub uses
# that same word for the <img> itself, which is what produced the false
# positive on 23 Dec. Every real deal card carries a price, so price and
# card-img-wrap are the reliable tells.
INNARDS = re.compile(r'''class\s*=\s*["'][^"']*\b(card-img-wrap|price)\b'''
                     r'''|className\s*=\s*["'][^"']*\b(card-img-wrap|price)\b'''
                     r'''|<a class="card"''')

def really_a_deal_card(text):
    """CARD matched -- but is it a deal card, or just a box named card?"""
    if not CARD.search(text):
        return False
    # the unambiguous spellings need no corroboration
    if re.search(r'''<a class="card"|\b(deal-card|bf-card|amz-card)\b''', text):
        return True
    # a JS-built card has to show a deal card's own parts somewhere on the page
    return bool(INNARDS.search(text))
SKIP = {"node_modules", ".git", "deal", "docs", "local-bot"}

missing = []
twice = []
checked = 0
for p in sorted(root.rglob("*.html")):
    rel = p.relative_to(root)
    if rel.parts[0] in SKIP:
        continue
    text = p.read_text(encoding="utf-8", errors="replace")
    if not really_a_deal_card(text):
        continue
    checked += 1
    needs = []
    if "ebf-card.css" not in text:
        needs.append("css/ebf-card.css")
    if "ebf-card.js" not in text:
        needs.append("js/ebf-card.js")
    # 29 Dec: 6,551 card pages loaded ebf-card.js and nothing that refreshes
    # it, so a page left open showed the prices and coupons it was built with
    # until someone reloaded. The card script draws; keep-fresh.js is what
    # makes it draw again.
    if "keep-fresh.js" not in text:
        needs.append("js/keep-fresh.js")
    # The countdown on a badge has to count down. Without this file,
    # ebf-card.js draws "ends in 5 days" once and never touches it again:
    # tested live, a card with twenty seconds left still read 11 days, and
    # still read it after the deal was over.
    if "deal-timer.js" not in text:
        needs.append("js/deal-timer.js")
    # rotate.js decides WHICH of the equally good deals leads, and it has to
    # load before the scripts that render them. A page that renders Amazon
    # products without it is a page that shows the same order for ever.
    # A script TAG, not a mention. index.html names amazon-live.js in a
    # comment explaining where its deals come from, and matching the bare
    # string failed the gate on a page that renders nothing itself.
    renders_amazon = bool(re.search(
        r'<script[^>]+src="/?js/(?:amazon-live|subcat-amazon|glitch-live)\.js',
        text))
    if renders_amazon and "rotate.js" not in text:
        needs.append("js/rotate.js")
    if needs:
        missing.append((str(rel), needs))
    # Loading it TWICE is worse than not loading it at all, and is not
    # something you can see by looking at the page.
    #
    # 22 Dec: the hub builder emitted the script tag either side of
    # {PAGE_JS}, so 274 pages ran ebf-card.js twice. Both copies
    # registered the one delegated click listener, and every click did
    # its work twice -- the heart saved the deal and then unsaved it,
    # so the wish list did nothing at all on any shelf page. One click
    # on /deals/pets/dog/ left zero deals saved. Nothing looked wrong.
    for asset in ("ebf-card.css", "ebf-card.js", "keep-fresh.js",
                  "deal-timer.js"):
        n = len(re.findall(r'(?:src|href)="[^"]*' + asset, text))
        if n > 1:
            twice.append((str(rel), asset, n))

# a page can also get its cards from a script that builds them
for js in ["js/glitch-live.js", "js/amazon-live.js", "js/shared.js"]:
    pass  # the pages that load these are covered above by their own markup

if missing:
    print("  ! pages that show a deal card and do not load its design:")
    for rel, needs in missing[:20]:
        print("  !   %-44s missing %s" % (rel, ", ".join(needs)))
    if len(missing) > 20:
        print("  !   ... and %d more" % (len(missing) - 20))
    print("  ! a card without these renders on the OLD look, beside the new one.")
    sys.exit(1)

if twice:
    print("  ! pages that load the card's own files MORE THAN ONCE:")
    for rel, asset, n in twice[:20]:
        print("  !   %-44s %s x%d" % (rel, asset, n))
    if len(twice) > 20:
        print("  !   ... and %d more" % (len(twice) - 20))
    print("  ! two copies of ebf-card.js register the click listener twice,")
    print("  ! so every click runs twice: the heart saves the deal and then")
    print("  ! unsaves it. Nothing looks wrong and the wish list does nothing.")
    sys.exit(1)

print("  all %d pages that show a card load css/ebf-card.css and js/ebf-card.js, once each" % checked)
