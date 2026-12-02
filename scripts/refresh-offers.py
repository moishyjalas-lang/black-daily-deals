#!/usr/bin/env python3
"""Keep the partner offer cards current, without anyone watching for sales.

CJ already knows every advertiser's live sales and coupons, and the end date of
each. Until now somebody had to notice. On 2 Dec 2026 two of the six cards on
the site pointed at links CJ had retired, one was still announcing a Black
Friday sale five days after it finished, and three pet stores were running
35-40% off with nothing on the site to say so. Nobody was at fault; nothing was
watching.

So this runs with the product refresh and does three things:

  1. asks CJ for the live promotional links of every approved advertiser,
  2. publishes the best one per store as an offer card,
  3. drops any auto card whose promotion has ended or whose link CJ has retired.

Two rules keep it from publishing something embarrassing on its own:

  US ONLY        a link that names its target countries and does not include
                 the US is skipped. That is how DHGate's Dutch and German
                 "December Payday" links and Corel's AI-targeted offers stay
                 off a site whose shoppers are American.

  NO WILD CLAIMS a promotion advertising 70% off or more is NOT published. It
                 goes to data/offers-held.json for a person to approve.
                 SilverRushStyle advertises "up to 98% off" and we cannot
                 verify it: they publish no product feed and their site blocks
                 checking. This site's whole claim is that the prices are real,
                 so an unverified 98% waits for MJ rather than going live.

HAND-WRITTEN CARDS ARE NEVER TOUCHED. A card without "source": "auto" was
written by a person who chose its wording, and this script leaves it exactly as
it is - it will not even look at that store. That is deliberate: the card for
SilverRushStyle deliberately omits the 98% figure, and an automatic rewrite
would put it straight back.
"""

import json
import re
import subprocess
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parent.parent
CID = "8132289"
PID = "101933046"
LOOKUP = "https://link-search.api.cj.com/v2/link-search"
OFFERS = ROOT / "data" / "offers.json"
HELD = ROOT / "data" / "offers-held.json"

CLAIM_CEILING = 70          # percent; at or above this a person decides
HEADLINE_MAX  = 80          # characters, cut on a word boundary


def token():
    import os
    t = (os.environ.get("CJ_PAT") or "").strip()
    if t:
        return t
    f = ROOT / "scripts" / ".cj-token"
    if f.exists():
        return f.read_text(encoding="utf-8").strip()
    sys.exit("No CJ token: set CJ_PAT, or create scripts/.cj-token")


TOKEN = token()


def curl(url):
    r = subprocess.run(["curl", "-sS", "--max-time", "120", url,
                        "-H", "Authorization: Bearer " + TOKEN],
                       capture_output=True, text=True)
    return r.stdout


def departments():
    """advertiserId -> department, taken from what the site already decided.

    The importer's STORES list names a forced department per advertiser, but
    that is only where a store's products START. Title rules move most of
    Tech For Less into Computers, so its offer card belongs there too - a
    card on the Electronics hub pointing at a store whose products all live
    under Computers sends the shopper to the wrong shelf.

    So the catalogue wins: whichever department actually holds most of a
    store's products is the one its card goes on. Hand-written cards are a
    person's decision and override both.
    """
    out, names = {}, {}
    src = (ROOT / "scripts" / "import-cj.py").read_text(encoding="utf-8")
    for m in re.finditer(r'\(\s*"([^"]+)",\s*"(\d+)",\s*\d+,\s*"([a-z-]+)"', src):
        names[m.group(1)] = m.group(2)
        out[m.group(2)] = m.group(3)

    # where each store's products really ended up
    try:
        catalog = json.loads((ROOT / "data" / "catalog.json").read_text(encoding="utf-8"))
        counts = {}
        for prod in catalog:
            counts.setdefault(prod.get("store"), Counter())[prod.get("category")] += 1
        for store, tally in counts.items():
            aid = names.get(store)
            if aid and tally:
                out[aid] = tally.most_common(1)[0][0]
    except Exception:
        pass

    # a person's own choice beats both
    try:
        for o in json.loads(OFFERS.read_text(encoding="utf-8")):
            if o.get("advertiserId") and o.get("category") and o.get("source") != "auto":
                out[o["advertiserId"]] = o["category"]
    except Exception:
        pass
    return out


