#!/usr/bin/env python3
"""Open every page on the site and report everything wrong with it.

MJ, 20 Dec: "is it possible you can make like agents go out, tons of agents
to scan every page of the website, and if they can find anything... any
mistake or any button or anything goes to old page". And then, when offered
a screenshot-comparison approach: "No, no, no, I don't want that. I want
him to understand what we want... You know what we're looking for, right?"

So this is not a diff against a reference screenshot. It is his rulebook,
written down, checked against all 10,000 pages.

THE RULEBOOK, IN HIS WORDS

  dead links          a link to a page that does not exist
  old pages           a shelf link still going to /search instead of the
                      new design
  old badges          "the old Blackbuster thing instead of the ones we
                      made now" -- Doorbusters, or a tier name he retired
  broken pictures     an <img> pointing at a file that is not there
  empty shelves       a page that promises deals and has none
  duplicates          two departments or shelves that are the same thing
                      under two names, like the gift cards he found
  black panels        "our rule about tint" -- a solid dark fill where the
                      showroom should show through
  broken pieces       a button, pin or filter that does nothing when tapped

The last one needs a real browser and lives in crawl-site-clicks.py; this
pass is static, so it can cover every page in seconds rather than days.

    python3 scripts/crawl-site.py              # everything
    python3 scripts/crawl-site.py --only deals # one folder
"""
from __future__ import annotations

import html as _html
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", "node_modules", "showroom", "preview", ".github"}

# Tier names MJ retired. "Doorbusters" is dead by his own decision -- nobody
# understands it -- and anything still printing it is a page built before
# the four pins existed.
RETIRED = re.compile(r"\bdoorbuster", re.I)

# A near-black fill. His rule: surfaces are see-through so the scenery shows,
# with glowing gold doing the work. A solid dark panel is a bug, not a style.
DARK_FILL = re.compile(
    r"background(?:-color)?\s*:\s*(#(?:0[0-9a-f]|1[0-9a-f]|2[0-2])[0-9a-f]{4}\b"
    r"|#(?:0|1|2)[0-9a-f]{2}\b|rgba?\(\s*(?:[0-9]|[1-3][0-9])\s*,\s*(?:[0-9]|[1-3][0-9])"
    r"\s*,\s*(?:[0-9]|[1-3][0-9])\s*(?:,\s*(?:1|0?\.[89][0-9]*)\s*)?\))", re.I)

STYLE = re.compile(r"<style\b[^>]*>(.*?)</style>", re.S | re.I)


def _rules(sheet: str):
    """(selector, body) for each innermost rule, in one linear pass."""
    for chunk in sheet.split("}"):
        sel, brace, body = chunk.rpartition("{")
        if brace:
            # the selector is what follows the previous rule or @-block opener
            yield sel.rsplit("{", 1)[-1].strip(), body


LINK = re.compile(r'href="([^"#?]+)', re.I)
IMG = re.compile(r'<img[^>]+src="([^"]+)"', re.I)


def pages() -> list[Path]:
    out = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for f in filenames:
            if f.endswith(".html"):
                out.append(Path(dirpath) / f)
    return sorted(out)


def url_for(p: Path) -> str:
    rel = p.relative_to(ROOT).as_posix()
    if rel.endswith("/index.html"):
        return "/" + rel[: -len("index.html")]
    if rel == "index.html":
        return "/"
    return "/" + rel


def exists(link: str) -> bool:
    """Does this internal link land on a file we actually ship?"""
    path = unquote(urlparse(link).path)
    if not path.startswith("/"):
        return True            # relative or external; not ours to judge
    rel = path.lstrip("/")
    if rel == "":
        return (ROOT / "index.html").exists()
    cand = [ROOT / rel, ROOT / rel / "index.html", ROOT / (rel + ".html")]
    return any(c.exists() for c in cand)


