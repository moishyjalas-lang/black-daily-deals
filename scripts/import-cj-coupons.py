#!/usr/bin/env python3
"""Put CJ's live coupon codes on the cards, and take them off when they die.

MJ, 22 Dec: "CJ + RAKUTEN COUPONS, automatic -- run the CJ schema probe,
build the importer on the real fields, expire codes on their end date,
report counts each run."

WHAT THE PROBES SETTLED
-----------------------
Run 51154960257 asked CJ's GraphQL endpoint for its whole schema. There is
NO coupon data there: not one query and not one type mentions a coupon or a
promotion. It serves products, product feeds and finance products. An
importer written against GraphQL could not have worked, which is the reason
the probe went first instead of a guess at field names.

Run 51156955239 then asked the older REST Link Search API the right
question -- promotion-type=coupon, advertiser-ids=joined -- and got 65 links
back, 64 of them carrying a code, with promotion-start-date and
promotion-end-date on every one. So this is built on fields that were seen
arriving, not on documentation.

Those 64 came from four advertisers: Budget Pet Care, Canada Pet Care,
DHGate and SwitchBot. Budget Pet Care alone has 160 products on the site and
Canada Pet Care 90, so a small number of coupons reaches a large number of
cards.

WHAT THIS WRITES
----------------
data/store-coupons.json, one entry per store:

    {"budget pet care": {"code": "HDAYSALE", "ends": "2026-12-30T18:30:00",
                         "title": "Holiday Season Sale", "link": "https://...",
                         "seen": "2026-12-22T20:11:00Z"}}

js/ebf-card.js reads it and puts the chip on every card from that store. A
card never carries a coupon of its own, so there is exactly one place a code
lives and one place it expires.

EXPIRY IS CHECKED TWICE, ON PURPOSE
-----------------------------------
Here, so a dead code is never written; and again in the browser against
"ends", so a stale file cannot show a dead code even if this has not run.
A shopper typing a code that fails at the checkout is the one failure that
costs more than showing nothing.

US ONLY, same rule as refresh-offers.py. A link that names its targeted
countries and leaves out the US is skipped: one of the live Budget Pet Care
coupons is aimed at "US, IL, JP, KR" and one is US-only, and this site's
shoppers are American.

    python3 scripts/import-cj-coupons.py          # write the file
    python3 scripts/import-cj-coupons.py --dry    # say what would change
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "store-coupons.json"
LOOKUP = "https://link-search.api.cj.com/v2/link-search"
PID = "101933046"                      # the site's own CJ website id
PER_PAGE = 100


def token() -> str:
    t = (os.environ.get("CJ_PAT") or "").strip()
    if t:
        return t
    f = ROOT / "scripts" / ".cj-token"
    if f.exists():
        return f.read_text(encoding="utf-8").strip()
    sys.exit("No CJ token: set CJ_PAT, or create scripts/.cj-token")


def fetch(tok: str, page: int):
    url = "%s?%s" % (LOOKUP, urllib.parse.urlencode({
        "website-id": PID,
        "advertiser-ids": "joined",
        "promotion-type": "coupon",
        "records-per-page": PER_PAGE,
        "page-number": page,
    }))
    r = subprocess.run(["curl", "-sS", "--max-time", "120",
                        # the status on its own last line: without it a 403 and
                        # an empty page are the same thing to the caller
                        "-w", "\n%{http_code}", url,
                        "-H", "Authorization: Bearer " + tok],
                       capture_output=True, text=True)
    return describe(r.returncode, r.stdout, r.stderr)


def describe(returncode, stdout, stderr=""):
    """(body, error). Pure, so the failure paths can be tested.

    24 Dec: the products importer went dark for four hours because its own
    fetch returned bare stdout and nobody could tell a rejected token from an
    empty feed. The cause here was the same -- CJ was answering
    "403 Could not authenticate given token" to every request and this
    function threw that away. It said "CJ did not answer with XML", which is
    true and not actionable.
    """
    if returncode != 0:
        why = (stderr or "").strip().splitlines()
        return "", ("curl exited %d: %s"
                    % (returncode, (why[-1][:160] if why else "no stderr")))
    text = stdout if stdout is not None else ""
    status = ""
    head, sep, tail = text.rpartition("\n")
    if sep and tail.strip().isdigit():
        text, status = head, tail.strip()
    elif text.strip().isdigit() and len(text.strip()) == 3:
        text, status = "", text.strip()
    if status and int(status) >= 400:
        return "", ("CJ answered HTTP %s: %s"
                    % (status, text.strip()[:200] or "(empty body)"))
    return text, ""


def when(raw: str):
    """CJ sends '2026-12-30 18:30:00.0'. Returns an aware datetime or None."""
    raw = (raw or "").strip()
    if not raw or raw.lower() == "null":
        return None
    raw = raw.split(".")[0].replace("T", " ")
    try:
        return datetime.strptime(raw, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        try:
            return datetime.strptime(raw[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except ValueError:
            return None


def serves_us(countries: str) -> bool:
    c = (countries or "").strip()
    if not c or c.lower() == "null":
        return True                     # not restricted at all
    return "US" in [x.strip().upper() for x in c.split(",")]


def collect(tok: str, log=print):
    """Every live US coupon CJ will give us, newest promotion last."""
    rows, page = [], 1
    while page <= 10:                   # 1000 links is far past anything real
        body, err = fetch(tok, page)
        if err:
            # The reason, not just the symptom. An auth refusal is a login on
            # CJ's site; a 502 clears itself. Those need different actions and
            # "CJ did not answer with XML" told us neither.
            log("  page %d: %s" % (page, err))
            if "403" in err or "401" in err:
                log("  CJ_PAT has most likely expired -- that is a login on "
                    "CJ's site, no code change will fix it.")
            return None
        if not body.strip():
            log("  page %d: empty reply from CJ" % page)
            break
        try:
            root = ET.fromstring(body)
        except ET.ParseError:
            # Not XML. CJ is down or the token is wrong -- either way this is
            # NOT "no coupons", and must never be written as an empty file.
            log("  page %d: CJ answered with something that is not XML: %s"
                % (page, body.strip()[:140]))
            return None
        links = list(root.iter("link"))
        rows.extend(links)
        log("  page %d: %d links" % (page, len(links)))
        if len(links) < PER_PAGE:
            break
        page += 1
    return rows


def best_per_store(links, now, log=print):
    """One coupon per store: the one that runs longest from today.

    Several live codes for the same store is normal -- Budget Pet Care had
    28. Picking the longest-running one means the card does not change its
    code every few hours as CJ reorders its list, which matters because a
    shopper may have the page open.
    """
    out, skipped = {}, {"no code": 0, "not started": 0, "ended": 0, "not US": 0}
    for l in links:
        code = (l.findtext("coupon-code") or "").strip()
        if not code or code.lower() == "null":
            skipped["no code"] += 1
            continue
        if not serves_us(l.findtext("targeted-countries") or ""):
            skipped["not US"] += 1
            continue
        starts, ends = when(l.findtext("promotion-start-date")), when(l.findtext("promotion-end-date"))
        if starts and starts > now:
            skipped["not started"] += 1
            continue
        if ends and ends <= now:
            skipped["ended"] += 1
            continue
        store = (l.findtext("advertiser-name") or "").strip()
        if not store:
            continue
        key = store.lower()
        row = {
            "store": store,
            "code": code,
            "ends": ends.strftime("%Y-%m-%dT%H:%M:%S") if ends else "",
            "title": (l.findtext("link-name") or "").strip()[:80],
            "link": (l.findtext("clickUrl") or "").strip(),
            "seen": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        keep = out.get(key)
        if keep is None:
            out[key] = row
        else:
            # longest-running wins; a coupon with no end date is treated as
            # the longest of all, because CJ is telling us it does not expire
            a = keep["ends"] or "9999"
            b = row["ends"] or "9999"
            if b > a:
                out[key] = row
    for why, n in skipped.items():
        if n:
            log("  skipped %-12s %d" % (why, n))
    return out


def main() -> int:
    dry = "--dry" in sys.argv
    now = datetime.now(timezone.utc)
    print("asking CJ for live coupons")
    links = collect(token())
    if links is None:
        print("::error::CJ did not answer. Leaving data/store-coupons.json as it is.")
        return 1
    print("  %d coupon links in all" % len(links))

    fresh = best_per_store(links, now)
    was = {}
    if OUT.exists():
        try:
            was = json.loads(OUT.read_text(encoding="utf-8")).get("stores", {})
        except Exception:
            was = {}

    added = [k for k in fresh if k not in was]
    gone = [k for k in was if k not in fresh]
    changed = [k for k in fresh if k in was and was[k].get("code") != fresh[k]["code"]]

    print()
    print("live coupons: %d store%s" % (len(fresh), "" if len(fresh) == 1 else "s"))
    for key in sorted(fresh):
        r = fresh[key]
        print("  %-22s %-14s ends %s" % (r["store"], r["code"], r["ends"] or "no end date"))
    print()
    print("new: %d   expired or withdrawn: %d   code changed: %d"
          % (len(added), len(gone), len(changed)))
    for k in gone:
        print("    off the cards: %s (%s)" % (was[k].get("store", k), was[k].get("code", "?")))

    if dry:
        print("\n--dry: nothing written")
        return 0

    OUT.write_text(json.dumps({
        "built": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "CJ Link Search, promotion-type=coupon",
        "stores": fresh,
    }, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print("\nwrote %s" % OUT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
