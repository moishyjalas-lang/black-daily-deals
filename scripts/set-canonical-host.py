#!/usr/bin/env python3
"""Make every hand-written page agree with site.canonical_origin.

WHY THIS EXISTS

The generated pages -- deal pages, department hubs, guides, sitemaps, feeds --
all build their URLs from scripts/site_config.py, so they follow the setting on
their own. The hand-written pages do not: index.html, categories.html,
privacy.html and the rest carry their canonical tag as literal text.

That split is how a site ends up telling Google two different stories. A
department hub whose canonical says www, linked from a homepage whose canonical
says the bare domain, is worse than either choice made consistently.

So this script is the other half of the switch. Change
site.canonical_origin in data/config.json, run this, rebuild, and every page
agrees.

WHAT IT TOUCHES
  the hand-written .html pages   canonical, og:url, twitter:url
  robots.txt                     the Sitemap: line
  llms.txt                       every absolute link
  _headers                       any absolute link

WHAT IT DELIBERATELY DOES NOT TOUCH
  data/indexnow-state.json and data/sitemap-state.json record which URLs were
  last submitted to search engines. They are history, not configuration, and
  rewriting them would claim we had submitted URLs we never sent. After a real
  host change they should be emptied instead, so every page is submitted afresh
  under the new host -- which is the point of a host change.

It is idempotent: running it twice changes nothing the second time.
"""
import io
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from site_config import ORIGIN  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent

# Both hosts serve the site, so either may be the one currently written down.
HOSTS = (
    "https://www.blackfridaydealseveryday.com",
    "https://blackfridaydealseveryday.com",
)

TEXT_FILES = ["robots.txt", "llms.txt", "_headers"]


def rewrite(path: pathlib.Path) -> int:
    """Point every absolute self-link at ORIGIN. Returns how many changed."""
    try:
        src = io.open(path, encoding="utf-8", newline="").read()
    except OSError:
        return 0
    out = src
    for host in HOSTS:
        if host == ORIGIN:
            continue
        # Only our own host, and only where a URL follows -- never a bare
        # mention inside prose.
        out = re.sub(re.escape(host) + r"(?=[/\"'\s>]|$)", ORIGIN, out)
    if out == src:
        return 0
    io.open(path, "w", encoding="utf-8", newline="").write(out)
    return sum(1 for a, b in zip(src.split("\n"), out.split("\n")) if a != b) or 1


def main() -> int:
    print(f"canonical origin: {ORIGIN}\n")
    touched = []

    for p in sorted(ROOT.glob("*.html")):
        n = rewrite(p)
        if n:
            touched.append((p.name, n))

    for rel in TEXT_FILES:
        n = rewrite(ROOT / rel)
        if n:
            touched.append((rel, n))

    if not touched:
        print("  every file already agrees -- nothing to change")
    else:
        for name, n in touched:
            print(f"  {name:28} {n} line(s)")

    # Say plainly what still has to happen; a half-done host change is the
    # failure mode this whole script exists to prevent.
    print("\nstill to do by hand after a host change:")
    print("  1. rebuild:  build-deal-pages, build-department-hubs, build-guides,")
    print("     build-category-html, build-feeds, build-sitemap")
    print("  2. empty data/indexnow-state.json and data/sitemap-state.json so")
    print("     every URL is submitted again under the new host")
    print("  3. in Cloudflare, 301 the other host to this one")
    print("  4. add the new host as a property in Google Search Console and")
    print("     use its Change of Address tool")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
