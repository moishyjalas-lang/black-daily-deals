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


def candidates() -> list:
    """Deals our OWN price records can vouch for, best evidence first.

    This deliberately does NOT rank by headline discount, and the reason
    matters. Ranked by discount, the top five were all one store at
    exactly 80% off -- an identical percentage across unrelated products,
    which is the signature of an invented list price, not five great
    deals. Repeating that on the Page would undercut the one thing the
    whole site is built on.

    So a deal only qualifies here if data/price-verdicts.json has a
    verdict for it built from prices WE recorded:

      low   -- the lowest we have ever recorded for it  (strongest)
      drop  -- we watched the price come down

    'steady' and 'rise' are excluded: nothing worth announcing.

    The post then quotes our own verdict line rather than the merchant's
    "was" price, so every claim is one we can show our working for.
    """
    vfile = ROOT / "data" / "price-verdicts.json"
    verdicts = json.loads(vfile.read_text(encoding="utf-8")).get("verdicts", {})
    rows = json.loads((ROOT / "data" / "catalog.json").read_text(encoding="utf-8"))

    rank = {"low": 0, "drop": 1, "amazon": 2}
    out = []
    for p in rows:
        pid = p.get("id")
        v = verdicts.get(pid)
        if not v or v.get("kind") not in rank:
            continue
        if not p.get("image") or not p.get("title") or not p.get("price"):
            continue
        page = ROOT / "deal" / f"{slugify(p['title'])}-{pid}.html"
        if not page.exists():
            continue          # never post a link we have not got a page for
        line = v.get("line", "").strip().rstrip(".")
        # How far it actually fell, measured against the price WE recorded
        # (the "Was $X on <date>" in our own verdict line), never against a
        # merchant's list price. A 2% dip is true but not worth a post, so
        # this number decides the running order and the floor below.
        m = re.search(r"[Ww]as \$([\d,.]+)", line)
        try:
            prev = float(m.group(1).replace(",", "")) if m else 0.0
            nowf = float(p["price"])
            fell = round((prev - nowf) / prev * 100) if prev > nowf > 0 else 0
        except (TypeError, ValueError):
            fell = 0
        if fell < MIN_REAL_DROP:
            continue
        # Job 7, 22 Dec: the same score the shelves and the home page use,
        # but fed OUR recorded prices rather than a merchant's list price.
        #
        # This is the part worth being careful about. The score itself is
        # percent off x sqrt(dollars saved), and the obvious way to apply it
        # here would be to score the merchant's was-price -- which is exactly
        # what the docstring above warns against, because ranking on a
        # merchant's headline put five identical 80%-off rows from one store
        # at the top, the signature of an invented list price.
        #
        # So the inputs stay honest and only the ranking changes: `fell` is
        # measured against the price WE recorded, and `saved` is the money we
        # actually watched come off. A $600 television we watched fall $200
        # now outranks a $4 phone case we watched fall 70%, and every number
        # in the post is still one we can show our working for.
        try:
            saved = max(prev - nowf, 0.0)
        except (TypeError, ValueError):
            saved = 0.0
        out.append({
            "score": deal_score.score(fell, nowf) if saved > 0 else deal_score.NO_DEAL,
            "saved": saved,
            "id": pid,
            "link": f"https://www.blackfridaydealseveryday.com/deal/{page.stem}",
            "title": p["title"],
            "store": p.get("store") or "our partner store",
            "now": money(p["price"]),
            "line": line,
            "kind": v["kind"],
            "fell": fell,
            # Facebook builds its own card from the deal page's Open Graph
            # tags and ignores this. post-to-bluesky.py needs it, because
            # Bluesky cards carry an uploaded thumbnail rather than fetching
            # one. Shared here so both posters agree on which deal is which.
            "image": p.get("image"),
        })
    # Amazon joins the same pool and is ranked by the same measure. Our own
    # recorded lows still lead -- they are the stronger claim -- but a 70%
    # Amazon cut now outranks a thin drop we happen to have history for,
    # which is what MJ meant by Amazon being part of the system.
    out.extend(amazon_candidates())
    # Our own recorded lows still lead on evidence -- that tier is the
    # stronger claim and the score does not override it. Inside a tier the
    # score decides, where it used to be -d["fell"]: percent alone sent out
    # the steepest cut rather than the best deal.
    out.sort(key=lambda d: (rank.get(d["kind"], 9),
                            -d.get("score", deal_score.NO_DEAL),
                            -d["fell"]))
    return out


