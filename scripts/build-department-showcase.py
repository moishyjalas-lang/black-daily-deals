#!/usr/bin/env python3
"""The department showcase - every department, three real deals each.

MJ's design, and the reason for it is a number. Measured 9 Dec 2026:

    beauty  2,697 of 6,629 products  =  40.7% of the whole catalogue

Two in every five products on this site are beauty, and most of those are
wigs from one store. Any homepage that ranks by discount therefore shows
wigs, wigs and more wigs, however good the ranking is. MJ saw it before any
report did: "our whole page is only wigs".

Giving every department the same three slots fixes it by arithmetic rather
than by filtering anyone out:

    3 of 90 slots = 3.3% beauty, down from 40.7%

Nothing is deleted. The shelf is just laid out fairly.

Rules this will not break - the first three are inherited from
build-daily-bests.py, for the same reasons set out there:

  * Amazon items never appear. Their terms do not allow us to store their
    prices or images, and this writes both into a file.
  * A saving is only ever shown when the MERCHANT gave us a was-price above
    the current price. No badge, no struck-through price, nothing claimed
    that we cannot prove.
  * Cards link to our own deal pages, never straight out to an affiliate
    link, so a crawler can walk the site.
  * At most ONE product per store in a card. Without this, beauty would be
    three wigs from the same shop and the fix would not have fixed anything.
  * Written INTO index.html at build time. Everything that arrives by
    JavaScript is invisible to a crawler; this block is not.

Run:  python3 scripts/build-department-showcase.py
"""

import io
import json
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from site_config import ORIGIN           # noqa: E402
import safe_write                        # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "data" / "catalog.json"
CATJS = ROOT / "js" / "catalog.js"
DEPTS = ROOT / "data" / "departments.json"
HUBS = ROOT / "data" / "department-hubs.json"
VERDICTS = ROOT / "data" / "price-verdicts.json"
PAGE = ROOT / "index.html"
OUT_JSON = ROOT / "data" / "department-showcase.json"

BEGIN = "<!-- BEGIN department showcase - scripts/build-department-showcase.py -->"
END = "<!-- END department showcase -->"

PER_DEPT = 3            # MJ's design: three deals per department
MIN_DISCOUNT = 10       # below this, a badge makes a deals site look weak
MAX_PER_STORE = 1       # the anti-wig rule; see the note above


def esc(t) -> str:
    return (str(t).replace("&", "&amp;").replace('"', "&quot;")
            .replace("<", "&lt;").replace(">", "&gt;"))


def slug(t: str, limit: int = 60) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(t or "").lower()).strip("-")[:limit]
    return s.rstrip("-") or "deal"


def dept_names() -> dict:
    """slug -> display name, read from the catalogue config the site uses."""
    src = io.open(CATJS, encoding="utf-8", newline="").read()
    start = src.index("{", src.index("EBF_CATALOG"))
    depth = 0
    for i, ch in enumerate(src[start:], start):
        depth += 1 if ch == "{" else (-1 if ch == "}" else 0)
        if depth == 0:
            break
    cat = json.loads(src[start:i + 1])
    return {c["slug"]: c["name"] for c in cat["cats"]}


def money(v) -> str:
    f = float(v)
    return f"${f:,.0f}" if f == int(f) else f"${f:,.2f}"


def rows_for(items, names, stocked, verdicts) -> dict:
    """Every usable product, bucketed by department."""
    by_dept = {}
    for p in items:
        dept = p.get("category")
        if not dept or dept not in names or not stocked.get(dept):
            continue
        if str(p.get("source", "")).lower() == "amazon":
            continue
        if not p.get("image") or not p.get("title") or not p.get("id"):
            continue
        try:
            price = float(p.get("price") or 0)
            was = float(p.get("original_price") or 0)
            disc = int(p.get("discount") or 0)
        except (TypeError, ValueError):
            continue
        if price <= 0:
            continue
        proven = was > price and disc >= MIN_DISCOUNT
        by_dept.setdefault(dept, []).append({
            "dept": dept,
            "dept_name": names[dept],
            "id": str(p["id"]),
            "title": str(p["title"]),
            "store": str(p.get("store") or ""),
            "price": price,
            "was": was if proven else None,
            "discount": disc if proven else 0,
            "image": str(p["image"]),
            "url": f"/deal/{slug(p['title'])}-{str(p['id'])}",
            # Our OWN recorded price, when we have one. The merchant's
            # "% off" is their arithmetic against their own list price;
            # this line is the only thing on the card we can vouch for.
            "ours": (verdicts.get(str(p["id"])) or {}).get("line") or "",
        })
    return by_dept


def choose(candidates: list, seed: int) -> list:
    """Three for one card: biggest proven savings first, one per store.

    The store cap is relaxed only if the department genuinely cannot fill
    three slots any other way - an empty slot would look broken, and a
    department with one supplier is a fact about the catalogue, not a bug.
    """
    proven = sorted([c for c in candidates if c["discount"]],
                    key=lambda r: (-r["discount"], r["id"]))
    rest = sorted([c for c in candidates if not c["discount"]],
                  key=lambda r: r["id"])
    # Rotate the unproven pool on the date so the card changes day to day.
    if rest:
        n = (seed + len(candidates)) % len(rest)
        rest = rest[n:] + rest[:n]

    out, used = [], {}
    for pool in (proven, rest):
        for c in pool:
            if len(out) >= PER_DEPT:
                break
            if used.get(c["store"], 0) >= MAX_PER_STORE:
                continue
            out.append(c)
            used[c["store"]] = used.get(c["store"], 0) + 1
    # Still short: fill from the same order, store cap relaxed.
    if len(out) < PER_DEPT:
        have = {c["id"] for c in out}
        for c in proven + rest:
            if len(out) >= PER_DEPT:
                break
            if c["id"] not in have:
                out.append(c)
                have.add(c["id"])
    return out[:PER_DEPT]


