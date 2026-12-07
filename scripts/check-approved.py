#!/usr/bin/env python3
"""Which merchants are we approved for but not actually selling?

That question has been asked by hand several times and each time it found
money sitting idle: Perfumania was approved since launch and contributing
nothing while all 140 perfumes on the site came from one other store. Asking
it by hand means it only gets asked when somebody remembers.

So it runs with every product refresh now. Three outcomes per merchant:

  SELLING       already in STORES, products are on the site
  WORTH ADDING  approved, the feed has products, we import none of them
  EMPTY FEED    approved, but the feed genuinely has nothing in it

That last one matters as much as the first. zChocolat is joined and approved
and returns zero products with every filter removed, and time was spent
chasing it before that was established. A merchant with no feed is finished,
not pending, and this file says so in writing so it is not chased again.

CJ answered this in writing on 1 Dec 2026, case #01931481: an advertiser can
publish promotional links, product listings, or both, and several of ours have
chosen links only. CJ named Tenergy, Trampoline Parts and Supply,
SilverRushStyle, NordPass and Surfshark. So an EMPTY FEED here is a settled
answer, not a pending one, and no subscription or wait changes it - CJ said
plainly that creating a Product Feed Export subscription does not make product
data appear if the advertiser never provided any. These stores earn through
their promotional links instead, which is what data/offers.json is for. Do not
open another support case about them; ask the advertiser directly via
Account > Inbox if it is worth asking at all.

Writes data/approved-not-selling.json and prints a summary. It never changes
the importer or the site - it only reports.
"""

import json
import os
import re
import subprocess
import sys

import net  # one shared way to call outside services
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CID = "8132289"           # our CJ company id
PID = "101933046"         # the website property the links are tracked to
ENDPOINT = "https://ads.api.cj.com/query"
LOOKUP = "https://advertiser-lookup.api.cj.com/v3/advertiser-lookup"
OUT = ROOT / "data" / "approved-not-selling.json"


def token():
    t = (os.environ.get("CJ_PAT") or "").strip()
    if t:
        return t
    f = ROOT / "scripts" / ".cj-token"
    if f.exists():
        return f.read_text().strip()
    sys.exit("No CJ token: set CJ_PAT, or create scripts/.cj-token")


TOKEN = token()


# The whole run's allowance for talking to CJ. The workflow kills this step
# at 8 minutes; finishing at 6 means we stop ourselves, with a sentence
# saying why, instead of being cut off mid-sentence by the runner.
#
# This is the fix for 7 Dec. --max-time 120 capped each call and nothing
# capped the total, so one call per advertiser times twenty slow answers was
# forty minutes with no ceiling. See scripts/net.py.
BUDGET = net.Budget(360, "check-approved")


def curl(url, data=None, want_timeout=30):
    """One place for the HTTP calls, so the token is set the same way twice.

    Now also: a per-call deadline that cannot outlive the run's budget, and a
    retry for the kinds of failure retrying can actually fix. A 404 or a 401
    is an answer and comes straight back; a timeout, a dropped connection, a
    429 or a 5xx is CJ having a moment and is worth asking again.

    Returns the body, as before. Callers already cope with an empty string,
    and this step is continue-on-error in the workflow precisely because the
    merchant report matters less than the prices.
    """
    label = url.split("?")[0][-52:]
    body = ""
    for attempt in net.attempts(BUDGET, tries=3, base=2.0, label=label):
        per_call = int(BUDGET.timeout_for(want_timeout))
        cmd = ["curl", "-sS", "--max-time", str(per_call),
               "-w", "\n%{http_code}", url,
               "-H", "Authorization: Bearer " + TOKEN]
        if data is not None:
            cmd += ["-H", "Content-Type: application/json", "--data-binary", data]
        r = subprocess.run(cmd, capture_output=True, text=True)

        body, _, status = (r.stdout or "").rpartition("\n")
        if r.returncode != 0:
            # curl could not complete at all: 28 timed out, 7 refused, 35 TLS.
            # All worth another go.
            continue
        if status.isdigit() and net.is_transient(status=int(status)):
            continue
        return body
    print("  giving up on %s after %d tries" % (label, attempt))
    return body


