#!/usr/bin/env python3
"""Build the sitemap index and its children. Single owner of the sitemap.

WHY THIS REPLACES WHAT WAS HERE
-------------------------------
The sitemap used to be patched in place by two different build scripts, each
regex-replacing its own marked block inside one flat sitemap.xml. That worked,
but it had four problems:

  1. NO <lastmod>. Google uses lastmod when it is consistently accurate, and
     ignores <changefreq> and <priority> entirely -- which were the only two
     hints the old sitemap carried. So the file was all decoration and no
     signal.
  2. ONE FLAT FILE. With ~1,500 URLs of three very different kinds in one
     sitemap, Search Console reports a single indexed-vs-submitted ratio. That
     number cannot answer the only question that matters for this site: are the
     editorial pages getting indexed while the feed-built deal pages are not?
     Split by type and the report answers it directly.
  3. NOINDEX PAGES COULD BE LISTED. Nothing checked. Asking Google to crawl a
     page that then says "do not index me" is a contradictory signal and wastes
     the crawl.
  4. TWO WRITERS, NO OWNER. Either script could clobber the other's work if the
     markers drifted.

This script scans what is actually on disk, reads each page's own robots meta,
and writes the whole set. It is the only thing that writes a sitemap.

HONEST lastmod
--------------
A lastmod that moves on every build is worse than none: Google learns to
distrust it. So this fingerprints each page with the volatile parts stripped
(asset version strings, build stamps, generated timestamps) and keeps the
PREVIOUS date whenever the fingerprint is unchanged. The date moves only when
the page's real content moves. State lives in data/sitemap-state.json.

Run it last, after the page builders.

USAGE
    python3 scripts/build-sitemap.py
    python3 scripts/build-sitemap.py --check   # report, write nothing
"""
from __future__ import annotations

import hashlib
import io
import json
import pathlib
import re
import sys
from datetime import date

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from site_config import ORIGIN  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
SITE = ORIGIN
STATE = ROOT / "data" / "sitemap-state.json"

# A sitemap may hold 50,000 URLs; we are far under, so one child per type.
CHILDREN = {
    "sitemap-main.xml": "the pages a person would call the site",
    "sitemap-hubs.xml": "department and seasonal hubs: original writing plus "
                        "server-rendered listings. These are the pages the "
                        "search plan is betting on, so their indexed-count is "
                        "tracked apart from everything else.",
    "sitemap-guides.xml": "original editorial: the pages we want judged",
    "sitemap-deals.xml": "live deal pages built from merchant feeds",
}

# Pages that exist but should never be in a sitemap, whatever their robots tag:
# internal tools, and endpoints that are not content.
NEVER = {
    "hq.html", "profile.html", "alerts.html", "404.html",
}

# Volatile strings. If these are the only difference between two builds, the
# page has not really changed and its lastmod must not move.
VOLATILE = [
    re.compile(r"\?v=[0-9a-z]+", re.I),                  # asset cache-busting
    re.compile(r"\d{4}-\d{2}-\d{2}T[\d:.]+Z?"),          # ISO timestamps
    re.compile(r"\d{4}-\d{2}-\d{2}"),                    # plain dates
    re.compile(r"Updated[^<\n]{0,40}", re.I),            # "Updated 27 November"
    re.compile(r"<!--.*?-->", re.S),                     # build comments
]


def fingerprint(html: str) -> str:
    s = html
    for pat in VOLATILE:
        s = pat.sub("", s)
    s = re.sub(r"\s+", " ", s)
    return hashlib.sha256(s.encode("utf-8", "ignore")).hexdigest()[:16]


def is_noindex(html: str) -> bool:
    m = re.search(r'<meta\s+name=["\']robots["\'][^>]*content=["\']([^"\']*)',
                  html, re.I)
    return bool(m) and "noindex" in m.group(1).lower()


def canonical_of(html: str) -> str | None:
    m = re.search(r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)',
                  html, re.I)
    return m.group(1).strip() if m else None


