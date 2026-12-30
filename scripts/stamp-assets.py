#!/usr/bin/env python3
"""Make every ?v= stamp follow the file it is stamping.

WHY THIS EXISTS
---------------
22 Dec. js/ebf-card.js and css/ebf-card.css changed about a dozen times in
one day -- the wish-list fix, the coupon chips, the effects rotation, the
deal badge, MJ's gem pills, his button, the gold price. Every page asked for
them as:

    <script src="/js/ebf-card.js?v=ca92f3ca">

and that string never moved. The files at the origin were new; every browser
that had loaded the page once that morning kept serving itself the morning's
copy, because as far as it was concerned the URL had not changed.

MJ, looking at the live site: "the percent offs like the bags we made are
still the old version ... the whole coupon system is not up yet". He was
right, and nothing was wrong with the code. It had shipped, it was at the
origin, and his browser was not asking for it.

A hand-typed version string is a promise to remember, and a promise to
remember is how this happened. So the stamp is now COMPUTED: a short hash of
the file's own bytes. Change the file and the stamp changes by itself;
change nothing and it stays put, so this does not churn the site on every
build.

WHAT IT STAMPS
--------------
Only shared assets that are cached hard and change often. A product page's
own HTML is not stamped -- it is not cached that way.

Run:
    python3 scripts/stamp-assets.py            # rewrite the stamps
    python3 scripts/stamp-assets.py --check    # fail if any is stale (gate)
"""

import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pathlib as _pl, sys as _sys
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent))
import asset_stamp  # noqa: E402

# Every shared file whose URL carries a ?v= stamp. A file listed here must
# exist; a missing one is a fault, not something to skip quietly.
# Every js/*.js and css/*.css, found automatically.
#
# This used to be a hand-kept list of 15 names, and that is exactly how six
# files ended up frozen in every returning visitor's browser:
#
#     supabase-client, supabase-config, signin-extras, one-tap,
#     catalog and one strip script -- each frozen on a typed date
#     stamp from early December.
#
# They were never on the list, so they kept whatever date somebody typed,
# and changing any of them reached nobody who had visited before. One
# still carried the 22 Dec date stamp -- the very one whose failure this
# script's own gate message was written about.
#
# A list you have to remember to update is the bug. Discovery is the fix:
# a new stylesheet or script is covered the moment it exists. Including a
# file that nothing references costs nothing, because the rewrite only
# touches places where a "?v=" reference actually appears.
def _discover():
    out = []
    for sub, ext in (("js", "*.js"), ("css", "*.css")):
        d = ROOT / sub
        if not d.is_dir():
            continue
        for f in sorted(d.glob(ext)):
            if f.is_file() and not f.name.startswith("."):
                out.append(f"{sub}/{f.name}")
    return out


ASSETS = _discover()

# Where a stamp can appear: the built pages, and the builders that write them.
SEARCH = ["*.html", "deal/*.html", "deals/**/*.html", "type/**/*.html",
          "compare/**/*.html", "guides/**/*.html", "about/**/*.html",
          "black-friday/**/*.html", "plans/**/*.html", "beauty/**/*.html",
          # showroom/ was missing, so showroom/booklet.html kept a typed
          # stamp after every other page had been converted. Any folder of
          # built pages left out here is a folder the stamper cannot reach.
          "showroom/**/*.html", "glitch/**/*.html", "posts/**/*.html",
          "api/**/*.html", "preview/**/*.html",
          "scripts/*.py", "js/*.js"]

SKIP_DIRS = {"claude", "node_modules", ".git", "preview", "build"}


def stamp_of(rel: str) -> str:
    """Eight characters of the file's own hash, from asset_stamp -- the one
    definition every stamping script shares. See scripts/asset_stamp.py for
    why that matters."""
    try:
        return asset_stamp.stamp_of(rel)
    except FileNotFoundError:
        print("::error::%s is listed in ASSETS but does not exist" % rel)
        sys.exit(1)


def files_to_edit():
    seen = set()
    for pattern in SEARCH:
        for p in ROOT.glob(pattern):
            if not p.is_file():
                continue
            if set(p.relative_to(ROOT).parts) & SKIP_DIRS:
                continue
            if p in seen:
                continue
            seen.add(p)
            yield p


def main() -> int:
    check = "--check" in sys.argv
    want = {rel: stamp_of(rel) for rel in ASSETS}

    # /js/ebf-card.js?v=ca92f3ca  ->  the hash of that file
    patterns = []
    for rel, h in want.items():
        name = re.escape(rel)
        patterns.append((
            re.compile(r"(/" + name + r"\?v=)([A-Za-z0-9_.-]+)"), h, rel))
        # builders write them as ASSET_V or as a bare literal
        patterns.append((
            re.compile(r"(" + re.escape(rel.split("/")[-1]) + r"\?v=)([A-Za-z0-9_.-]+)"), h, rel))

    # Several builders carry one ASSET_V constant that stamps a handful of
    # files at once. Per-file hashing cannot be expressed in a single
    # constant, so that one gets a hash of ALL the assets together: it moves
    # whenever any of them moves, which is the property that matters. It was
    # sitting at "v=20261207a" on 22 Dec -- fifteen days stale.
    combined = hashlib.sha256(
        "".join(sorted(want.values())).encode()).hexdigest()[:8]
    patterns.append((re.compile(r'(ASSET_V\s*=\s*"v=)([A-Za-z0-9_.-]+)(")'),
                     combined, "ASSET_V"))

    changed, stale = 0, []
    for p in files_to_edit():
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        before = text
        for rx, h, rel in patterns:
            def sub(m, h=h):
                # the ASSET_V pattern captures a closing quote as group 3
                tail = m.group(3) if m.lastindex and m.lastindex >= 3 else ""
                have = m.group(2)
                # A page built through a builder's ASSET_V carries the
                # COMBINED hash rather than this file's own. That is correct
                # and must not be rewritten, or the two would fight: the
                # stamper would flip it one way and the next rebuild the
                # other, and the gate would never go green.
                if have in (h, combined):
                    return m.group(0)
                return m.group(1) + h + tail
            text = rx.sub(sub, text)
        if text != before:
            if check:
                stale.append(str(p.relative_to(ROOT)))
            else:
                p.write_text(text, encoding="utf-8")
                changed += 1

    if check:
        if stale:
            print("::error::%d file(s) carry a stale ?v= stamp, so browsers "
                  "will keep serving themselves an old copy:" % len(stale))
            for s in stale[:15]:
                print("    " + s)
            if len(stale) > 15:
                print("    ... and %d more" % (len(stale) - 15))
            print()
            print("Run: python3 scripts/stamp-assets.py")
            return 1
        print("every ?v= stamp matches the file it stamps")
        for rel, h in want.items():
            print("    %-28s %s" % (rel, h))
        return 0

    print("stamped %d file(s)" % changed)
    for rel, h in want.items():
        print("    %-28s %s" % (rel, h))
    return 0


if __name__ == "__main__":
    sys.exit(main())