def joined_advertisers():
    """Every advertiser CJ says we are joined to, as (id, name).

    This is the REST lookup rather than the GraphQL API because GraphQL
    answers questions about products, and an advertiser with no products
    would simply not appear there - which is exactly the case we want to
    catch rather than miss.

    This call MUST be paginated. CJ's advertiser-lookup defaults to 25
    records per page and gives no indication that it truncated anything --
    no count, no next-page marker, just 25 rows. This function asked for one
    page and took what came, so for as long as the account had more than 25
    joined advertisers it silently reported only the first 25. On 2 Dec 2026
    that hid four joined advertisers, two of which had products we were not
    importing: GroundLuxe (54) and Abelssoft (98). The whole point of this
    file is to find money sitting idle, and a truncated list made it report
    "nothing worth adding" while two feeds sat there.
    """
    out = []
    seen = set()
    for page in range(1, 21):          # 20 pages x 100 = 2,000, far above need
        url = "%s?%s" % (LOOKUP, urllib.parse.urlencode({
            "requestor-cid": CID,
            "advertiser-ids": "joined",
            "page-number": page,
            "records-per-page": 100,
        }))
        body = curl(url)
        try:
            root = ET.fromstring(body)
        except ET.ParseError:
            if page == 1:
                sys.exit("CJ advertiser lookup did not return XML:\n" + body[:400])
            break                      # a later page failing is the end of the list

        rows = 0
        for adv in root.iter("advertiser"):
            aid = (adv.findtext("advertiser-id") or "").strip()
            name = (adv.findtext("advertiser-name") or "").strip()
            rows += 1
            if aid and aid not in seen:
                seen.add(aid)
                out.append((aid, name or ("advertiser " + aid)))
        if rows < 100:                 # a short page is the last page
            break
    return out


def product_count(advertiser_id):
    """How many products this advertiser actually publishes to us.

    limit:1 because the only thing wanted is totalCount. Returns None when
    CJ answers with something unexpected, so a network hiccup is not written
    down as 'this merchant has no products'.
    """
    q = ('{ products(companyId:"%s", partnerStatus:JOINED, partnerIds:["%s"], '
         'limit:1, offset:0){ totalCount } }' % (CID, advertiser_id))
    raw = curl(ENDPOINT, json.dumps({"query": q}))
    try:
        d = json.loads(raw)
        return int(d["data"]["products"]["totalCount"])
    except Exception:
        return None


def importer_advertiser_ids():
    """The advertiser ids the importer pulls from, read from its STORES list.

    Read out of the source rather than duplicated here, so this check cannot
    drift out of step with what the site actually sells.
    """
    src = (ROOT / "scripts" / "import-cj.py").read_text(encoding="utf-8")
    m = re.search(r"^STORES\s*=\s*\[(.*?)^\]", src, re.S | re.M)
    if not m:
        sys.exit("Could not find the STORES list in scripts/import-cj.py")
    block = m.group(1)
    # Each live entry looks like ("Name", "1234567", 140, "dept", ...).
    # Commented-out lines are skipped so a disabled store counts as not selling.
    ids = {}
    for line in block.splitlines():
        if line.lstrip().startswith("#"):
            continue
        e = re.search(r'\(\s*"([^"]+)"\s*,\s*"(\d+)"', line)
        if e:
            ids[e.group(2)] = e.group(1)
    return ids


# Advertisers we are joined to and will never import, on store policy.
# They are not a volume question, so counting their products and listing
# them as "worth adding" every six hours is how the decision gets made
# again by someone who did not make it the first time. The report names
# them under their own heading, with the reason, and never recommends
# them.
REFUSED = {
    "7889430": "Abracadabra NYC - costume shop; a large share of the feed "
               "is lingerie and 'sexy' costumes. Family deals site. "
               "MJ, 30 Nov 2026: 'we don't have anything with them'.",
    "1989180": "Cashmere Boutique - dropped 1 Dec 2026. 113 of the first "
               "123 rows carried image URLs that 404, leaving 7 products, and "
               "their public reviews allege cheap knock-offs photographed with "
               "other retailers' images. Seven products is not worth the risk "
               "to a site whose whole claim is that the prices are real.",
    "2871603": "Trinity Road Websites - Catholic devotional goods. CJ files "
               "them under Apparel & Accessories, so importing would fill "
               "fashion with rosaries. Left out on MJ's call.",
}


