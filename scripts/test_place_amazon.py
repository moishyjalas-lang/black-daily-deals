#!/usr/bin/env python3
"""Offline test for place-amazon-products.py and report-unmapped-amazon-nodes.py.

Amazon's eligibility review had not finished when these were written, so there
is no live response to run against. Rather than claim the scripts work, this
builds a FIXTURE in the shape of a real getItems response -- field for field
from the `resources` list in scripts/fetch-amazon-prices.py: images.primary.large,
itemInfo.title, itemInfo.externalIds, itemInfo.byLineInfo, offersV2.listings.price
and browseNodeInfo.browseNodes -- and pushes it through that script's own
extract() to produce the data/amazon-live.json shape. So the thing under test
is fed by the real writer, not by a hand-written copy of its output that could
drift from it.

What it proves:
  - a product whose nodes agree lands on that shelf
  - a product whose nodes disagree inside one department lands on the
    department front with NO shelf, never on one of the two shelves
  - a product whose nodes disagree across departments is HELD, not guessed
  - a product with a node we have no row for is HELD and reported by name
  - a gift card is dropped, because Amazon pays 0% on them
  - a product with no browse nodes at all is HELD
  - price, image and URL are copied, never invented, and a product without a
    price comes out without one
  - a missing, empty, unparseable or item-less input writes NOTHING and
    exits 0, so a failed fetch can never blank a good placement file

Run: python3 scripts/test_place_amazon.py
"""
import hashlib
import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

spec = importlib.util.spec_from_file_location(
    "fetch_amazon", ROOT / "scripts" / "fetch-amazon-prices.py")
fetch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch)

PLACE = ROOT / "scripts" / "place-amazon-products.py"
REPORT = ROOT / "scripts" / "report-unmapped-amazon-nodes.py"

fails = []


def check(label, got, want):
    ok = got == want
    print("  %-4s %-64s %s" % ("ok" if ok else "FAIL", label, got))
    if not ok:
        fails.append("%s: got %r, wanted %r" % (label, got, want))


def node(nid, display, context=None):
    n = {"id": nid, "contextFreeName": context or display}
    if display is not None:
        n["displayName"] = display
    return n


def item(asin, title, browse, price=None, image=True, brand="Acme", upc=None):
    """One item in the shape Amazon's getItems returns it."""
    it = {
        "asin": asin,
        "detailPageURL": "https://www.amazon.com/dp/%s?tag=everydaybl079-20" % asin,
        "itemInfo": {
            "title": {"displayValue": title, "label": "Title"},
            "byLineInfo": {"brand": {"displayValue": brand, "label": "Brand"}},
        },
        "browseNodeInfo": {"browseNodes": browse},
    }
    if upc:
        it["itemInfo"]["externalIds"] = {"upcs": {"displayValues": [upc]}}
    if image:
        it["images"] = {"primary": {"large": {
            "url": "https://m.media-amazon.com/images/I/%s.jpg" % asin,
            "height": 500, "width": 500}}}
    if price is not None:
        it["offersV2"] = {"listings": [{
            "id": "listing-%s" % asin,
            "price": {"money": {"amount": price, "currency": "USD",
                                "displayAmount": "$%.2f" % price}},
            "availability": {"type": "Now"},
            "condition": {"value": "New"},
            "isBuyBoxWinner": True,
        }]}
    return it


# --------------------------------------------------------------- the fixture