# --------------------------------------------------------------------------
# Amazon.
#
# MJ, 21 Dec: "even on our auto post, it's not even catching Amazon's best
# deals." True, and it never could: this script reads data/catalog.json and
# requires a /deal/ page and one of our own price verdicts, and Amazon has
# none of the three. Its rows are read live and never written to the repo,
# because the Associates agreement does not allow us to keep them.
#
# A post is server-side, so it can read the live table directly and nothing
# is stored anywhere. Two honesty rules follow from that, and they are why
# these entries are kept separate from the catalogue ones rather than mixed
# in:
#
#   * We have no price history for an Amazon row, so we cannot say "the
#     lowest we have recorded". The was-price is Amazon's own, and the post
#     says so in those words.
#   * The link goes to Amazon through our affiliate URL rather than to a
#     deal page, because there is no deal page to send anyone to.
LIVE_API = "https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1/live_prices_fresh"
LIVE_KEY = "sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j"   # read-only
AMZ_MIN_OFF = 40        # a post should be worth the reader's attention
AMZ_MAX = 6             # how many Amazon candidates to consider


def amazon_candidates() -> list:
    """The best live Amazon deals, as post candidates. [] on any failure."""
    url = (f"{LIVE_API}?select=external_id,title,price,original_price,discount,"
           f"image_url,affiliate_url,deal_ends&store=eq.Amazon&in_stock=is.true"
           f"&discount=gte.{AMZ_MIN_OFF}&order=discount.desc&limit={AMZ_MAX * 10}")
    req = urllib.request.Request(
        url, headers={"apikey": LIVE_KEY, "accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            rows = json.loads(r.read().decode())
    except Exception as exc:
        print(f"  Amazon feed unavailable ({exc}); posting from the catalogue only")
        return []

    out = []
    # Ask for more than we need: some of the top rows can be past Amazon's own
    # end time, and a post cannot be taken back once people have seen it.
    for row in [r for r in rows if not deal_score.has_ended(r)][:AMZ_MAX]:
        price, was = row.get("price"), row.get("original_price")
        off = row.get("discount")
        link = row.get("affiliate_url")
        if not (row.get("title") and price and link and off):
            continue
        # Without a was-price there is no claim to make, so skip it rather
        # than posting a bare percentage we cannot show the working for.
        if not was or float(was) <= float(price):
            continue
        # Amazon joins the same pool, so it is scored by the same rule or it
        # cannot be ranked against the rest. Here the was-price IS Amazon's
        # own and the post says so in those words, which is the one case
        # where a merchant's list price is the claim being made rather than
        # a number we are standing behind ourselves.
        out.append({
            "id": "amz-" + str(row.get("external_id")),
            "link": link,
            "title": row["title"],
            "store": "Amazon",
            "now": money(price),
            "line": f"Amazon lists it at ${money(was)}",
            "kind": "amazon",
            "fell": int(off),
            "score": deal_score.score_offer(
                {"price": price, "original_price": was}),
            "saved": max(float(was) - float(price), 0.0),
            "image": row.get("image_url"),
        })
    return out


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
        f"${d['now']} at {d['store']}.\n\n"
        f"{d['line']} — from our own price records, not the shop's.\n\n"
        f"Full price history on the page:"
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
    ap = argparse.ArgumentParser()
    ap.add_argument("--post", action="store_true",
                    help="actually publish; without it nothing is sent")
    args = ap.parse_args()

    token = os.environ.get("FB_PAGE_TOKEN", "").strip()
    state = load_state()
    done = set(state.get("posted", []))

    picks = [d for d in candidates() if d["id"] not in done][:MAX_PER_RUN]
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
        state["last_post"] = {
            "id": res.get("id"),
            "deal": d["id"],
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        save_state(state)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
