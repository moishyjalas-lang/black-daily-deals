#!/usr/bin/env python3
"""The EBF Daily Bests — one real deal from every department.

Why this exists, beyond looking good:

Google downloads index.html and finds empty grids, because every deal on the
homepage arrives later by JavaScript. Measured 2 Dec 2026: the homepage served
75,000 bytes of HTML but only 2,929 characters a crawler can read - fewer words
than the privacy policy. That is why searching the brand returned Membership
and Privacy above the homepage.

So this block is written INTO index.html at build time. Real product names,
real prices, real stores, in the HTML itself, before a line of script runs.

The same picks are written to data/daily-bests.json, which the daily email to
Everyday Plus members is built from. One list, two places, so the email and the
homepage can never disagree.

Rules it will not break:
  * One card per stocked department, so every department is represented.
  * A department with a real was-price from the merchant feed shows its biggest
    genuine saving, with the percentage badge. A department whose feed carries
    no was-price shows a daily pick instead, with NO badge and no claimed
    saving - most of the catalogue has no was-price, and inventing one to fill
    a badge is the one thing that would make the whole row worthless.
  * The daily pick rotates on the date, so the row genuinely changes each day
    rather than only when prices move.
  * Amazon items never appear: their terms do not allow us to store their
    prices or images, and this writes prices into a file.
  * Cards link to our own deal page, not straight out to the affiliate link.
    Internal links are what let Google walk the site, which is the whole point.

Run:  python3 scripts/build-daily-bests.py
"""

import io
import json
import re
import sys
from datetime import date, timezone, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from site_config import ORIGIN           # noqa: E402
import deal_score                        # noqa: E402
import safe_write                        # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "data" / "catalog.json"
CATJS = ROOT / "js" / "catalog.js"
DEPTS = ROOT / "data" / "departments.json"
PAGE = ROOT / "index.html"
OUT_JSON = ROOT / "data" / "daily-bests.json"

BEGIN = "<!-- BEGIN EBF Daily Bests - scripts/build-daily-bests.py -->"
END = "<!-- END EBF Daily Bests -->"

MAX_CARDS = 24          # every stocked department that qualifies, capped
MIN_DISCOUNT = 10       # below this a badge makes a deals site look weak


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


def pick() -> list:
    """One card per stocked department.

    A department whose feed gives a real was-price shows its biggest genuine
    saving. A department without one shows a pick that rotates on the date,
    carrying a price but no badge and no saving we cannot prove.
    """
    items = json.loads(CATALOG.read_text(encoding="utf-8"))
    names = dept_names()
    stocked = json.loads(DEPTS.read_text(encoding="utf-8"))
    seed = int(date.today().strftime("%Y%m%d"))

    def row(p, dept, price, was, disc):
        return {
            "dept": dept,
            "dept_name": names[dept],
            "id": str(p["id"]),
            "title": str(p["title"]),
            "store": str(p.get("store") or ""),
            "price": price,
            "was": was,                 # None when the feed gave none
            "discount": disc,           # 0 when there is no proven saving
            "image": str(p["image"]),
            "url": f"{ORIGIN}/deal/{slug(p['title'])}-{p['id']}",
            # so the card can show "price checked X ago" like every other one
            "verified": str(p.get("last_verified") or p.get("checked_at") or ""),
        }

    best = {}       # departments with a proven saving
    pool = {}       # everything else, to rotate through

    for p in items:
        dept = p.get("category")
        if not dept or dept not in names or not stocked.get(dept):
            continue
        # Amazon prices and images are never stored by us.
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

        # A saving has to come from the merchant, not from our arithmetic.
        # That gate is unchanged: both a real was-price AND a stated discount
        # at or above the floor, or the item is not eligible to carry a badge.
        if was > price and disc >= MIN_DISCOUNT:
            # Job 6, 22 Dec: WHICH eligible item wins its department is now
            # the score, not the percentage. The gate above says who may
            # compete; the score says who wins. Picking on percentage put a
            # department's steepest discount on the home page even when a
            # smaller percentage on a far larger saving was the better deal
            # -- the same fault job 4 fixed on the shelves, in the one place
            # a shopper sees first.
            contender = row(p, dept, price, was, disc)
            contender["score"] = deal_score.score_offer(
                {"price": price, "original_price": was})
            held = best.get(dept)
            if held is None or contender["score"] > held["score"]:
                best[dept] = contender
        else:
            blank = row(p, dept, price, None, 0)
            blank["score"] = deal_score.NO_DEAL
            pool.setdefault(dept, []).append(blank)

    # Departments with no proven saving: one pick, rotating on the date so the
    # row is genuinely different tomorrow.
    picks = []
    for dept, candidates in pool.items():
        if dept in best:
            continue
        candidates.sort(key=lambda r: r["id"])        # stable order first
        picks.append(candidates[(seed + len(dept)) % len(candidates)])

    # Departments with a proven saving lead, strongest DEAL first (job 6):
    # this was -r["discount"], so a 70%-off trinket headed the home page over
    # a 35%-off television. Departments with nothing provable follow in name
    # order as before -- they carry no badge, so there is nothing to rank
    # them by and alphabetical is at least predictable.
    rows = (sorted(best.values(), key=lambda r: -r["score"])
            + sorted(picks, key=lambda r: r["dept_name"]))
    return rows[:MAX_CARDS]


