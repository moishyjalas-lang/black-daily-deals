#!/usr/bin/env python3
"""Read Amazon's clip coupons for products we already carry.

WHY THIS EXISTS, AND WHAT IT IS NOT

Amazon's Creators API returns prices, images, titles and deal badges. It does
NOT return the clip coupon -- the "Apply $5.60 coupon" box on the product
page. Probe run 51165932205 settled that: dealDetails is accepted,
promotions is rejected. So the only place that coupon exists is the product
page itself.

MJ asked for this repeatedly and took the decision knowingly: his lawyer's
read is that it is not illegal, it is a business risk against the Associates
agreement, on his own account. That is his call to make and he has made it.

WHAT THIS DELIBERATELY DOES NOT DO

It does not hide. One fixed User-Agent that names the bot, the site and a
contact address. No rotating agents, no proxies, no browser fingerprints, no
randomised headers, nothing whose purpose is to look like a person. If
Amazon decides to refuse it, it gets refused and says so -- that is the
honest failure, and it is the one MJ agreed to when he accepted a reader
that does not pretend.

It also reads only products we already list, never a search page, never a
category, never anything we do not already have an affiliate link for.

MEASURED BEFORE IT WAS WRITTEN (23 Dec, 12 products sampled)

    readable            11
    refused with 503     1     (~8%, so retries matter)
    carrying a coupon    2     (~18% of readable)

and the two real ones came out as "Apply $2.45 coupon" and "Apply $5.60
coupon", which is the shape the patterns below match.

robots.txt was checked first, not assumed: www.amazon.com has 120 Disallow
lines for a generic agent and the plain /dp/<ASIN> page is not one of them.
The sub-paths that ARE disallowed (/dp/rate-this-item/ and friends) are
never fetched here.

HOW IT PACES ITSELF

A full pass over 20,295 ASINs at a polite rate is many hours, so each run
takes a slice, oldest-checked first, and the file keeps what earlier runs
found. Every entry carries the time it was read and is dropped once it is
older than COUPON_MAX_AGE_H, so a coupon that Amazon has withdrawn stops
being shown rather than lingering -- the same rule the CJ coupons follow.
"""
import html as H
import gzip
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from safe_write import write_json  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ASINS = ROOT / "data" / "amazon-asins.json"
OUT = ROOT / "data" / "amazon-coupons.json"

# One agent, fixed, saying exactly what this is and who to contact. Changing
# this to look like a browser would be the thing MJ and I agreed not to do.
UA = ("EverydayBlackFridayBot/1.0 "
      "(+https://blackfridaydealseveryday.com/about; "
      "affiliate catalogue coupon reader; "
      "contact hello@blackfridaydealseveryday.com)")

# Seconds between requests.
#
# First real run, 23 Dec: 14 products at 3s WITH retries -> 9 refused. The
# probe before it, 12 products at 2.5s with NO retries -> 1 refused. The
# retries were the difference: a 503 here is Amazon saying slow down, and
# answering it with two more requests 4 and 8 seconds later is the opposite
# of slowing down. It turned an 8% refusal rate into 64%.
#
# So: no retry on a refusal, and a longer gap. A product that is refused is
# simply left for the next run, which is free -- the file keeps what earlier
# runs found and nothing is lost by waiting.
PAUSE = 6.0

# How many products one run reads. At PAUSE seconds each, 300 is about 15
# minutes, which sits well inside a workflow's budget.
PER_RUN = int(os.environ.get("COUPON_BATCH", "300"))

# A coupon older than this is dropped. Amazon withdraws these without notice
# and the only signal is that it stops appearing, exactly like CJ.
COUPON_MAX_AGE_H = 24

# Stop the whole run if Amazon is clearly refusing us, rather than hammering
# a door that is shut. Measured normal is about 8%.
GIVE_UP_AFTER_CONSECUTIVE_BLOCKS = 12

PATTERNS = [
    r'(?i)(save\s+(?:an\s+extra\s+)?(?:US)?\$\s?[\d,.]+\s+with\s+coupon)',
    r'(?i)(save\s+(?:an\s+extra\s+)?[\d.]+\s?%\s+with\s+coupon)',
    r'(?i)(apply\s+(?:US)?\$\s?[\d,.]+\s+coupon)',
    r'(?i)(apply\s+[\d.]+\s?%\s+coupon)',
]

