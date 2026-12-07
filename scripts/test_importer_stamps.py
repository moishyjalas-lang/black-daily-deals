#!/usr/bin/env python3
"""Both importers must stamp every offer with when it was actually seen.

Why this is a test and not a comment
------------------------------------
The freshness rules were built, tested and correct on 7 Dec, and they held
the whole catalogue back: 2,366 products, 0 publishable, every one "never
verified". The rules were never the problem -- nothing was feeding them. If
the stamp call is ever removed or moved out of the row loop, the storefront
goes quietly empty again and the only visible symptom is a number in a
report. So it is checked here.

The Rakuten half runs the real importer on a synthetic catalogue: the real
parser, the real price guard, the real classifier, the real stamping, writing
to a temp file via RAKUTEN_OUT so the live catalogue is untouched.
"""
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
FAILED = []


def check(label, got, want):
    if got == want:
        print("  ok    %-50s %s" % (label, got))
    else:
        print("  FAIL  %-50s got %r, wanted %r" % (label, got, want))
        FAILED.append(label)


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / (name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def feed_row(pid, title, advcat, sale, retail, brand):
    f = [""] * 26
    f[0], f[1], f[3] = pid, title, advcat
    f[5] = "https://click.linksynergy.com/deeplink?id=x&murl=https://example.com/" + pid
    f[6] = "https://cdn.example.com/%s.jpg" % pid
    # field 11 is the discount amount. The importer proves
    # retail(14) - discount(11) == sale(13) on the way in and aborts if that
    # identity breaks, so the fixture has to satisfy it.
    f[10] = "%.2f" % (retail - sale)
    f[11] = "amount"
    f[12] = "%.2f" % sale     # field 13 = SALE, before retail. Not a typo.
    f[13] = "%.2f" % retail   # field 14 = RETAIL
    f[16], f[20], f[22], f[25] = brand, "Anker SOLIX", "in-stock", "USD"
    return "|".join(f)


def rakuten():
    print("Rakuten importer, run for real on a synthetic catalogue:")
    work = pathlib.Path(tempfile.mkdtemp(prefix="stamp-"))
    feed = work / "53552_4782524_mp.txt"
    feed.write_text("\n".join([
        "HDR|53552|Anker SOLIX|20261207",
        feed_row("53552-T1", "Anker SOLIX C1000 Portable Power Station",
                 "C1000", 499.0, 999.0, "Anker"),
        feed_row("53552-T2", "soundcore Space One Headphones",
                 "headphone", 79.0, 99.0, "soundcore"),
        "TRL|2"]) + "\n")
    out = work / "out.json"

    env = dict(os.environ, RAKUTEN_OUT=str(out))
    before = datetime.now(timezone.utc)
    r = subprocess.run([sys.executable, str(SCRIPTS / "import-rakuten.py"), str(feed)],
                       capture_output=True, text=True, env=env, timeout=300)
    if not out.exists():
        print("  FAIL  the importer wrote nothing")
        print((r.stdout or "")[-600:])
        print((r.stderr or "")[-400:])
        FAILED.append("rakuten import produced no file")
        return
    after = datetime.now(timezone.utc)
    offers = json.loads(out.read_text())

    check("products imported", len(offers), 2)
    if not offers:
        return
    o = offers[0]
    check("every offer carries last_verified",
          all(x.get("last_verified") for x in offers), True)
    check("verified_by names the source kind", o.get("verified_by"), "merchant_file")
    check("availability is what the feed said", o.get("availability"), "in_stock")
    check("the expiry is labelled as ours", o.get("expiry_is_our_policy"), True)

    seen = datetime.fromisoformat(o["last_verified"])
    check("last_verified is this run, not a guess",
          before.replace(microsecond=0) - timedelta(seconds=2) <= seen <= after, True)

    # merchant_file is a 72h window. Read from the rules rather than repeated
    # here, so the test follows the policy instead of freezing a number.
    rules = load("offer_rules")
    want = rules.FRESH_WINDOW_HOURS["merchant_file"]
    gap = datetime.fromisoformat(o["expires"]) - seen
    check("expiry is the merchant_file window (%dh)" % want,
          round(gap.total_seconds() / 3600), want)

    shown, held = rules.partition(offers)
    check("a freshly stamped offer is publishable", (len(shown), len(held)), (2, 0))

    # The point of the whole exercise: unstamped offers are held back.
    naked = [{k: v for k, v in o.items()
              if k not in ("last_verified", "verified_by", "expires")}]
    s2, h2 = rules.partition(naked)
    check("an unstamped offer is still held back", (len(s2), len(h2)), (0, 1))


def cj_calls_stamp():
    print("\nCJ importer:")
    # The CJ importer needs live API credentials, so it cannot be run here.
    # What can be checked is that the stamp is called inside the row loop and
    # with the right source kind -- which is what would get lost in an edit.
    text = (SCRIPTS / "import-cj.py").read_text()
    check("calls offer_rules.stamp", "offer_rules.stamp(" in text, True)
    check("stamps as a network feed", 'method="network_feed"' in text, True)
    check("stamps before appending",
          text.index("offer_rules.stamp(") < text.index("out.append(offer)"), True)
    check("records availability as given",
          '"availability": ("in_stock" if avail else None)' in text, True)


def main():
    rakuten()
    cj_calls_stamp()
    if FAILED:
        print("\n%d check(s) failed" % len(FAILED))
        return 1
    print("\nAll stamping checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