def live_link_ids(advertiser_id):
    """Every text-link id CJ currently serves for this advertiser.

    A retired link keeps working as a URL but earns nothing and can land the
    shopper on a dead page, and CJ gives no notice when one goes. The only
    way to know is to ask what is live and compare.
    """
    url = "https://link-search.api.cj.com/v2/link-search?" + urllib.parse.urlencode({
        "website-id": PID,
        "advertiser-ids": advertiser_id,
        "link-type": "text link",
        "records-per-page": 100,
        "page-number": 1,
    })
    body = curl(url)
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return None
    return {(l.findtext("link-id") or "").strip() for l in root.iter("link")}


def audit_offers():
    """Check data/offers.json: are the links still live, and has any expired?

    Added 2 Dec 2026, after two of the six offer cards turned out to point at
    links CJ had retired - Perfumania's Black Friday link and SwitchBot's -
    and the Perfumania card was still announcing a sale that had finished
    five days earlier. Nothing was watching, so nothing said so.
    """
    path = ROOT / "data" / "offers.json"
    try:
        offers = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []

    today = datetime.now(timezone.utc).date().isoformat()
    cache, problems = {}, []

    for o in offers:
        store = o.get("store", "?")
        ends = o.get("ends")
        if ends and ends < today:
            problems.append({"store": store, "id": o.get("id"),
                             "problem": "expired", "detail": "ended " + ends})

        aid = o.get("advertiserId")
        m = re.search(r"click-\d+-(\d+)-", o.get("url", ""))
        if not aid or not m:
            problems.append({"store": store, "id": o.get("id"),
                             "problem": "unverifiable",
                             "detail": "no advertiserId or no CJ link id in the url"})
            continue
        if aid not in cache:
            cache[aid] = live_link_ids(aid)
        live = cache[aid]
        if live is None:
            continue                      # CJ did not answer; not evidence of a dead link
        if m.group(1) not in live:
            problems.append({"store": store, "id": o.get("id"),
                             "problem": "dead_link",
                             "detail": "CJ no longer serves link " + m.group(1)})
    return problems


def main():
    selling = importer_advertiser_ids()
    joined = joined_advertisers()
    if not joined:
        sys.exit("CJ returned no joined advertisers - refusing to write a "
                 "report that would wrongly look like everything was dropped.")

    worth_adding, empty, unknown, already, refused = [], [], [], [], []

    for aid, name in sorted(joined, key=lambda x: x[1].lower()):
        if aid in selling:
            already.append({"name": name, "id": aid})
            continue
        if aid in REFUSED:
            refused.append({"name": name, "id": aid, "why": REFUSED[aid]})
            continue
        n = product_count(aid)
        row = {"name": name, "id": aid, "products": n}
        if n is None:
            unknown.append(row)
        elif n > 0:
            worth_adding.append(row)
        else:
            empty.append(row)

    worth_adding.sort(key=lambda r: -r["products"])

    report = {
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "joined_total": len(joined),
        "selling_now": already,
        "worth_adding": worth_adding,
        "refused_on_policy": refused,
        "empty_feeds": empty,
        "could_not_check": unknown,
        "offer_problems": audit_offers(),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print("Joined advertisers: %d" % len(joined))
    print("Already selling:    %d" % len(already))
    print()
    if worth_adding:
        print("APPROVED BUT NOT SELLING - these have products we are not listing:")
        for r in worth_adding:
            print("   %-34s id %-9s %6d products" % (r["name"][:34], r["id"], r["products"]))
        print()
        print("   Add to STORES in scripts/import-cj.py to start earning from them.")
    else:
        print("Nothing approved is going unsold. Every merchant with a feed is on the site.")
    if empty:
        print()
        print("Approved but the feed is genuinely empty - nothing to import, do not chase:")
        for r in empty:
            print("   %-34s id %s" % (r["name"][:34], r["id"]))
    if unknown:
        print()
        print("Could not check (CJ did not answer cleanly) - will retry next run:")
        for r in unknown:
            print("   %-34s id %s" % (r["name"][:34], r["id"]))
    problems = report["offer_problems"]
    if problems:
        print()
        print("PARTNER OFFER CARDS NEEDING ATTENTION (data/offers.json):")
        for r in problems:
            print("   %-16s %-14s %s" % (r["store"][:16], r["problem"], r["detail"]))
    else:
        print()
        print("Partner offer cards: all links live, none expired.")
    print()
    print("Written to %s" % OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