# Paths robots.txt disallows for a generic agent. Never built, never fetched;
# listed so that a future change cannot wander into one by accident.
NEVER_FETCH = ("/dp/rate-this-item/", "/dp/product-availability/",
               "/dp/e-mail-friend/", "/dp/shipping/", "/gp/product/")


def amount_of(text):
    """'Apply $5.60 coupon' -> ('money', 5.60). 'Save 20% with coupon' ->
    ('percent', 20.0). Returns (None, None) when it cannot read a number,
    and then the coupon is not stored at all -- a coupon we cannot quantify
    is a claim we cannot put on a card."""
    m = re.search(r"\$\s?([\d,]+(?:\.\d+)?)", text)
    if m:
        try:
            return "money", float(m.group(1).replace(",", ""))
        except ValueError:
            return None, None
    m = re.search(r"([\d.]+)\s?%", text)
    if m:
        try:
            return "percent", float(m.group(1))
        except ValueError:
            return None, None
    return None, None


def read_page(asin):
    url = "https://www.amazon.com/dp/%s" % asin
    assert not any(bad in url for bad in NEVER_FETCH), url
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
    })
    with urllib.request.urlopen(req, timeout=45) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        return raw.decode("utf-8", "replace")


def coupon_in(doc):
    for pat in PATTERNS:
        m = re.search(pat, doc)
        if m:
            return re.sub(r"\s+", " ", H.unescape(m.group(1))).strip()
    return None


def main():
    if not ASINS.exists():
        print("no data/amazon-asins.json; nothing to read")
        return 1
    asins = [a["asin"] for a in json.load(ASINS.open())["asins"] if a.get("asin")]
    if not asins:
        print("the ASIN file is empty")
        return 1

    old = {}
    if OUT.exists():
        try:
            old = json.loads(OUT.read_text()).get("products", {}) or {}
        except (ValueError, OSError):
            old = {}

    now = datetime.now(timezone.utc)

    def age_hours(entry):
        try:
            seen = datetime.fromisoformat(entry["seen"].replace("Z", "+00:00"))
            return (now - seen).total_seconds() / 3600
        except (KeyError, ValueError, AttributeError):
            return 1e9

    # Oldest first, so a run always works on what it knows least about, and
    # every product comes round in turn instead of the same few being read.
    checked_at = {a: age_hours(old[a]) if a in old else 1e9 for a in asins}
    order = sorted(asins, key=lambda a: -checked_at[a])[:PER_RUN]

    kept = {a: e for a, e in old.items() if age_hours(e) < COUPON_MAX_AGE_H}
    dropped = len(old) - len(kept)

    read = blocked = found = 0
    run = 0
    for asin in order:
        try:
            # Deliberately NOT with_retry. See the note on PAUSE: retrying a
            # throttle is what caused the refusals in the first place.
            doc = read_page(asin)
            read += 1
            run = 0
        except Exception as e:                       # noqa: BLE001
            blocked += 1
            run += 1
            if run >= GIVE_UP_AFTER_CONSECUTIVE_BLOCKS:
                print("::warning::%d refusals in a row -- stopping this run."
                      % run)
                print("  last was: %s" % str(e)[:160])
                break
            time.sleep(PAUSE)
            continue

        text = coupon_in(doc)
        if text:
            kind, value = amount_of(text)
            if kind:
                found += 1
                kept[asin] = {
                    "text": text,
                    "kind": kind,
                    "value": value,
                    "seen": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
                }
        else:
            kept.pop(asin, None)      # it had one before and does not now

        time.sleep(PAUSE + random.uniform(0, 0.4))

    doc_out = {
        "note": ("Amazon clip coupons, read from the product pages of items we "
                 "already list. Each entry carries the time it was read and is "
                 "dropped after %d hours." % COUPON_MAX_AGE_H),
        "built": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "maxAgeHours": COUPON_MAX_AGE_H,
        "products": kept,
    }
    write_json(OUT, doc_out)

    print("read %d | refused %d | coupons found this run %d" % (read, blocked, found))
    print("file now holds %d live coupon(s); %d expired and were dropped"
          % (len(kept), dropped))
    if read and blocked / max(1, read + blocked) > 0.5:
        print("::warning::more than half of the requests were refused.")
        print("Amazon may be blocking this reader. It does not disguise itself,")
        print("so the answer is to slow it down or stop it, not to hide it.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