def main() -> int:
    only = None
    if "--only" in sys.argv:
        only = sys.argv[sys.argv.index("--only") + 1]

    all_pages = pages()
    if only:
        all_pages = [p for p in all_pages if only in p.relative_to(ROOT).as_posix()]

    faults: dict[str, list] = defaultdict(list)
    titles: dict[str, list] = defaultdict(list)
    checked = 0

    for p in all_pages:
        try:
            doc = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        checked += 1
        url = url_for(p)

        # Strip scripts and comments BEFORE looking for anything.
        #
        # The first run reported 18 broken pictures, 241 retired badges and
        # 136 black panels. Every one was this: an <img> inside a JavaScript
        # template literal, the word "Doorbuster" inside a CSS comment I
        # wrote explaining where the pins went, and a dark fill on a search
        # INPUT. A crawler that reports a comment as a fault is worse than
        # no crawler, because its real findings stop being read.
        visible = doc
        if "<script" in doc:
            visible = re.sub(r"<script\b.*?</script>", " ", visible, flags=re.S | re.I)
        if "<!--" in visible:
            visible = re.sub(r"<!--.*?-->", " ", visible, flags=re.S)
        if "/*" in visible:
            visible = re.sub(r"/\*.*?\*/", " ", visible, flags=re.S)
        # The page's own styles sit in a <style> block; comments in the
        # builder discuss black panels at length and must not be mistaken
        # for one. Strip comments before the tint check.
        css = visible

        for link in set(LINK.findall(visible)):
            if link.startswith(("http", "mailto:", "tel:", "javascript:", "//")):
                continue
            if not exists(link):
                faults["dead link"].append((url, link))

        # A shelf link that still goes to the old search page, where a real
        # page exists. This is the one MJ hit: "when I go into a shelf, I
        # get back to the old version of the website."
        for m in re.finditer(r'href="/search\?cat=([a-z0-9\-]+)&(?:amp;)?sub=([^"]+)"', visible):
            dept, sub = m.group(1), unquote(m.group(2).replace("&amp;", "&"))
            slug = re.sub(r"[^a-z0-9]+", "-", sub.lower()).strip("-")
            if (ROOT / "deals" / dept / slug / "index.html").exists():
                faults["old page link"].append((url, f"{dept}/{sub}"))

        if RETIRED.search(visible):
            faults["retired badge"].append((url, "Doorbuster"))

        for src in set(IMG.findall(visible)):
            if src.startswith(("http", "data:", "//")) or "${" in src:
                continue
            clean = unquote(src.split("?")[0])
            # A relative src is relative to the PAGE, not to the site root.
            # Resolving every one against the root called ../assets/logo
            # broken on five guide pages where it resolves perfectly.
            target = ((ROOT / clean.lstrip("/")) if clean.startswith("/")
                      else (p.parent / clean))
            try:
                if not target.resolve().exists():
                    faults["broken picture"].append((url, src))
            except OSError:
                faults["broken picture"].append((url, src))

        # A deals page that promises products and shows none. Only pages
        # that carry the grid are judged; an article has no business having
        # product cards.
        if 'id="deals"' in visible and 'class="card' not in visible:
            amazon_will_fill = 'data-dept=' in doc
            if not amazon_will_fill:
                faults["empty shelf"].append((url, "grid with no cards"))

        # His tint rule is about SURFACES -- cards, panels, sections -- not
        # about form fields. His own note says so: "the small pills, inputs
        # and checkboxes are not the boxes MJ means". Only a rule whose
        # selector names a surface is judged.
        #
        # 31 Dec: this used to run the pattern ([^{}]+)\{ over the WHOLE page.
        # On a page with a long stretch of text and no brace, every starting
        # character rescans to the end -- quadratic. /deals/home/ took 59
        # seconds on its own, and the nightly crawl hit its 45-minute limit
        # every night from at least 25 Dec, so the click check after it
        # never ran once. Styles live in <style> blocks; only those are read,
        # one rule at a time, in a single pass.
        sheets = " ".join(STYLE.findall(css))
        for sel, body in (_rules(sheets) if DARK_FILL.search(sheets) else []):
            if not DARK_FILL.search(body):
                continue
            if re.search(r"\b(input|select|textarea|option|::?(placeholder|webkit))", sel, re.I):
                continue
            # A backdrop's whole job is to dim what is behind it, and a video
            # poster sits under the footage. Neither is the black slab over
            # the scenery that MJ's rule is about.
            if re.search(r"(overlay|backdrop|scrim|-vid\b|poster)", sel, re.I):
                continue
            if re.search(r"\.(card|panel|tile|grid|shelf|box|pane|strip|hero|section|modal|sheet)\b", sel, re.I):
                faults["black panel"].append((url, f"{sel[:40]} -> {DARK_FILL.search(body).group(1)}"))

        # An expired deal keeps a tombstone page so an old link does not
        # 404, and every one carries noindex. Two of them for the same
        # product under two merchant ids is not a duplicate anyone sees or
        # that Google counts -- 60 were reported before this check, all
        # harmless, which is exactly the noise that stops a report being read.
        t = None if "noindex" in visible else re.search(
            r"<title>(.*?)</title>", visible, re.S)
        if t:
            titles[_html.unescape(t.group(1)).strip().lower()].append(url)

    # Two DEPARTMENTS or shelves for the same thing. This is the duplicate
    # MJ actually meant -- "you have gift cards and coupons? You have gift
    # cards" -- and the page-title check above does not see it, because each
    # department has exactly one page. Judged on the words of the name, so
    # "Small Kitchen Appliances" under both Home and Appliances is caught.
    try:
        sys.path.insert(0, str(ROOT / "scripts"))
        from category_tree import TREE

        def words(name):
            stop = {"and", "the", "of", "for", "a", "&"}
            return frozenset(w for w in re.findall(r"[a-z]+", name.lower())
                             if w not in stop)

        seen_depts = {}
        for d in TREE:
            key = words(d["name"])
            if key and key in seen_depts:
                faults["duplicate department"].append(
                    (f"/deals/{d['slug']}/", f"same as /deals/{seen_depts[key]}/"))
            seen_depts[key] = d["slug"]

        shelf_homes = defaultdict(list)
        for d in TREE:
            for sh in d["subcategories"]:
                key = words(sh["name"])
                if key:
                    shelf_homes[key].append(f"{d['slug']}/{sh['slug']}")
        for key, homes in shelf_homes.items():
            if len(homes) > 1:
                faults["duplicate shelf"].append(
                    (f"/deals/{homes[0]}/", "also at " + ", ".join(homes[1:])))
    except Exception as exc:
        faults["duplicate department"].append(("(tree)", f"could not read: {exc}"))

    # Two pages claiming to be the same thing. This is how MJ found the
    # gift cards: "you have gift cards and coupons? You have gift cards."
    for t, urls in titles.items():
        if len(urls) > 1 and "deal" in t:
            faults["duplicate page"].append((urls[0], f"{len(urls)} pages titled '{t[:48]}'"))

    print(f"crawled {checked:,} pages\n")
    order = ["dead link", "old page link", "broken picture", "empty shelf",
             "retired badge", "duplicate department", "duplicate shelf",
             "duplicate page", "black panel"]
    total = 0
    for kind in order:
        hits = faults.get(kind, [])
        if not hits:
            print(f"  OK     {kind}")
            continue
        total += len(hits)
        print(f"  FOUND  {kind}: {len(hits)}")
        for where, what in hits[:6]:
            print(f"           {where}  ->  {what}")
        if len(hits) > 6:
            print(f"           ... and {len(hits) - 6} more")

    out = ROOT / "data" / "crawl-report.json"
    out.write_text(json.dumps(
        {"pages": checked, "faults": {k: v for k, v in faults.items()}},
        indent=1), encoding="utf-8")
    print(f"\n{total} fault(s) across {checked:,} pages")
    print(f"full list in {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
