#!/usr/bin/env python3
"""
Write data/ebay-categories.json: one eBay Partner Network search link per
department, so a department with no partner stock still has somewhere real
to send a shopper.

Why it works this way: the tracking parameters on an ePN link (campid,
mkrid, mkcid, toolid, siteid, mkevt) are account- and site-specific. Rather
than type them from memory and risk links that look fine and credit nobody,
this script is given ONE link that eBay's own "Create a promotable link"
tool generated, reads the parameters off it, and reuses exactly those for
every department.

Usage:
    python3 scripts/build-ebay-links.py "<a link from EPN's generator>"

Nothing is written unless the link carries a campid.
"""

import io
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl, urlencode, urlunsplit

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "js" / "catalog.js"
OUT = ROOT / "data" / "ebay-categories.json"

# What a shopper in each department is actually looking for on eBay.
TERMS = {
    "electronics":         "electronics",
    "home":                "home decor",
    "fashion":             "clothing",
    "beauty":              "beauty",
    "everyday":            "household essentials",
    "health":              "health care",
    "sports":              "sporting goods",
    "auto":                "car parts and accessories",
    "garden":              "garden",
    "travel":              "luggage",
    "food":                "gourmet food",
    "books":               "books",
    "seasonal":            "holiday decorations",
    "services":            "software",
    "videogames":          "video games",
    "computers":           "computers",
    "baby":                "baby",
    "pets":                "pet supplies",
    "tools":               "power tools",
    "crafts":              "craft supplies",
    "music":               "musical instruments",
    "mattresses":          "mattress",
    "power":               "solar panels",
    "shoes":               "shoes",
    "toys":                "toys",
    "appliances":          "home appliances",
    "office-school":       "office supplies",
    "jewelry-watches":     "jewelry and watches",
    "collectibles-art":    "collectibles",
    "business-industrial": "business and industrial",
    "tickets-experiences": "tickets",
    "gift-cards-coupons":  "gift cards",
}


def departments():
    s = io.open(CATALOG, encoding="utf-8").read()
    i = s.index("{", s.index("EBF_CATALOG"))
    data, _ = json.JSONDecoder().raw_decode(s[i:])
    return [(c["slug"], c["name"]) for c in data["cats"]]


def main():
    if len(sys.argv) < 2:
        sys.exit("Give me one link from EPN's 'Create a promotable link' tool.")

    sample = sys.argv[1].strip()
    parts = urlsplit(sample)
    q = dict(parse_qsl(parts.query, keep_blank_values=True))

    campid = q.get("campid")
    if not campid:
        sys.exit("That link has no campid in it - nothing written. "
                 "Paste the link exactly as EPN generated it.")

    # Everything except the search term itself is reused verbatim.
    tracking = {k: v for k, v in q.items() if k != "_nkw"}
    print("campaign id : %s" % campid)
    print("tracking    : %s" % ", ".join("%s=%s" % kv for kv in sorted(tracking.items())
                                         if kv[0] != "campid"))

    rows = []
    for slug, name in departments():
        term = TERMS.get(slug)
        if not term:
            print("  no search term for %s - skipped" % slug)
            continue
        params = dict(tracking)
        params["_nkw"] = term
        url = urlunsplit((parts.scheme, parts.netloc, "/sch/i.html",
                          urlencode(params), ""))
        rows.append({
            "category": slug,
            "store": "eBay",
            "label": "See today’s eBay deals",
            "url": url,
        })

    io.open(OUT, "w", encoding="utf-8", newline="").write(
        json.dumps(rows, indent=1, ensure_ascii=False) + "\n")
    print("\nwrote %s with %d departments" % (OUT.name, len(rows)))


if __name__ == "__main__":
    main()