RESPONSE = {"itemsResult": {"items": [
    # 1. nodes agree -> electronics / Audio
    item("B0TESTAUD1", "Soundcore Q30 Over-Ear Headphones",
         [node("12097479011", "Over-Ear Headphones"),
          node("172541", "Headphones"),
          node("172282", "Electronics")],
         price=59.99, upc="194644093563"),
    # 2. only a top-level store node -> pets, department front, no shelf
    item("B0TESTPET2", "Mystery Pet Thing, Unclassified",
         [node("2619533011", "Pet Supplies")],
         price=18.00),
    # 3. two shelves in ONE department -> electronics front, no shelf
    item("B0TESTAMB3", "Phone Case and Earbuds Bundle",
         [node("2407749011", "Cell Phone Basic Cases"),
          node("172541", "Headphones")],
         price=25.49),
    # 4. shelves in TWO departments -> HELD
    item("B0TESTCON4", "Dog Toy and Monitor Bundle",
         [node("2975359011", "Dog Toys"),
          node("1292115011", "Computer Monitors")],
         price=99.00),
    # 5. a node we have no row for -> HELD, and the report must name it
    item("B0TESTUNK5", "Hydroponic Window Herb Wall",
         [node("3736561", "Hydroponic Growing Systems"),
          node("3736541", "Indoor Gardening & Hydroponics")],
         price=74.95),
    # 6. gift card -> dropped, not stock (Amazon pays 0%)
    item("B0TESTGFT6", "Amazon.com Gift Card in a Birthday Envelope",
         [node("2238192011", "Gift Cards")],
         price=50.00),
    # 7. no browse nodes at all -> HELD
    item("B0TESTNON7", "Thing Amazon Filed Nowhere", [], price=12.00),
    # 8. only an ambiguous root, deliberately not in ROOTS -> HELD
    item("B0TESTSPO8", "Generic Sporting Good",
         [node("3375251", "Sports & Outdoors")],
         price=40.00),
    # 9. no price and no image: nothing may be invented for it
    item("B0TESTNOP9", "Cordless Drill, Out of Stock",
         [node("328182011", "Cordless Drills")],
         price=None, image=False),
    # 10. displayName missing: extract() falls back to contextFreeName
    item("B0TESTCTX10", "Cat Litter, 40 lb",
         [node("15327871", None, "Cat Litter")],
         price=22.99),
]}}


def live_payload():
    """Run the fixture through the fetcher's own extract()."""
    items = {}
    for it in RESPONSE["itemsResult"]["items"]:
        rec = fetch.extract(it)
        items[rec["asin"]] = rec
    return {"note": "test fixture", "fetchedAt": "2026-12-18T12:00:00+00:00",
            "marketplace": "www.amazon.com", "partnerTag": "everydaybl079-20",
            "counts": {"asins": len(items)}, "errors": [], "items": items}


def run(script, *args):
    out = subprocess.run([sys.executable, str(script), *args],
                         capture_output=True, text=True)
    return out.returncode, out.stdout + out.stderr