def links_for(advertiser_id):
    url = "%s?%s" % (LOOKUP, urllib.parse.urlencode({
        "website-id": PID, "advertiser-ids": advertiser_id,
        "link-type": "text link", "records-per-page": 100, "page-number": 1}))
    body = curl(url)
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return None                      # CJ did not answer; not "no links"
    out = []
    for l in root.iter("link"):
        out.append({
            "id": (l.findtext("link-id") or "").strip(),
            "name": (l.findtext("link-name") or "").strip(),
            "ends": (l.findtext("promotion-end-date") or "").strip()[:10],
            "countries": (l.findtext("targeted-countries") or "").strip(),
            "click": (l.findtext("clickUrl") or "").strip(),
            "ad": re.sub(r"<[^>]+>", "", (l.findtext("ad-content") or "")).strip(),
            "advertiser": (l.findtext("advertiser-name") or "").strip(),
        })
    return out


def serves_us(link):
    c = link["countries"]
    if not c or c.lower() == "null":
        return True                      # not restricted
    return "US" in [x.strip() for x in c.split(",")]


def biggest_claim(link):
    """The largest percentage the promotion advertises, or 0."""
    nums = re.findall(r"(\d{1,3})\s*%", link["name"] + " " + link["ad"])
    return max((int(n) for n in nums if int(n) <= 100), default=0)


# A link only becomes a card if it advertises something a shopper can act on.
# CJ's link names are internal labels, not copy: the first run of this script
# produced "Diecast 9", "Shop Now" and "Text link for Smart Garden 9". A card
# saying "Diecast 9" is worse than no card, because the department already
# lists that store's products. So a link must show a real offer.
OFFER_EVIDENCE = re.compile(
    r"\d{1,3}\s*%"                      # 40% off
    r"|\$\s?\d"                         # $50 off, as low as $49.99
    r"|free\s+(ship|deliver|dose|gift)"   # free shipping / free doses
    r"|\bbogo\b"
    r"|\b(code|webcode|coupon)\b"        # use code DISCOUNT
    r"|\b(sale|clearance|markdown)\b",
    re.I)

# Locale markers in a link's own name. CJ sometimes leaves targeted-countries
# empty on a link that is plainly a European store ("Abelssoft > DE"), and a US
# shopper sent there gets prices in euros.
FOREIGN = re.compile(r"(^|[^a-z])(de|fr|nl|it|es|pl|uk|eu|ca|au|jp)([^a-z]|$)", re.I)

# The advertiser's copy must be in English. Abelssoft is a German software house
# and CJ serves their German copy on a link whose own name says "> EN", with no
# targeted country set, so the first version of this script published
# "Entfessle die volle Leistung Deines PCs" to an American deals site.
NOT_ENGLISH = re.compile(
    r"\b(der|die|das|und|für|dein|deines|deine|mit|kaufen|jetzt|kostenlos"
    r"|le|la|les|des|pour|avec|votre|gratuit|achetez"
    r"|el|los|las|para|con|gratis|comprar"
    r"|il|per|con|gratuito|acquista"
    r"|de|het|een|voor|met|gratis|kopen)\b", re.I)


# Words that are not English words at all. One is enough to reject. The
# ambiguous list above needs two, because "de", "la", "con" and "per" all turn
# up in English product copy.
STRONG_FOREIGN = re.compile(
    r"\b(der|das|und|für|dein|deines|kaufen|jetzt|kostenlos|entfessle"
    r"|pour|avec|votre|gratuit|achetez|livraison"
    r"|para|gratis|comprar|ahorra"
    r"|gratuito|acquista|sconto"
    r"|korting|bespaar|profiteer|zonder|kopen|het|een|voor|carnaval)\b", re.I)


def english(text):
    """Reject copy that is plainly not English.

    Three signals, all cheap: words that are not English at all, ambiguous
    function words appearing more than once, and accented letters English does
    not use. The Dutch "De Payday-carnaval is van start - profiteer van 50%
    korting" passed the first version of this check, which is exactly the kind
    of thing that must not appear on a US shopper's screen.
    """
    if STRONG_FOREIGN.search(text):
        return False
    hits = len(NOT_ENGLISH.findall(text))
    accents = len(re.findall(r"[äöüßàâçéèêëîïôùûœñ]", text, re.I))
    return hits < 2 and accents == 0


def presentable(link):
    """Is there a real offer here, in words a shopper would recognise?

    The test is on ad-content, not on link-name. link-name is CJ's internal
    label - "Diecast 7", "PC Fresh > EN", "Automated Coupon Feed- Occasions" -
    and putting that on a card is worse than having no card. ad-content is what
    the advertiser wrote for shoppers to read.
    """
    ad = link["ad"]
    if len(ad) < 20:
        return False
    if not OFFER_EVIDENCE.search(ad):
        return False
    if FOREIGN.search(link["name"]) and "%" not in ad:
        return False
    if not english(ad):
        return False
    return True


