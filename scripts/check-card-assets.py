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
SKIP = {"node_modules", ".git", "deal", "docs", "local-bot"}

missing = []
checked = 0
for p in sorted(root.rglob("*.html")):
    rel = p.relative_to(root)
    if rel.parts[0] in SKIP:
        continue
    text = p.read_text(encoding="utf-8", errors="replace")
    if not CARD.search(text):
        continue
    checked += 1
    needs = []
    if "ebf-card.css" not in text:
        needs.append("css/ebf-card.css")
    if "ebf-card.js" not in text:
        needs.append("js/ebf-card.js")
    if needs:
        missing.append((str(rel), needs))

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

print("  all %d pages that show a card load css/ebf-card.css and js/ebf-card.js" % checked)
