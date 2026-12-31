#!/usr/bin/env python3
"""Post one deal a day to the EBF Daily Deals Facebook Page.

MJ, 9 Dec 2026, after Pinterest: same idea, different shape.

WHY THIS IS DIFFERENT FROM THE PINTEREST FEEDS
Pinterest reads a feed and makes its own Pins. Facebook has no such
thing, so we post each one ourselves through the Pages API.

WHY IT POSTS A LINK AND NOT A PICTURE
We post the deal page's URL and let Facebook build the preview card from
that page's Open Graph tags, which carry the real product photo, the
real title and the real was/now prices. Three reasons that is right:

  1. The photo is the merchant's own, pulled by Facebook at render time
     rather than re-hosted by us.
  2. The card always matches the page. If a price changes, the card
     changes with it; an uploaded image would freeze yesterday's price
     on Facebook forever.
  3. A link post sends people to our deal page, which carries the price
     history and the affiliate disclosure, rather than to the merchant
     with no context.

VOLUME. ONE POST PER RUN, AND THAT IS DELIBERATE.
Facebook is not Pinterest. A Page that posts many times a day gets its
reach cut, and the page has very few followers to begin with. One good
deal a day beats five ordinary ones. MAX_PER_RUN is 1; raising it is the
change most likely to hurt rather than help.

SAFETY
Nothing posts without --post. The default is a dry run that prints
exactly what would be published. Every posted deal id is recorded so the
same deal never goes up twice.

THE TOKEN
Needs a Page access token in FB_PAGE_TOKEN, minted from a long-lived
user token so it does not expire. It DOES die if the Facebook password
changes, the app is removed, or the role on the Page is lost. If posting
starts failing with an auth error, that is why: mint a new one.
"""
import argparse
import html
import json
import os
import pathlib
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import deal_score                        # noqa: E402

FEED_DIR = ROOT / "feeds" / "pinterest"
STATE = ROOT / "data" / "facebook-posted.json"
GRAPH = "https://graph.facebook.com/v23.0"

# The Page's API id, read from /me/accounts on 9 Dec 2026 and confirmed by
# fetching its name, category and bio. NOT the number in the Page's profile.php
# URL (61596889812858) -- the Graph API rejects that one as nonexistent, and the
# earlier project note that recorded it as the Page ID was wrong.
PAGE_ID = "1485933481272383"   # Everyday Black Friday
MAX_PER_RUN = 1              # read the volume note above before changing
MIN_REAL_DROP = 10   # percent, measured against OUR recorded price


def money(raw: str) -> str:
    """'790.0' -> '790'; '8.95' -> '8.95'. Prices people would write.

    The feed carries raw floats, so a straight paste gives "$158.0",
    which reads like a typo on a public post.
    """
    try:
        v = float(str(raw).rstrip("."))
    except (TypeError, ValueError):
        return ""
    if v <= 0:
        return ""
    return f"{v:,.0f}" if abs(v - round(v)) < 0.005 else f"{v:,.2f}"


def load_state() -> dict:
    if STATE.exists():
        try:
            return json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"posted": []}


def save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1), encoding="utf-8")


def slugify(t: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(t or "").lower()).strip("-")[:60].rstrip("-")
    return s or "deal"


LIVE_REST = "https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1/"
LIVE_KEY = "sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j"   # read-only, public by design
POST_HERO_MAX = 400     # dollars; above this a deal can still post, just not first
POST_COLS = ("store,external_id,title,image_url,affiliate_url,price,original_price,"
             "pct_off,saving,saving_basis_type,deal_badge,deal_ends,category,subcategory")