def url_for(path: pathlib.Path) -> str:
    """The clean URL a file is served at. The site strips .html via _redirects."""
    rel = path.relative_to(ROOT).as_posix()
    if rel == "index.html":
        return f"{SITE}/"
    if rel.endswith("/index.html"):
        return f"{SITE}/{rel[:-len('/index.html')]}/"
    if rel.endswith(".html"):
        return f"{SITE}/{rel[:-5]}"
    return f"{SITE}/{rel}"


# --------------------------------------------------------------------------
# Would this deal page still be here after its deal ends?
# --------------------------------------------------------------------------
# Imported from build-ended-pages.py rather than re-implemented, deliberately:
# if the keep rule ever changes, the sitemap must change with it in the same
# commit. A second copy of this rule is how the two drifted apart in the first
# place.
_worth_keeping = None


def will_outlive_its_deal(path: pathlib.Path) -> bool:
    """True if build-ended-pages.py would leave a page at this URL."""
    global _worth_keeping
    if _worth_keeping is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "_bep", str(pathlib.Path(__file__).resolve().parent /
                        "build-ended-pages.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _worth_keeping = mod.worth_keeping
    # The product id is the trailing token of the filename.
    stem = path.stem
    m = re.search(r"-([A-Za-z]?[0-9][\w]*)$", stem)
    if not m:
        return True          # cannot tell -> submit, same fail-safe as upstream
    return bool(_worth_keeping(m.group(1)))


def collect() -> dict[str, list[tuple[str, str]]]:
    """Returns child filename -> list of (url, fingerprint), noindex excluded."""
    groups: dict[str, list[tuple[str, str]]] = {k: [] for k in CHILDREN}
    skipped_noindex = 0
    skipped_canon = 0

    def consider(f: pathlib.Path, bucket: str) -> None:
        nonlocal skipped_noindex, skipped_canon
        try:
            html = io.open(f, encoding="utf-8", errors="ignore").read()
        except OSError:
            return
        if is_noindex(html):
            skipped_noindex += 1
            return
        url = url_for(f)
        canon = canonical_of(html)
        # A page whose canonical points elsewhere is asking not to be the
        # indexed copy. Listing it would contradict its own tag.
        if canon and canon.rstrip("/") != url.rstrip("/"):
            skipped_canon += 1
            return
        groups[bucket].append((url, fingerprint(html)))

    for f in sorted(ROOT.glob("*.html")):
        if f.name in NEVER:
            continue
        consider(f, "sitemap-main.xml")

    for f in sorted((ROOT / "guides").glob("*.html")):
        consider(f, "sitemap-guides.xml")

    # Top-level directories that are ordinary pages rather than hubs.
    for name in ("about",):
        f = ROOT / name / "index.html"
        if f.exists():
            consider(f, "sitemap-main.xml")

    # Seasonal hubs in their own top-level directory (black-friday, and
    # cyber-monday/prime-day when they come).
    for f in sorted(ROOT.glob("*/index.html")):
        # "showroom" is deliberate: it is a pitch page with no canonical and
        # it has never been in the sitemap. Quietly starting to submit it now
        # would be a decision, not a fix, so it stays out and stays unchanged.
        if f.parent.name in {"deal", "deals", "guides", "data", "js", "css",
                             "assets", "scripts", "claude", "docs", "supabase",
                             "ended", "showroom", "about"}:
            continue
        consider(f, "sitemap-hubs.xml")

    # Department hubs, one level deeper: /deals/<department>/
    for f in sorted(ROOT.glob("deals/*/index.html")):
        consider(f, "sitemap-hubs.xml")

    # Product-type pages, same depth: /type/<slug>/. These are the pages that
    # answer "click crib, see our best crib", and they are the closest thing
    # this site has to the search a shopper actually types. The /type/ index
    # itself is picked up by the top-level glob above.
    for f in sorted(ROOT.glob("type/*/index.html")):
        consider(f, "sitemap-hubs.xml")

    # Deals are the one page type we knowingly destroy. build-ended-pages.py
    # keeps a page alive after a deal ends ONLY when worth_keeping() says we
    # hold price history of our own for it; everything else is allowed to
    # 404. So submitting every deal page meant promising Google thousands of
    # URLs we had already decided to delete.
    #
    # Measured on 14 Dec 2026, when Search Console started reporting mass
    # 404s: of 5,349 deal URLs in the sitemap, 4,124 (77%) were destined to
    # 404 the moment their product left the feed. Two parts of this repo held
    # opposite opinions about the same URL, and Google was told the wrong one.
    #
    # One rule now owns it. A deal is submitted only if we have committed to
    # keeping a page there. The rest still exist and are still reachable by
    # crawling the hubs -- we simply stop advertising a page with a known
    # expiry date.
    submitted = doomed = 0
    for f in sorted((ROOT / "deal").glob("*.html")):
        if not will_outlive_its_deal(f):
            doomed += 1
            continue
        submitted += 1
        consider(f, "sitemap-deals.xml")

    print(f"  excluded {skipped_noindex} noindex page(s) "
          f"and {skipped_canon} page(s) whose canonical points elsewhere")
    print(f"  deals: submitted {submitted}, held back {doomed} that would "
          f"404 when the deal ends")
    return groups


def main() -> int:
    check_only = "--check" in sys.argv
    print("Scanning pages on disk...")
    groups = collect()

    try:
        prev = json.loads(STATE.read_text(encoding="utf-8")).get("pages", {})
    except (OSError, ValueError):
        prev = {}
    today = date.today().isoformat()

    state: dict[str, dict[str, str]] = {}
    moved = unchanged = 0
    for urls in groups.values():
        for url, fp in urls:
            was = prev.get(url)
            if was and was.get("fp") == fp:
                state[url] = was                      # keep the original date
                unchanged += 1
            else:
                state[url] = {"fp": fp, "lastmod": today}
                moved += 1

    print(f"  {moved} page(s) new or changed, {unchanged} unchanged "
          f"(their lastmod is left alone, so the signal stays trustworthy)")

    written = []
    for child, purpose in CHILDREN.items():
        urls = groups[child]
        if not urls:
            continue
        # "--" is not legal inside an XML comment. A sitemap that fails to
        # parse is worse than no sitemap, so sanitise rather than trust.
        safe = purpose.replace("--", "-")
        lines = ['<?xml version="1.0" encoding="UTF-8"?>',
                 f"<!-- {safe} -->",
                 '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
        for url, _ in urls:
            lines.append(f"  <url><loc>{url}</loc>"
                         f"<lastmod>{state[url]['lastmod']}</lastmod></url>")
        lines.append("</urlset>")
        body = "\n".join(lines) + "\n"
        if not check_only:
            (ROOT / child).write_text(body, encoding="utf-8")
        written.append((child, len(urls)))

    idx = ['<?xml version="1.0" encoding="UTF-8"?>',
           "<!-- Sitemap index. Split by page type on purpose: Search Console",
           "     reports indexed-vs-submitted per child, which is the only way",
           "     to see whether the editorial pages are being indexed while the",
           "     feed-built deal pages are not. -->",
           '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for child, _ in written:
        idx.append(f"  <sitemap><loc>{SITE}/{child}</loc>"
                   f"<lastmod>{today}</lastmod></sitemap>")
    idx.append("</sitemapindex>")

    if not check_only:
        (ROOT / "sitemap.xml").write_text("\n".join(idx) + "\n", encoding="utf-8")
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps({"pages": state}, indent=0, sort_keys=True)
                         + "\n", encoding="utf-8")

    total = sum(n for _, n in written)
    print()
    for child, n in written:
        print(f"  {child:24} {n:5} URLs")
    print(f"  {'sitemap.xml (index)':24} {len(written):5} children, {total} URLs total")
    if check_only:
        print("\n--check: nothing was written.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
