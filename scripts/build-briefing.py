#!/usr/bin/env python3
"""
The morning briefing.

Picks the best real deals from our own catalog, renders the post pictures, and
writes the drafts to data/briefing.json. The Posting Hub imports them on load,
using the owner's own session -- so this needs no service key and no new
secret anywhere.

Every number in a drafted post comes from the catalog. Nothing is typed by
hand, so no post can carry a price we did not read from the feed.

  python3 scripts/build-briefing.py            # today's briefing
  python3 scripts/build-briefing.py --count 6  # how many deals
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import random
import re
import sys
from pathlib import Path

import pathlib
sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_post_images import Deal, publish, money  # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from site_config import ORIGIN  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SITE = ORIGIN
CATALOG = ROOT / "data" / "catalog.json"
OUT = ROOT / "data" / "briefing.json"

# Which sites a briefing drafts for, how long the text may run, and which
# rendered picture it uses. "image" is a key of make_post_images.SIZES, NOT the
# site key -- Facebook groups reuse the landscape 1200x675 picture rather than
# adding a fifth size. Two reasons: it is already the right shape for a group
# feed, and check-dead-deals.py matches posted pictures against a hardcoded
# VARIANTS tuple, so a new size name there would silently stop ended deals
# being detected for this site.
SITES = {
    "pinterest":      {"limit": 480,  "code": "pin", "image": "pinterest"},
    "x":              {"limit": 230,  "code": "x",   "image": "x"},
    "instagram":      {"limit": 900,  "code": "ig",  "image": "instagram"},
    "shorts":         {"limit": 300,  "code": "yt",  "image": "shorts"},
    "facebook_group": {"limit": 1200, "code": "fbg", "image": "x"},
}

MIN_DISCOUNT = 20          # below this it is not worth a post
MAX_PER_STORE = 2          # do not let one merchant fill the morning
EXPIRE_DAYS = 3            # a drafted deal goes stale after this


def slug(t: str, limit: int = 60) -> str:
    """Must match build-deal-pages.py exactly or the links will 404."""
    s = re.sub(r"[^a-z0-9]+", "-", (t or "").lower()).strip("-")
    return (s[:limit].rstrip("-")) or "deal"


def deal_url(item: dict, subid: str) -> str:
    return f"{SITE}/deal/{slug(item.get('title'))}-{item['id']}?s={subid}"


def pick(items: list, count: int) -> list:
    """Best real savings, spread across stores and categories."""
    good = []
    for i in items:
        if (i.get("source") or "").lower() == "amazon":
            continue                       # never ours to picture
        try:
            price, was = float(i.get("price") or 0), float(i.get("original_price") or 0)
            disc = int(i.get("discount") or 0)
        except (TypeError, ValueError):
            continue
        if not i.get("image") or not i.get("title"):
            continue
        if was <= price or price <= 0 or disc < MIN_DISCOUNT:
            continue
        good.append((was - price, disc, i))

    # biggest real saving first, but do not let one store or category take over
    good.sort(key=lambda t: (t[1], t[0]), reverse=True)
    out, per_store, per_cat = [], {}, {}
    for _, _, i in good:
        st, cat = i.get("store") or "?", i.get("category") or "?"
        if per_store.get(st, 0) >= MAX_PER_STORE:
            continue
        if per_cat.get(cat, 0) >= max(1, count // 3):
            continue
        out.append(i)
        per_store[st] = per_store.get(st, 0) + 1
        per_cat[cat] = per_cat.get(cat, 0) + 1
        if len(out) >= count:
            break
    return out


def shorten(title: str, room: int) -> str:
    t = (title or "").strip()
    if len(t) <= room:
        return t
    cut = t[:room].rsplit(" ", 1)[0].rstrip(" ,-")
    return cut + "..."


def draft_text(item: dict, site: str, url: str, variation: int = 0) -> str:
    """Write the post. Figures come from the catalog, never from a human.

    `variation` picks a different phrasing of the same facts, so a deal that
    comes back to a group days later reads fresh to the people who missed it
    the first time -- without a single number changing.
    """
    d = Deal(item)
    price, was = money(d.price), money(d.was)
    save = money(d.saving) if d.saving else ""
    store = d.store or ""
    limit = SITES[site]["limit"]
    pct = d.discount

    if site == "x":
        room = limit - 23 - len(" #ad ") - 6
        head = shorten(d.title, max(40, room - 40))
        if variation == 1:
            body = f"Still {price} on the {head}"
            if save:
                body += f" — {save} under list"
        elif variation == 2:
            body = f"{pct}% off: {head}, now {price}" if pct else f"{head} — {price}"
        else:
            body = f"{head} — {price}"
            if was:
                body += f", was {was}"
            if save:
                body += f". Save {save}"
        return f"{body}. #ad {url}"

    if site == "facebook_group":
        # A group post is read by a person scrolling a feed of other people's
        # posts, so it opens with the thing itself rather than a headline, and
        # the link sits on its own line where it is easy to tap. #ad is first
        # in the tail because a group reader should see it without expanding
        # a truncated post.
        head = shorten(d.title, 140)
        if variation == 1:
            line = f"Still live: {head} at {price}"
            if was:
                line += f", down from {was}"
        elif variation == 2:
            line = f"{pct}% off the {head} — {price} right now" if pct else f"{head} — {price} right now"
        else:
            line = f"{head} is down to {price}"
            if was:
                line += f" from {was}"
            if save:
                line += f", a saving of {save}"
        line += "."
        if store:
            line += f" At {store}."
        return f"{line}\n\n#ad {url}"

    if site == "shorts":
        head = shorten(d.title, 90)
        if variation == 1:
            line = f"{price} for the {head}"
        elif variation == 2:
            line = f"{pct}% off — {head} at {price}" if pct else f"{head} at {price}"
        else:
            line = f"{head} — {price}"
            if save:
                line += f" (save {save})"
        return f"{line}. Full deal on our site. #ad"

    head = shorten(d.title, 110)
    if variation == 1:
        parts = [f"Still on: {head} at {price}"]
        if save:
            parts.append(f"{save} below the usual {was}" if was else f"saving {save}")
    elif variation == 2:
        parts = [f"{pct}% off the {head}" if pct else f"{head}", f"now {price}"]
        if was:
            parts.append(f"instead of {was}")
    else:
        parts = [f"{head} — now {price}"]
        if was:
            parts.append(f"down from {was}")
        if save:
            parts.append(f"that is {save} off")
    line = ", ".join(parts) + "."
    if store:
        line += f" At {store}."
    tail = " #ad " + url if site == "pinterest" else " #ad"
    room = limit - len(tail)
    if len(line) > room:
        line = line[:room].rsplit(" ", 1)[0].rstrip(" ,.-") + "."
    return line + tail


def build(count: int, sites: list[str], seed: int | None = None) -> dict:
    items = json.loads(CATALOG.read_text())
    if seed is not None:
        random.seed(seed)
    chosen = pick(items, count)
    today = dt.date.today()
    stamp = today.strftime("%m%d")
    now = dt.datetime.now(dt.timezone.utc)
    expires = (now + dt.timedelta(days=EXPIRE_DAYS)).isoformat()

    drafts = []
    for n, item in enumerate(chosen, 1):
        try:
            # one render per distinct picture: facebook_group and x share one
            wanted = sorted({SITES[k]["image"] for k in sites})
            urls = publish(item, wanted)
        except Exception as e:                      # a dead image URL, say
            print(f"  skipped {item.get('id')}: {e}")
            continue
        for site in sites:
            subid = f"b{stamp}{n:02d}-{SITES[site]['code']}-am"
            if len(subid) > 64 or not re.fullmatch(r"[A-Za-z0-9_-]+", subid):
                print(f"  bad subid, skipped: {subid}")
                continue
            url = deal_url(item, subid)
            drafts.append({
                "deal_id": item["id"],
                "site_key": site,
                "body": draft_text(item, site, url, 0),
                "alt_bodies": [draft_text(item, site, url, 1),
                               draft_text(item, site, url, 2)],
                "labels": ["Main channel", "Morning briefing"],
                "subid": subid,
                "author": "claude",
                "status": "waiting",
                "target_url": url,
                "image_url": urls.get(SITES[site]["image"], ""),
                "price_checked_at": now.isoformat(),
                "expires_at": expires,
            })
    return {"date": today.isoformat(), "built_at": now.isoformat(),
            "deals": len(chosen), "drafts": drafts}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=5, help="how many deals")
    ap.add_argument("--sites", default="pinterest,x",
                    help="comma list; default is the two that post in one click")
    ap.add_argument("--seed", type=int)
    args = ap.parse_args()
    sites = [s.strip() for s in args.sites.split(",") if s.strip() in SITES]
    b = build(args.count, sites, args.seed)
    OUT.write_text(json.dumps(b, indent=1, ensure_ascii=False))
    print(f"briefing for {b['date']}: {b['deals']} deals, {len(b['drafts'])} drafts -> {OUT}")
    for d in b["drafts"][:4]:
        print(f"  [{d['site_key']:9s}] {d['body'][:100]}")


if __name__ == "__main__":
    main()