def main():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="amazon-place-test-"))
    live = tmp / "amazon-live.json"
    placed = tmp / "amazon-placed.json"
    live.write_text(json.dumps(live_payload(), indent=1), encoding="utf-8")

    print("\nextract() produced these records from the fixture:")
    for asin, rec in sorted(json.loads(live.read_text())["items"].items()):
        print("   %-12s %-42s nodes=%s price=%s image=%s" % (
            asin, (rec.get("title") or "")[:42],
            [n["name"] for n in rec["browseNodes"]],
            rec.get("price"), bool(rec.get("image"))))

    print("\nplace-amazon-products.py against the fixture:")
    code, out = run(PLACE, "--in", str(live), "--out", str(placed))
    print(out.rstrip())
    check("place exits 0", code, 0)

    got = json.loads(placed.read_text(encoding="utf-8"))
    where = {p["asin"]: (p["category"], p["subcategory"]) for p in got["placed"]}
    held = {h["asin"] for h in got["held"]}
    dropped = {d["asin"] for d in got["dropped"]}

    print("\nplacements:")
    check("1 nodes agree           -> electronics / Audio",
          where.get("B0TESTAUD1"), ("electronics", "Audio"))
    check("2 root node only        -> pets, no shelf",
          where.get("B0TESTPET2"), ("pets", ""))
    check("3 two shelves, one dept -> electronics, no shelf",
          where.get("B0TESTAMB3"), ("electronics", ""))
    check("4 two departments       -> held, nothing placed",
          "B0TESTCON4" in held and "B0TESTCON4" not in where, True)
    check("5 unknown node          -> held",
          "B0TESTUNK5" in held and "B0TESTUNK5" not in where, True)
    check("6 gift card             -> dropped, not held, not placed",
          ("B0TESTGFT6" in dropped, "B0TESTGFT6" in where), (True, False))
    check("7 no browse nodes       -> held",
          "B0TESTNON7" in held, True)
    check("8 ambiguous root only   -> held",
          "B0TESTSPO8" in held, True)
    check("9 contextFreeName only  -> pets / Cat",
          where.get("B0TESTCTX10"), ("pets", "Cat"))

    print("\nnothing invented:")
    audio = [p for p in got["placed"] if p["asin"] == "B0TESTAUD1"][0]
    drill = [p for p in got["placed"] if p["asin"] == "B0TESTNOP9"][0]
    check("price copied from the fetch output", audio.get("price"), 59.99)
    check("image copied from Amazon's CDN", audio.get("image"),
          "https://m.media-amazon.com/images/I/B0TESTAUD1.jpg")
    check("gtin carried for /compare", audio.get("gtin"), "194644093563")
    check("no price in, no price out", "price" in drill, False)
    check("no image in, no image out", "image" in drill, False)
    check("drill still placed on its shelf", (drill["category"], drill["subcategory"]),
          ("tools", "Power Tools"))

    print("\nevery placement names a shelf the tree already has:")
    import category_tree
    depts, subs = category_tree.index()
    offenders = [p["asin"] for p in got["placed"]
                 if p["category"] not in depts
                 or (p["subcategory"] and (p["category"], p["subcategory"]) not in subs)]
    check("invented departments or shelves", offenders, [])

    print("\nfail-safe: a fetch that came back with nothing must not blank the file:")
    before = hashlib.sha256(placed.read_bytes()).hexdigest()[:16]
    missing = tmp / "not-there.json"
    code, out = run(PLACE, "--in", str(missing), "--out", str(placed))
    print(out.rstrip())
    check("missing input exits 0", code, 0)
    check("missing input left the good file alone",
          hashlib.sha256(placed.read_bytes()).hexdigest()[:16], before)

    empty = tmp / "empty.json"
    empty.write_text("", encoding="utf-8")
    code, out = run(PLACE, "--in", str(empty), "--out", str(placed))
    print(out.rstrip())
    check("empty input exits 0", code, 0)
    check("empty input left the good file alone",
          hashlib.sha256(placed.read_bytes()).hexdigest()[:16], before)

    noitems = tmp / "noitems.json"
    noitems.write_text(json.dumps({"fetchedAt": "x", "items": {}}),
                       encoding="utf-8")
    code, out = run(PLACE, "--in", str(noitems), "--out", str(placed))
    print(out.rstrip())
    check("input with no items exits 0", code, 0)
    check("input with no items left the good file alone",
          hashlib.sha256(placed.read_bytes()).hexdigest()[:16], before)

    broken = tmp / "broken.json"
    broken.write_text('{"items": {"B0": ', encoding="utf-8")
    code, out = run(PLACE, "--in", str(broken), "--out", str(placed))
    print(out.rstrip())
    check("truncated input exits 0", code, 0)
    check("truncated input left the good file alone",
          hashlib.sha256(placed.read_bytes()).hexdigest()[:16], before)

    print("\nreport-unmapped-amazon-nodes.py against the same fixture:")
    code, out = run(REPORT, "--in", str(live), "--json", str(tmp / "report.json"))
    print(out.rstrip())
    check("report exits 0", code, 0)
    rep = json.loads((tmp / "report.json").read_text(encoding="utf-8"))
    names = {r["name"]: r["count"] for r in rep["unmapped"]}
    check("names the node we have no row for",
          names.get("Hydroponic Growing Systems"), 1)
    check("names the ambiguous root as unmapped too",
          "Sports & Outdoors" in names, True)
    check("does not call a mapped node unmapped", "Headphones" in names, False)
    check("counts the held products", len(rep["held"]), 4)
    check("counts the products Amazon filed nowhere",
          len(rep["withoutBrowseNodes"]), 1)

    code, out = run(REPORT, "--in", str(missing))
    print("\nreport with no input file:")
    print(out.rstrip())
    check("report with no input exits 0", code, 0)

    print()
    if fails:
        print("%d FAILURE(S)" % len(fails))
        for f in fails:
            print("   " + f)
        return 1
    print("all checks passed. Fixture and output under %s" % tmp)
    return 0


if __name__ == "__main__":
    sys.exit(main())
