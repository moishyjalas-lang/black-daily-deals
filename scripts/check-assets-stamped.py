#!/usr/bin/env python3
"""
Refuse a page that loads a shared script or stylesheet with no ?v= stamp.

Why this exists
---------------
24 Dec. Hours after fixing six scripts that were frozen in every returning
visitor's browser -- and after making stamp-assets.py discover every js and
css file automatically so a file could never be forgotten again -- I added
js/everyday.js to the home page as:

    <script src="/js/everyday.js"></script>

with no ?v= at all. The stamper REWRITES an existing stamp; it cannot add
one that was never there. So the new file was discovered, hashed, reported
as covered, and still shipped with no cache-busting whatsoever. Every
visitor who loaded it once would have kept that copy forever, and the next
fix to it would have reached nobody -- the exact failure the whole stamping
system exists to prevent, reintroduced by hand in the same night.

stamp-assets.py --check compares the stamps that EXIST. This asks the other
question: is one missing. Two different faults, two checks.

Scope is deliberately narrow: our own /js/ and /css/ files, which are the
ones that change. Third-party and CDN URLs are left alone -- their caching
is theirs to manage.
"""

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

# the folders of built pages a shopper can actually land on
SEARCH = ["*.html", "deals/**/*.html", "type/**/*.html", "compare/**/*.html",
          "guides/**/*.html", "about/**/*.html", "black-friday/**/*.html",
          "plans/**/*.html", "beauty/**/*.html", "showroom/**/*.html",
          "glitch/**/*.html"]
SKIP_DIRS = {"node_modules", ".git", "claude", "preview", "build", "local-bot"}

# our own shared assets, in a src= or href=
ASSET = re.compile(r'''(?:src|href)\s*=\s*["'](/?(?:js|css)/[A-Za-z0-9._\-]+\.(?:js|css))([^"']*)["']''')

# A handful of files are deliberately unstamped because a browser must be
# able to fetch them by a fixed name. Keep this list tiny and say why.
ALLOWED_BARE = {
    "js/sw.js",              # a service worker is registered by exact URL
    "js/service-worker.js",
}


def main():
    seen = set()
    bad = []
    checked = 0
    for pattern in SEARCH:
        for p in ROOT.glob(pattern):
            if not p.is_file() or p in seen:
                continue
            if set(p.relative_to(ROOT).parts) & SKIP_DIRS:
                continue
            seen.add(p)
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            checked += 1
            for path, query in ASSET.findall(text):
                rel = path.lstrip("/")
                if rel in ALLOWED_BARE:
                    continue
                if "?v=" in query:
                    continue
                bad.append((str(p.relative_to(ROOT)), path))

    if bad:
        # one line per distinct asset, with how many pages carry it
        byasset = {}
        for page, asset in bad:
            byasset.setdefault(asset, []).append(page)
        print("  ! shared assets loaded with NO ?v= stamp:")
        for asset, pages in sorted(byasset.items(), key=lambda kv: -len(kv[1])):
            print("  !   %-34s on %d page(s), e.g. %s"
                  % (asset, len(pages), pages[0]))
        print("  ! A file with no stamp is cached by a browser forever, so the")
        print("  ! next fix to it reaches nobody who has already visited.")
        print("  ! stamp-assets.py rewrites an existing stamp; it cannot add a")
        print("  ! missing one. Write the tag as src=\"/js/thing.js?v=0\" and the")
        print("  ! stamper will fill in the real hash from then on.")
        return 1

    print("  all %d page(s) stamp every shared script and stylesheet they load"
          % checked)
    return 0


if __name__ == "__main__":
    sys.exit(main())