def headline_from(link):
    """A short headline out of the advertiser's own shopper-facing copy."""
    ad = re.sub(r"\s+", " ", link["ad"]).strip()
    # first sentence or clause, whichever comes first and reads as a headline
    head = re.split(r"(?<=[.!])\s+|\s+[-\u2013\u2014]\s+", ad)[0].strip(" .!-")
    if len(head) < 12 or len(head) > HEADLINE_MAX:
        head = ad[:HEADLINE_MAX]
        # never cut a word in half: "Top Selle" on a card reads as a bug
        if len(ad) > HEADLINE_MAX and " " in head:
            head = head[:head.rfind(" ")]
        head = head.rstrip(" .,-")
    return head


def blurb_from(ad, head):
    """What the advertiser said that the headline has not already said.

    The headline is taken from the opening of the same copy, so printing the
    copy whole underneath it repeats the line word for word - one card read
    "Diecast Models Wholesale Sale Here" twice, the second time with an
    exclamation mark. If nothing is left worth reading, the card shows the
    headline alone.
    """
    text = re.sub(r"\s+", " ", ad).strip()
    if head and text.lower().startswith(head.lower()):
        rest = text[len(head):].lstrip(" .!,:;-\u2013\u2014")
        text = rest if len(rest) >= 20 else ""
    return text[:240]


def score(link):
    """Prefer a real, dated, generous promotion over a plain storefront link."""
    pct = biggest_claim(link)
    return (1 if link["ends"] else 0, pct, len(link["ad"]))


def main():
    today = datetime.now(timezone.utc).date().isoformat()
    offers = json.loads(OFFERS.read_text(encoding="utf-8"))
    depts = departments()

    hand = [o for o in offers if o.get("source") != "auto"]
    hand_stores = {o.get("advertiserId") for o in hand}

    report = json.loads((ROOT / "data" / "approved-not-selling.json").read_text(encoding="utf-8"))
    joined = [(e["id"], e["name"]) for e in
              report["selling_now"] + report["empty_feeds"]]

    auto, held, skipped = [], [], []
    for aid, name in sorted(joined, key=lambda x: x[1].lower()):
        if aid in hand_stores:
            skipped.append((name, "a person wrote this card"))
            continue
        dept = depts.get(aid)
        if not dept:
            skipped.append((name, "no department known for this advertiser"))
            continue
        got = links_for(aid)
        if got is None:
            skipped.append((name, "CJ did not answer"))
            continue
        live = [l for l in got if l["click"] and (not l["ends"] or l["ends"] >= today)]
        usable = [l for l in live if serves_us(l)]
        if not usable:
            skipped.append((name, "no live link that serves US shoppers"))
            continue
        usable = [l for l in usable if presentable(l)]
        if not usable:
            skipped.append((name, "live links are storefront links, not offers"))
            continue
        best = max(usable, key=score)
        pct = biggest_claim(best)
        card = {
            "id": "offer-auto-" + aid,
            "store": name,
            "advertiserId": aid,
            "category": dept,
            "title": name,
            "headline": headline_from(best),
            "blurb": blurb_from(best["ad"], headline_from(best)),
            "cta": "Shop " + name,
            "url": best["click"],
            "source": "auto",
        }
        if best["ends"]:
            card["ends"] = best["ends"]
        if pct >= CLAIM_CEILING:
            card["claim_percent"] = pct
            held.append(card)
        else:
            auto.append(card)

    merged = hand + auto
    order = ["id", "store", "advertiserId", "category", "title", "headline",
             "blurb", "cta", "url", "ends", "source"]
    merged = [{k: o[k] for k in order if k in o} for o in merged]
    OFFERS.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    HELD.write_text(json.dumps(
        {"generated": today, "why": "advertised %d%% or more and is unverified; "
         "approve by moving into data/offers.json without the source field" % CLAIM_CEILING,
         "cards": held}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print("Hand-written cards kept:   %d" % len(hand))
    print("Automatic cards published: %d" % len(auto))
    for c in auto:
        print("   %-26s %-16s %s" % (c["store"][:26], c["category"], c["headline"][:40]))
    if held:
        print()
        print("HELD for approval (advertise %d%%+ and unverified):" % CLAIM_CEILING)
        for c in held:
            print("   %-26s %d%%  %s" % (c["store"][:26], c["claim_percent"], c["headline"][:44]))
    if skipped:
        print()
        print("Not carded:")
        for name, why in skipped:
            print("   %-26s %s" % (name[:26], why))
    return 0


if __name__ == "__main__":
    sys.exit(main())
