#!/usr/bin/env python3
"""The coupon importer, against the shapes CJ really sends.

The fixture below is not invented: it is the field set and the exact date
format from probe run 51156955239, including the "US, IL, JP, KR" targeting
on a real Budget Pet Care coupon and the trailing ".0" on every timestamp.
"""
import importlib.util
import sys
from datetime import datetime, timezone
from pathlib import Path
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("cjc", HERE / "import-cj-coupons.py")
cjc = importlib.util.module_from_spec(spec)
sys.modules["cjc"] = cjc
spec.loader.exec_module(cjc)

XML = """<?xml version="1.0"?><cj-api><links>
 <link><advertiser-name>Budget Pet Care</advertiser-name>
  <link-name>Biting Season is Back</link-name><coupon-code>SUMMER12</coupon-code>
  <promotion-start-date>2025-05-01 09:07:00.0</promotion-start-date>
  <promotion-end-date>2027-12-30 18:30:00.0</promotion-end-date>
  <promotion-type>Coupon</promotion-type>
  <targeted-countries>US, IL, JP, KR</targeted-countries>
  <clickUrl>https://cj/1</clickUrl></link>
 <link><advertiser-name>Budget Pet Care</advertiser-name>
  <link-name>Holiday Season Sale</link-name><coupon-code>HDAYSALE</coupon-code>
  <promotion-start-date>2026-11-03 07:03:00.0</promotion-start-date>
  <promotion-end-date>2026-12-30 18:30:00.0</promotion-end-date>
  <promotion-type>Coupon</promotion-type><targeted-countries>US</targeted-countries>
  <clickUrl>https://cj/2</clickUrl></link>
 <link><advertiser-name>Dead Store</advertiser-name>
  <link-name>Black Friday</link-name><coupon-code>BF50</coupon-code>
  <promotion-start-date>2026-11-20 00:00:00.0</promotion-start-date>
  <promotion-end-date>2026-12-01 00:00:00.0</promotion-end-date>
  <promotion-type>Coupon</promotion-type><targeted-countries>US</targeted-countries>
  <clickUrl>https://cj/3</clickUrl></link>
 <link><advertiser-name>Future Store</advertiser-name>
  <link-name>New Year</link-name><coupon-code>NY27</coupon-code>
  <promotion-start-date>2027-01-01 00:00:00.0</promotion-start-date>
  <promotion-end-date>2027-01-31 00:00:00.0</promotion-end-date>
  <promotion-type>Coupon</promotion-type><targeted-countries>US</targeted-countries>
  <clickUrl>https://cj/4</clickUrl></link>
 <link><advertiser-name>Europe Only</advertiser-name>
  <link-name>Payday</link-name><coupon-code>EUR10</coupon-code>
  <promotion-start-date>2026-12-01 00:00:00.0</promotion-start-date>
  <promotion-end-date>2027-12-01 00:00:00.0</promotion-end-date>
  <promotion-type>Coupon</promotion-type><targeted-countries>NL, DE</targeted-countries>
  <clickUrl>https://cj/5</clickUrl></link>
 <link><advertiser-name>No Code Store</advertiser-name>
  <link-name>Sale</link-name><coupon-code>null</coupon-code>
  <promotion-end-date>2027-12-01 00:00:00.0</promotion-end-date>
  <promotion-type>Coupon</promotion-type><targeted-countries>US</targeted-countries>
  <clickUrl>https://cj/6</clickUrl></link>
 <link><advertiser-name>Forever Store</advertiser-name>
  <link-name>Always on</link-name><coupon-code>ALWAYS</coupon-code>
  <promotion-type>Coupon</promotion-type><targeted-countries>null</targeted-countries>
  <clickUrl>https://cj/7</clickUrl></link>
</links></cj-api>"""

NOW = datetime(2026, 12, 22, 20, 0, 0, tzinfo=timezone.utc)
links = list(ET.fromstring(XML).iter("link"))
got = cjc.best_per_store(links, NOW, log=lambda *a: None)

ok = fail = 0
def check(label, actual, want):
    global ok, fail
    good = actual == want
    print("  %-4s %-52s %s" % ("ok" if good else "FAIL", label, actual))
    if good: ok += 1
    else:
        fail += 1
        print("       wanted: %r" % (want,))

check("CJ's '.0' timestamps parse",
      cjc.when("2026-12-30 18:30:00.0"),
      datetime(2026, 12, 30, 18, 30, tzinfo=timezone.utc))
check("a date with no time still parses",
      cjc.when("2026-12-30"), datetime(2026, 12, 30, tzinfo=timezone.utc))
check("'null' is not a date", cjc.when("null"), None)

check("a coupon that ended is dropped", "dead store" in got, False)
check("a coupon that has not started is dropped", "future store" in got, False)
check("a coupon that skips the US is dropped", "europe only" in got, False)
check("a link with no code is dropped", "no code store" in got, False)
check("no targeting at all means it serves the US", "forever store" in got, True)

check("one coupon per store, not 28", len([k for k in got if k == "budget pet care"]), 1)
check("the longest-running one wins", got["budget pet care"]["code"], "SUMMER12")
check("the end date is written as the browser reads it",
      got["budget pet care"]["ends"], "2027-12-30T18:30:00")
check("a coupon with no end date is kept, with an empty end",
      got["forever store"]["ends"], "")
check("the store name is kept as CJ spells it",
      got["budget pet care"]["store"], "Budget Pet Care")

check("US is matched whole, not as a substring",
      cjc.serves_us("AUS, RUS"), False)
check("US in a list is found", cjc.serves_us("GB, US, CA"), True)

print("\n%d passed, %d failed" % (ok, fail))
sys.exit(1 if fail else 0)
