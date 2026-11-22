#!/usr/bin/env python3
"""
Write the department cards into categories.html as real HTML, and list those
departments in sitemap.xml.

Why this exists: categories.html built every card in JavaScript, so the raw
response contained none of the department names. Googlebot does run JavaScript,
but on a slower second pass, and most AI crawlers never run it at all - they
were seeing an empty shell.

Only departments that actually have products are written out. Publishing a
crawlable page for a department with nothing in it just hands search engines a
thin page, so the empty ones stay JavaScript-only until stock arrives.

The markup here matches what cardHTML() in categories.html produces, class for
class, so the showroom design is untouched. JavaScript still replaces these
cards once the real product data loads - it just no longer has to run for the
page to have content.

Run from the repo root:  python3 scripts/build-category-html.py
"""

import io
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "js" / "catalog.js"
DEPTS = ROOT / "data" / "departments.json"
PAGE = ROOT / "categories.html"
SITEMAP = ROOT / "sitemap.xml"
SITE = "https://blackfridaydealseveryday.com"

BEGIN = "<!-- BEGIN generated department cards - scripts/build-category-html.py -->"
END = "<!-- END generated department cards -->"


def esc(t: str) -> str:
    return (str(t).replace("&", "&amp;").replace('"', "&quot;")
            .replace("<", "&lt;").replace(">", "&gt;"))


def esc_attr(t: str) -> str:
    """For href values: & must be escaped, but the rest stays readable."""
    return str(t).replace("&", "&amp;")


def load_catalog() -> dict:
    src = io.open(CATALOG, encoding="utf-8", newline="").read()
    start = src.index("{", src.index("EBF_CATALOG"))
    depth = 0
    for i, ch in enumerate(src[start:], start):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return json.loads(src[start:i + 1])
    raise SystemExit("could not find the EBF_CATALOG object in js/catalog.js")


def card(cat: dict, max_subs: int = 5) -> str:
    """One department card, matching cardHTML() in categories.html."""
    slug = cat["slug"]
    name = cat["name"]
    href = f"search.html?cat={slug}"
    out = ['    <div class="cat-card">']
    if cat.get("img"):
        img = "/" + str(cat["img"]).lstrip("/")
        out.append(
            f'      <a class="cat-photo" href="{href}">'
            f'<img src="{esc(img)}" alt="{esc(name)}" loading="lazy" onerror="this.remove()"></a>'
        )
    out.append('      <div class="cat-body">')
    out.append(f'        <a class="cat-name" href="{href}">')
    if cat.get("ico"):
        out.append(f'          <span class="ico">{cat["ico"]}</span>')
    out.append(f"          <h2>{esc(name)}</h2>")
    out.append("        </a>")
    out.append('        <div class="chips">')
    out.append(f'          <a class="chip all" href="{href}">Shop all</a>')
    for sub in (cat.get("subs") or [])[:max_subs]:
        sub_href = esc_attr(f"{href}&sub={sub.replace(' ', '%20').replace('&', '%26')}")
        out.append(f'          <a class="chip" href="{sub_href}">{esc(sub)}</a>')
    out.append("        </div>")
    out.append("      </div>")
    out.append("    </div>")
    return "\r\n".join(out)


def main() -> int:
    catalog = load_catalog()
    stocked = json.loads(DEPTS.read_text(encoding="utf-8"))
    cats = [c for c in catalog["cats"] if stocked.get(c["slug"])]
    if not cats:
        print("no stocked departments found - nothing written")
        return 1

    cards = "\r\n".join(card(c) for c in cats)
    block = f"{BEGIN}\r\n{cards}\r\n    {END}"

    page = io.open(PAGE, encoding="utf-8", newline="").read()

    # Replace a previous run's block, or fill the empty grid on the first run.
    if BEGIN in page:
        page = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END), block, page, flags=re.S)
    else:
        marker = '<div class="cat-grid" id="catGrid"></div>'
        if marker not in page:
            print("could not find the #catGrid container in categories.html")
            return 1
        page = page.replace(
            marker,
            f'<div class="cat-grid" id="catGrid">\r\n    {block}\r\n  </div>',
            1,
        )

    # The "All categories" strip is populated by JavaScript. Hide it up front so
    # it does not flash as an empty heading before the data arrives.
    page = page.replace('<div class="sec-gap all-cats"></div>',
                        '<div class="sec-gap all-cats" hidden></div>')
    page = page.replace('<div class="sec-head all-cats">',
                        '<div class="sec-head all-cats" hidden>')

    # Stop the first paint from wiping the cards above. renderCats still runs
    # once the real product data has loaded.
    page = page.replace("  renderCats([]);\r\n  loadCats();", "  loadCats();")

    io.open(PAGE, "w", encoding="utf-8", newline="").write(page)

    # Sitemap: the stocked departments, alongside the pages already listed.
    sm = SITEMAP.read_text(encoding="utf-8")
    sm = re.sub(r"\n?\s*<!-- departments -->.*?<!-- /departments -->", "", sm, flags=re.S)
    entries = ["  <!-- departments -->"]
    for c in cats:
        entries.append("  <url>")
        entries.append(f"    <loc>{SITE}/search?cat={c['slug']}</loc>")
        entries.append("    <changefreq>daily</changefreq>")
        entries.append("    <priority>0.8</priority>")
        entries.append("  </url>")
    entries.append("  <!-- /departments -->")
    sm = sm.replace("</urlset>", "\n".join(entries) + "\n</urlset>")
    SITEMAP.write_text(sm, encoding="utf-8")

    print(f"wrote {len(cats)} department cards: " + ", ".join(c["slug"] for c in cats))
    print(f"sitemap now lists {sm.count('<loc>')} URLs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