def _live(path: str) -> list:
    req = urllib.request.Request(LIVE_REST + path,
                                 headers={"apikey": LIVE_KEY, "accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except Exception as exc:
        print(f"  live deals unavailable ({exc})")
        return []


def candidates() -> list:
    """Any good deal on the site, from the one table everything reads.

    30 Dec 2026: the posts were almost all perfume. This used to rank by KIND
    of evidence before quality: feed products with our own price history
    always came first, and Amazon was a bolted-on tier underneath whose top
    six were picked by raw discount -- seller-typed list prices included. So
    the feed's fragrance stores won nearly every post, and the Amazon tier,
    when it did surface, could surface a fake "92% off".

    Now the pool is what the site itself shows: today's homepage cards
    (everyday essentials and high-demand items, any store, rechecked live)
    and every proven glitch, both read from deals_live -- the view that
    holds the site's rules once: 15%+ off, no penny items, nothing over 70%
    without the store's own reference price. Ranked by the site's own
    score; variety is enforced in main() from what was posted last.
    """
    pool = {}
    for row in _live("homepage_live?select=grp," + POST_COLS + "&order=sort.asc,live_rank.asc&limit=80"):
        pool[(row["store"], row["external_id"])] = row
    for row in _live("deals_live?select=" + POST_COLS + "&glitch=is.true&order=pct_off.desc&limit=48"):
        row.setdefault("grp", "Glitch price")
        pool.setdefault((row["store"], row["external_id"]), row)

    out = []
    for row in pool.values():
        if deal_score.has_ended(row):
            continue
        price, was = row.get("price"), row.get("original_price")
        if not (row.get("title") and price and was and row.get("affiliate_url")):
            continue
        if float(was) <= float(price):
            continue
        store = row["store"]
        if store == "Amazon":
            kind = "amazon"
            link = row["affiliate_url"]
            basis = (row.get("saving_basis_type") or "").upper()
            line = (f"Typically ${money(was)} on Amazon" if basis == "WAS_PRICE"
                    else f"Amazon lists it at ${money(was)}")
            pid = "amz-" + str(row["external_id"])
        else:
            kind = "feed"
            pid = str(row["external_id"])
            page = ROOT / "deal" / f"{slugify(row['title'])}-{pid}.html"
            # our own page when we have one; the store's affiliate link if not
            link = (f"https://www.blackfridaydealseveryday.com/deal/{page.stem}"
                    if page.exists() else row["affiliate_url"])
            line = f"{store} lists it at ${money(was)}"
        out.append({
            "id": pid,
            "link": link,
            "title": row["title"],
            "store": store,
            "group": row.get("grp") or row.get("subcategory") or "",
            "now": money(price),
            "line": line,
            "kind": kind,
            "fell": int(row.get("pct_off") or 0),
            "saved": max(float(was) - float(price), 0.0),
            "score": deal_score.score_offer({"price": price, "original_price": was}),
            "image": row.get("image_url"),
            "price_f": float(price),
        })
    # Things people actually buy lead. Ranked on the score alone an 8K
    # television saving $2,900 wins every post; the daily email learned the
    # same lesson and keeps its top slots under $400 (HERO_MAX_PRICE).
    out.sort(key=lambda d: (d["price_f"] > POST_HERO_MAX, -d.get("score", deal_score.NO_DEAL)))
    return out


def pick_varied(cands: list, done: set, recent: list, n: int) -> list:
    """The best candidates not posted before, never the same kind of product
    twice running and never the same non-Amazon shop in the last two posts --
    so the Page reads like a shop window, not one store's clearance rail."""
    last_groups = [r.get("group") for r in recent[-3:]]
    last_shops = [r.get("store") for r in recent[-2:] if r.get("store") != "Amazon"]
    picks = []
    for d in cands:
        if d["id"] in done:
            continue
        if d.get("group") and d["group"] in last_groups:
            continue
        if d["store"] != "Amazon" and d["store"] in last_shops:
            continue
        picks.append(d)
        last_groups.append(d.get("group"))
        if d["store"] != "Amazon":
            last_shops.append(d["store"])
        if len(picks) >= n:
            break
    if not picks:                       # variety must never stop the Page posting
        picks = [d for d in cands if d["id"] not in done][:n]
    return picks


def message_for(d: dict) -> str:
    """The words on the post.

    Plain and factual on purpose. The numbers do the selling, and every
    one of them is checked. No urgency language we cannot stand behind:
    we do not know how long a merchant's price lasts, so we never say.
    """
    title = d["title"]
    if len(title) > 90:
        title = title[:87].rstrip() + "..."
    if d.get("kind") == "amazon":
        # Different claim, different words. We have no history of our own for
        # an Amazon row, so this must not borrow the sentence that promises
        # one. Saying whose figure it is costs a clause and keeps the post
        # true.
        return (
            f"{title}\n\n"
            f"${d['now']} at Amazon, {d['fell']}% off.\n\n"
            f"{d['line']} — Amazon's own figure, not our price record.\n\n"
            f"As an Amazon Associate we earn from qualifying purchases."
        )
    return (
        f"{title}\n\n"
        f"${d['now']} at {d['store']}, {d['fell']}% off.\n\n"
        f"{d['line']} — the store's own figure.\n\n"
        f"We may earn a commission when you buy through this link."
    )


def post(link: str, message: str, token: str) -> dict:
    data = urllib.parse.urlencode({
        "message": message,
        "link": link,
        "access_token": token,
    }).encode()
    req = urllib.request.Request(f"{GRAPH}/{PAGE_ID}/feed", data=data, method="POST")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def main() -> int:
    import shabbos  # the Shabbos pause (scripts/shabbos.py)
    if shabbos.stop_if_shabbos("the Facebook post"):
        return 0
    ap = argparse.ArgumentParser()
    ap.add_argument("--post", action="store_true",
                    help="actually publish; without it nothing is sent")
    args = ap.parse_args()

    token = os.environ.get("FB_PAGE_TOKEN", "").strip()
    state = load_state()
    done = set(state.get("posted", []))

    picks = pick_varied(candidates(), done, state.get("recent", []), MAX_PER_RUN)
    if not picks:
        print("nothing new to post (every qualifying deal has gone up already)")
        return 0

    for d in picks:
        msg = message_for(d)
        print("-" * 68)
        print(f"evidence   : {d['kind']}")
        print(f"link       : {d['link']}")
        print("message    :")
        for line in msg.splitlines():
            print(f"  {line}")
        print("-" * 68)

        if not args.post:
            print("DRY RUN. Nothing was sent. Re-run with --post to publish.")
            continue

        if not token:
            print("ERROR: FB_PAGE_TOKEN is not set, so nothing was posted.",
                  file=sys.stderr)
            return 1
        try:
            res = post(d["link"], msg, token)
        except Exception as e:
            body = ""
            if hasattr(e, "read"):
                try:
                    body = e.read().decode()[:400]
                except Exception:
                    pass
            print(f"POST FAILED: {e} {body}", file=sys.stderr)
            return 1

        print(f"posted: {res.get('id')}")
        state.setdefault("posted", []).append(d["id"])
        state["recent"] = (state.get("recent", []) +
                           [{"store": d["store"], "group": d.get("group")}])[-10:]
        state["last_post"] = {
            "id": res.get("id"),
            "deal": d["id"],
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        save_state(state)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
