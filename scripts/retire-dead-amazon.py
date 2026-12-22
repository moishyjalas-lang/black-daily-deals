#!/usr/bin/env python3
"""Job 8, the Amazon half: retire ASINs that have genuinely died.

WHY AMAZON NEEDED ITS OWN ANSWER

CJ and Rakuten clean themselves. Every refresh re-imports the whole feed, so
an item the merchant drops simply stops existing in the catalogue. There is no
code for it; it is a property of re-importing.

Amazon cannot work that way. The Associates licence lets us keep ASINs
indefinitely and nothing else -- no prices, no titles, no images -- so the
mapping in data/amazon-asins.json is permanent by design. Nothing re-imports
it, so nothing removes from it, and a dead ASIN stays mapped for ever.

TWO COSTS; ONE WAS ALREADY FIXED

The visible cost was dead items showing as deals, and that is fixed: the 15%
floor in both JS readers stops anything out of stock or back under 15% from
being shown, and current_counts() stopped counting them toward shelf fill.

What is left is the budget. The price engine checks 80 ASINs every five
minutes against a daily cap Amazon sets, and every long-dead ASIN in that
rotation is a lookup not spent on a live product. At 485 dead of 11,202 that
is about 4% of every rotation spent on things nobody can buy.

OUT OF STOCK IS NOT DEAD

The careful part, and the reason for a ledger. Things come back: a popular
item sells out for a week and returns, and retiring it would throw away a
mapping we are allowed to keep and would have to pay a search to rediscover.
live_prices holds only the LAST check, so it cannot tell a one-day blip from
a three-week disappearance.

So the amazon_dead table records when each ASIN was FIRST seen dead, and the
row is deleted the moment it is seen good again -- the clock is thrown away,
not paused. Only an unbroken absence reaches the threshold. Proved before
shipping: a test ASIN marked out of stock landed on the ledger, and marking
it in stock again cleared it.

WHY THE LEDGER IS MAINTAINED IN SQL

The first version of this script read live_prices with the public key and got
a correct 401 -- anon access to that table was revoked on purpose so Amazon
prices can only be read through live_prices_fresh. Rather than hand a script
the service-role key for three statements, the statements are a database
function, amazon_dead_sweep(), and run as one transaction. That also closed a
race the script had: it read the live table, then wrote the ledger, and a
price-engine rotation landing in between could resurrect an ASIN moments
after it had been recorded dead.

So this script does the half that touches files: read which ASINs are ripe
(from the amazon_ready_to_retire view, which the public key may read) and move
them out of the mapping.

WHAT RETIREMENT MEANS

Retired ASINs move to data/amazon-retired.json rather than being deleted. We
are allowed to keep an ASIN, the record costs nothing, and keeping it stops
the next search re-adding something already judged dead. It is a move, not a
loss, and it is reversible by hand.

Run with --apply to write. The default prints what it would do and changes
nothing.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASINS = ROOT / "data" / "amazon-asins.json"
RETIRED = ROOT / "data" / "amazon-retired.json"

API = "https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1"
ANON = "sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j"   # read-only

# Never retire more than this in one run. A bad Amazon day -- a regional
# outage, or a throttled rotation returning unavailable for everything -- must
# not be able to empty the catalogue before anyone notices. The threshold
# itself (21 days) lives in the amazon_ready_to_retire view.
MAX_RETIRE = 200


def log(msg: str) -> None:
    print(msg, flush=True)


def call(path: str, method: str = "GET", body=None):
    svc = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    k = svc or ANON
    headers = {"apikey": k, "Authorization": f"Bearer {k}",
               "accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(
        f"{API}/{path}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers=headers)
    with urllib.request.urlopen(req, timeout=90) as r:
        raw = r.read().decode().strip()
    return json.loads(raw) if raw else []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true",
                    help="actually retire the ripe ASINs")
    ap.add_argument("--sweep", action="store_true",
                    help="run the ledger sweep first (needs the service key)")
    args = ap.parse_args()

    if args.sweep:
        if not os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip():
            log("--sweep needs SUPABASE_SERVICE_ROLE_KEY; skipping the sweep "
                "and reporting on the ledger as it stands.")
        else:
            try:
                res = call("rpc/amazon_dead_sweep", method="POST", body={})
                row = res[0] if isinstance(res, list) and res else res or {}
                log(f"ledger swept: {row.get('recovered', '?')} recovered, "
                    f"{row.get('newly_dead', '?')} newly dead, "
                    f"{row.get('still_dead', '?')} still dead")
            except urllib.error.HTTPError as exc:
                log(f"sweep failed ({exc.code}); reporting only.")

    try:
        ripe = call("amazon_ready_to_retire?select=external_id,first_dead_at,"
                    "days_dead,last_status&order=first_dead_at.asc&limit=5000")
    except urllib.error.HTTPError as exc:
        log(f"could not read amazon_ready_to_retire ({exc.code}).")
        return 1

    log(f"ASINs out of stock or unavailable for 21+ unbroken days: {len(ripe)}")
    if not ripe:
        log("nothing to retire. The ledger needs 21 days of unbroken absence "
            "before anything qualifies, which is the point.")
        return 0

    capped = False
    if len(ripe) > MAX_RETIRE:
        capped = True
        log(f"  CAP: {len(ripe)} exceeds {MAX_RETIRE} in one run; taking the "
            f"oldest {MAX_RETIRE} only. A number this large is more likely an "
            f"Amazon outage than {len(ripe)} discontinued products, so read "
            f"the log before trusting it.")
        ripe = ripe[:MAX_RETIRE]

    drop = {r["external_id"] for r in ripe}
    doc = json.loads(ASINS.read_text(encoding="utf-8"))
    rows = doc.get("asins", [])
    keep = [r for r in rows if r.get("asin") not in drop]
    gone = [r for r in rows if r.get("asin") in drop]

    log(f"of those, {len(gone)} are currently mapped")
    if not args.apply:
        log("")
        log("DRY RUN. Nothing written. Re-run with --apply.")
        for r in ripe[:10]:
            log(f"    would retire {r['external_id']}  "
                f"{r.get('days_dead')} days dead  ({r.get('last_status')})")
        return 0

    if not gone:
        log("none of them are in the mapping any more; nothing to do.")
        return 0

    now = datetime.now(timezone.utc).isoformat()
    old = json.loads(RETIRED.read_text(encoding="utf-8")) if RETIRED.exists() \
        else {"retired": []}
    seen = {r.get("asin") for r in old.get("retired", [])}
    days = {r["external_id"]: r.get("days_dead") for r in ripe}
    for r in gone:
        if r.get("asin") in seen:
            continue
        old.setdefault("retired", []).append(
            {**r, "retired_at": now,
             "reason": f"not buyable for {days.get(r.get('asin'))} unbroken days"})
    RETIRED.write_text(json.dumps(old, indent=1, sort_keys=True) + "\n",
                       encoding="utf-8")

    doc["asins"] = keep
    if isinstance(doc.get("counts"), dict):
        doc["counts"]["asins"] = len(keep)
    ASINS.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n",
                     encoding="utf-8")

    log(f"retired {len(gone)}: {len(rows)} -> {len(keep)} mapped")
    log(f"  moved to {RETIRED.relative_to(ROOT)}, not deleted -- we may keep "
        f"an ASIN, and keeping it stops the next search re-adding something "
        f"already judged dead.")
    if capped:
        log("  (capped run: the rest go next time)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