def pick() -> list:
    items = json.loads(CATALOG.read_text(encoding="utf-8"))
    names = dept_names()
    stocked = json.loads(DEPTS.read_text(encoding="utf-8"))
    hubs = set(json.loads(HUBS.read_text(encoding="utf-8")))
    seed = int(date.today().strftime("%Y%m%d"))

    verdicts = json.loads(VERDICTS.read_text(encoding="utf-8")).get("verdicts", {})
    by_dept = rows_for(items, names, stocked, verdicts)
    cards = []
    for dept, candidates in by_dept.items():
        deals = choose(candidates, seed)
        if len(deals) < PER_DEPT:
            # A card with a hole in it looks broken. Leave the department out
            # and say so, rather than shipping a gap.
            print(f"  skipped {dept}: only {len(deals)} usable deal(s)")
            continue
        cards.append({
            "dept": dept,
            "name": names[dept],
            "href": (f"/deals/{dept}/" if dept in hubs
                     else f"/search?cat={dept}"),
            "deals": deals,
        })
    cards.sort(key=lambda c: c["name"].lower())
    return cards


def card_html(c: dict) -> str:
    # The banner is a collage of the three REAL product photos. No drawn
    # scenes, no stock imagery, nothing generated - every pixel of it is a
    # thing a shopper can actually buy, which is the point of the site.
    imgs = "".join(
        f'<img src="{esc(d["image"])}" alt="" loading="lazy" decoding="async" '
        f'width="200" height="200">'
        for d in c["deals"])

    rows = []
    for d in c["deals"]:
        saving = (f'<span class="ds-save">{d["discount"]}% off</span>'
                  if d["discount"] else "")
        was = f'<s>{money(d["was"])}</s>' if d["was"] else ""
        rows.append(
            f'<a class="ds-row" href="{esc(d["url"])}">'
            f'<img class="ds-thumb" src="{esc(d["image"])}" alt="" '
            f'loading="lazy" decoding="async" width="56" height="56">'
            f'<span class="ds-rowtext">'
            f'<span class="ds-name">{esc(d["title"])}</span>'
            f'<span class="ds-meta">{esc(d["store"])} &middot; '
            f'<b>{money(d["price"])}</b>{was}</span>'
            + (f'<span class="ds-ours">{esc(d["ours"])} &middot; our own record</span>'
               if d["ours"] else "")
            + f'</span>{saving}'
            f'<svg class="ds-go" width="14" height="14" viewBox="0 0 24 24" '
            f'fill="none" stroke="currentColor" stroke-width="2.5" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            f'<polyline points="9 6 15 12 9 18"/></svg></a>')

    return (
        f'<div class="ds-card">'
        f'<a class="ds-banner" href="{esc(c["href"])}" '
        f'aria-label="{esc(c["name"])} deals">'
        f'<span class="ds-collage">{imgs}</span>'
        f'<span class="ds-deptname">{esc(c["name"])}</span>'
        f'</a>'
        f'<div class="ds-rows">{"".join(rows)}</div>'
        f'</div>')


def main() -> int:
    cards = pick()
    if len(cards) < 8:
        print(f"only {len(cards)} departments could fill a card - "
              "index.html left alone")
        return 1

    total = sum(len(c["deals"]) for c in cards)
    block = f"""{BEGIN}
<section class="section dept-showcase" id="dept-showcase" aria-labelledby="ds-h">
  <div class="ds-inner">
    <div class="ds-head">
      <div>
        <h2 class="section-title ds-title" id="ds-h">Best Deals Right Now</h2>
        <p class="ds-sub">Three standout deals from every department, so the
          whole shop is on one page — not just whatever happens to be
          discounted hardest today.</p>
      </div>
      <a class="section-link" href="categories.html">View all deals
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/></svg>
      </a>
    </div>
    <div class="ds-strip">
      <button class="ds-arrow ds-prev" type="button" aria-label="Previous departments" aria-controls="ds-grid" hidden>
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="15 5 8 12 15 19"/></svg>
      </button>
      <div class="ds-grid" id="ds-grid" tabindex="0" role="group" aria-label="Departments, scrolls sideways">
        {"".join(card_html(c) for c in cards)}
      </div>
      <button class="ds-arrow ds-next" type="button" aria-label="More departments" aria-controls="ds-grid" hidden>
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="9 5 16 12 9 19"/></svg>
      </button>
    </div>
    <a class="ds-explore" href="categories.html">Explore all deals
      <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/></svg>
    </a>
  </div>
</section>
{END}"""

    page = io.open(PAGE, encoding="utf-8", newline="").read()
    if BEGIN in page:
        page = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END), block, page,
                      flags=re.S)
    else:
        anchor = "<!-- BEGIN EBF Daily Bests - scripts/build-daily-bests.py -->"
        if anchor not in page:
            print("could not find where to put the showcase - index.html "
                  "left alone")
            return 1
        page = page.replace(anchor, block + "\n" + anchor, 1)

    safe_write.write_text(PAGE, page)
    safe_write.write_text(OUT_JSON,
                          json.dumps(cards, indent=1, ensure_ascii=False) + "\n")
    print(f"{len(cards)} departments, {total} deals written into index.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