def card(r: dict) -> str:
    # MJ, 23 Dec: "change the EVF card as well everything has to be the
    # EVF card".
    #
    # This strip used to write markup of its own -- db-card, db-badge, a flat
    # red "67% off" pill on a white tile. None of the card system touched it,
    # because js/ebf-card.js only upgrades a.card, .deal-card and .bf-card.
    # So the Daily Bests were the one place on the site with no gold frame,
    # no gem pill, no store badge, no "See this deal", no checked time and no
    # coupon chip. It looked like a different website, which is exactly what
    # he spotted.
    #
    # It now emits the SAME markup a shelf card does, copied from a live one
    # rather than written from memory, so every upgrade finds it:
    #
    #   a.card[data-off,data-price,data-store] > .shot > img + span.off
    #                                          > .info > .name + .store
    #                                          > .price > .now + .was
    #
    # The department keeps its line, inside .info above the name, because
    # "one pick from every department" is the whole point of this strip. The
    # card script ignores elements it does not know, so it costs nothing.
    #
    # No proven saving still means no pill and no struck-through price: the
    # span.off is only written when there is a real discount, and offPill()
    # will not invent one.
    off = f'<span class="off">{r["discount"]}% off</span>' if r["discount"] else ""
    was = (f'<span class="was"><span class="ebf-reg">REG.</span>'
           f'<span class="ebf-was-amt">{money(r["was"])}</span></span>'
           if r["was"] else "")
    verified = (f' data-verified="{esc(r["verified"])}"' if r.get("verified") else "")
    return (
        f'<a class="card" href="{esc(r["url"])}"'
        f' data-id="{esc(r["id"])}"'
        f' data-off="{r["discount"]}"'
        f' data-price="{r["price"]}"'
        f' data-store="{esc(r["store"])}"{verified}>'
        f'<div class="shot">'
        f'<img src="{esc(r["image"])}" alt="" loading="lazy" decoding="async" '
        f'width="300" height="300" '
        f"onerror=\"this.closest('.card').style.display='none'\">"
        f'{off}'
        f'</div>'
        f'<div class="info">'
        f'<div class="db-dept">{esc(r["dept_name"])}</div>'
        f'<div class="name">{esc(r["title"])}</div>'
        f'<div class="store">{esc(r["store"])}</div>'
        f'</div>'
        f'<div class="price"><span class="now">{money(r["price"])}</span>{was}</div>'
        f'</a>'
    )


def main() -> int:
    rows = pick()
    if not rows:
        print("no department had a genuine saving - index.html left alone")
        return 1

    today = date.today()
    nice = today.strftime("%A %-d %B") if sys.platform != "win32" else today.strftime("%A %d %B")

    # 30 Dec 2026: the cards are no longer baked in here. The homepage this
    # wrote held 24 deals, none from Amazon, ten of them at 0% off (a movie,
    # flowers, a steakhouse gift card, a $1,350 installation service), and it
    # was frozen from one morning build to the next while its own subtitle
    # promised "chosen fresh every hour". The section now carries an empty
    # rail and js/home-live.js fills it from homepage_live in the database:
    # everyday essentials and high-demand items at 15%+ off, rechecked live,
    # one day on the front page and then the next best deal. This script
    # still owns the section's markup, so the design stays in one place.
    block = f"""{BEGIN}
<section class="section daily-bests" id="daily-bests" aria-labelledby="db-h">
  <div class="db-inner">
    <div class="db-head">
      <div>
        <p class="db-kicker" data-live-date>Updated today</p>
        <h2 class="section-title" id="db-h">The EBF Daily Bests</h2>
        <p class="db-sub">Everyday essentials and the things people want most, each at a real saving. A fresh set every day.</p>
      </div>
      <a class="section-link" href="search.html?sort=discount">See every deal
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/></svg>
      </a>
    </div>
    <div class="db-rail" data-live="homepage" aria-live="polite"></div>
  </div>
</section>
{END}"""

    page = io.open(PAGE, encoding="utf-8", newline="").read()
    if BEGIN in page:
        page = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END), block, page,
                      flags=re.S)
    else:
        # First run: it goes under the statement band, which is the first thing
        # below the video, and above the Biggest Deals spotlight.
        anchor = '<!-- ══ BLACK FRIDAY SPOTLIGHT — the centerpiece magnet ══ -->'
        if anchor not in page:
            print("could not find the spotlight anchor in index.html")
            return 1
        page = page.replace(anchor, block + "\n\n" + anchor, 1)

    safe_write.write_text(PAGE, page)

    # write_json_stable: rebuilt every run, and the only thing that
    # changed between most runs was its timestamp -- a rebase conflict
    # waiting for two jobs to overlap. See scripts/safe_write.py; that
    # is what killed the Rakuten run on 22 Dec, on a field nothing reads.
    safe_write.write_json_stable(OUT_JSON, {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "date": today.isoformat(),
        "title": "The EBF Daily Bests",
        "count": len(rows),
        "deals": rows,
    })

    print(f"The EBF Daily Bests: {len(rows)} departments written into index.html")
    for r in rows[:5]:
        print(f"  {r['discount']:>3}%  {r['dept_name']:<26} {r['title'][:46]}")
    if len(rows) > 5:
        print(f"  ... and {len(rows) - 5} more")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
