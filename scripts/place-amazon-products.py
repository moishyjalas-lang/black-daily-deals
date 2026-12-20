#!/usr/bin/env python3
"""Put each Amazon product on a shelf we already have, from its browse nodes.

WHAT IT READS AND WRITES

  reads   data/amazon-live.json   written by scripts/fetch-amazon-prices.py
  writes  data/amazon-placed.json the same records with a department and a
                                  shelf added, plus the ones nothing placed

It does not touch amazon-live.json, amazon-partners.json, amazon-picks.json or
the catalogue. One job: decide where each ASIN goes, and say so in a file the
next build step can read.

HOW IT DECIDES  (the mapping table is scripts/amazon_browse_nodes.py)

Each record carries `browseNodes`: [{"id": ..., "name": ...}, ...], exactly
what fetch-amazon-prices.py keeps from `browseNodeInfo.browseNodes`. Every
node name is looked up, and then:

  one shelf agreed            -> that department and that shelf
  several shelves, one dept   -> that department, NO shelf. Its own nodes do
                                 not agree on which shelf, and the department
                                 is the part that is certain. It lands on the
                                 front of its department page, where a Rakuten
                                 product with no shelf lands today.
  shelves in different depts  -> HELD. Nothing placed. A bundle that is in
                                 Electronics and Pet Supplies at once is a
                                 question for a person, not for a regex.
  no shelf, one root dept     -> that department, no shelf
  no shelf, several root depts-> HELD
  only drop rows              -> dropped, not stock (gift cards)
  nothing recognised          -> HELD
  no browse nodes at all      -> HELD

HELD IS A REAL ANSWER, NOT A FAILURE

A held product is written into the output under "held", with every node name
and id that came with it, and it is never given a category. The sibling script
scripts/report-unmapped-amazon-nodes.py counts those node names so the next
rows can be written from what Amazon actually sent. MJ's rule, and the rule
category_tree.py was built around: a wrong placement is worse than an unplaced
product, and a default department dressed up as an answer is the bug.

WHAT IT NEVER DOES

  - invent a department or a shelf. Both scripts refuse to run at all if the
    mapping table names one the tree does not have.
  - invent a price or an image. Price, image and URL are copied from the fetch
    output verbatim, or left out when the fetch left them out.
  - overwrite good data with the result of an empty read. A missing, empty or
    unreadable input prints why and writes nothing, exit 0 -- the same
    contract fetch-amazon-prices.py keeps.

Usage:
    python3 scripts/place-amazon-products.py [--in PATH] [--out PATH]
                                             [--dry-run] [--quiet]
"""
import json
import pathlib
import sys
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import amazon_browse_nodes as nodes   # noqa: E402
import category_tree                  # noqa: E402
from safe_write import write_json     # noqa: E402

IN = ROOT / "data" / "amazon-live.json"
OUT = ROOT / "data" / "amazon-placed.json"

# Fields copied straight through from the fetch output. Nothing is computed
# from them and nothing is filled in when they are absent.
CARRY = ("title", "brand", "gtin", "image", "imageWidth", "imageHeight",
         "detailPageURL", "price", "currency", "priceDisplay", "checkedAt")


def log(msg):
    print("[place-amazon] %s" % msg, flush=True)


def iso_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def rel(path):
    """The path as the repo spells it, or in full when it comes from outside it.

    --in and --out can name anywhere (the offline test points them at a temp
    folder), so this must never be Path.relative_to on its own: that raises for
    a path outside the repo, which turned a clear "that file is missing"
    message into a caught exception the first time the test ran it.
    """
    path = pathlib.Path(path)
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def decide(browse_nodes):
    """(department, subcategory, why) or (None, None, why) when nothing places it.

    `browse_nodes` is the list off one record. Returns the shelf plus a short
    sentence naming which node decided it, so a placement can be read back
    without re-running anything.
    """
    if not browse_nodes:
        return None, None, "no browse nodes on the record"

    shelves, roots, drops, unknown, noise = {}, {}, [], [], []
    for n in browse_nodes:
        name = (n or {}).get("name")
        if not name:
            unknown.append("(node with no name, id %s)" % (n or {}).get("id"))
            continue
        got = nodes.lookup(name)
        if got is None:
            unknown.append(name)
        elif got[0] == "shelf":
            shelves.setdefault(got[1], []).append(name)
        elif got[0] == "department":
            roots.setdefault(got[1], []).append(name)
        elif got[0] == "noise":
            # A real Amazon node that says nothing about what the product is:
            # "Premium Beauty", a brand store, a seasonal deal page. It must
            # not count as a drop -- a product whose only recognised node is
            # one of these would be deleted instead of held -- and it must not
            # count as unknown either, or the report calls it a missing shelf
            # forever. It is simply skipped.
            noise.append(name)
        else:
            drops.append(name)

    if shelves:
        if len(shelves) == 1:
            (dept, sub), why = next(iter(shelves.items()))
            return dept, sub, "node %r" % why[0]
        depts = {d for d, _ in shelves}
        if len(depts) == 1:
            dept = depts.pop()
            return dept, "", ("shelf ambiguous: nodes %s disagree"
                              % ", ".join(sorted("%r" % s for _, s in shelves)))
        return None, None, ("HELD: nodes place it in %s at once"
                            % " and ".join(sorted(depts)))

    if roots:
        if len(roots) == 1:
            dept, why = next(iter(roots.items()))
            return dept, "", "department only, from node %r" % why[0]
        return None, None, ("HELD: top-level nodes place it in %s at once"
                            % " and ".join(sorted(roots)))

    if drops:
        return None, None, "DROP: %s is not stock for us" % drops[0]

    if unknown:
        return None, None, ("HELD: no row for %s"
                            % ", ".join("%r" % u for u in unknown[:4]))
    if noise:
        return None, None, ("HELD: only merchandising or brand nodes (%s)"
                            % ", ".join("%r" % n for n in noise[:3]))
    return None, None, "HELD: nothing recognised on the record"


def read_input(path):
    """The fetch output, or None when there is nothing safe to read."""
    if not path.exists():
        log("%s does not exist yet. Run scripts/fetch-amazon-prices.py first."
            % rel(path))
        return None
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        log("%s is empty. Nothing placed, nothing written."
            % rel(path))
        return None
    try:
        payload = json.loads(raw)
    except Exception as e:
        log("%s is not readable JSON (%s). Nothing written, and the previous "
            "placement file is untouched." % (rel(path), e))
        return None
    items = (payload or {}).get("items")
    if not isinstance(items, dict) or not items:
        log("%s carries no items. That is what a failed Amazon fetch looks "
            "like, so nothing is written and the previous placement file "
            "stands." % rel(path))
        return None
    return payload


def run(argv):
    in_path = pathlib.Path(_opt(argv, "--in") or IN)
    out_path = pathlib.Path(_opt(argv, "--out") or OUT)
    dry = "--dry-run" in argv
    quiet = "--quiet" in argv

    # The tree is the authority. If a row in the table names a shelf the tree
    # does not have, nothing is placed at all -- a refusal, like
    # place-catalog-subcategories.py makes, not a best effort.
    bad = nodes.validate(category_tree)
    if bad:
        log("REFUSED. The mapping table names shelves the tree does not have:")
        for b in bad:
            log("   " + b)
        return 1

    payload = read_input(in_path)
    if payload is None:
        return 0

    placed, held, dropped = [], [], []
    for asin, rec in sorted((payload.get("items") or {}).items()):
        if not isinstance(rec, dict):
            continue
        browse = rec.get("browseNodes") or []
        dept, sub, why = decide(browse)
        out = {"asin": asin}
        for f in CARRY:
            if rec.get(f) is not None:
                out[f] = rec[f]
        out["browseNodes"] = browse
        if dept is None:
            out["why"] = why
            (dropped if why.startswith("DROP") else held).append(out)
            continue
        out["category"] = dept
        out["subcategory"] = sub
        out["placedBy"] = why
        placed.append(out)

    # Never replace a file that has records with one that has none.
    if not placed and not held and not dropped:
        log("nothing to place. The previous placement file is untouched.")
        return 0

    shelved = sum(1 for p in placed if p["subcategory"])
    by_shelf = {}
    for p in placed:
        k = "%s / %s" % (p["category"], p["subcategory"] or "(department front)")
        by_shelf[k] = by_shelf.get(k, 0) + 1

    out_payload = {
        "note": "Written by scripts/place-amazon-products.py from "
                "data/amazon-live.json, using the browse-node table in "
                "scripts/amazon_browse_nodes.py. Every department and "
                "subcategory here already exists in scripts/category_tree.py. "
                "Products under 'held' were placed nowhere on purpose and are "
                "NOT on the site: see "
                "scripts/report-unmapped-amazon-nodes.py.",
        "placedAt": iso_now(),
        "source": rel(in_path),
        "fetchedAt": payload.get("fetchedAt"),
        "counts": {
            "read": len(payload.get("items") or {}),
            "placed": len(placed),
            "onAShelf": shelved,
            "departmentFrontOnly": len(placed) - shelved,
            "held": len(held),
            "dropped": len(dropped),
        },
        "placed": placed,
        "held": held,
        "dropped": dropped,
    }

    if dry:
        log("--dry-run: nothing written.")
    else:
        write_json(out_path, out_payload)

    if not quiet:
        log("read %d, placed %d (%d on a shelf, %d on a department front), "
            "held %d, dropped %d"
            % (len(payload.get("items") or {}), len(placed), shelved,
               len(placed) - shelved, len(held), len(dropped)))
        for k in sorted(by_shelf, key=lambda k: (-by_shelf[k], k)):
            log("   %4d  %s" % (by_shelf[k], k))
        if held:
            log("::warning::%d Amazon product(s) held: no mapping row placed "
                "them. They are NOT on the site. Run "
                "scripts/report-unmapped-amazon-nodes.py to see which browse "
                "nodes they came with." % len(held))
        else:
            log("   held: none, every product found a shelf or a department")
        if not dry:
            log("   -> %s" % out_path)
    return 0


def _opt(argv, flag):
    if flag in argv:
        i = argv.index(flag)
        if i + 1 < len(argv):
            return argv[i + 1]
    return None


def main():
    # Like fetch-amazon-prices.py: this step must not take the refresh down
    # with it. Anything unexpected is reported and the old file is left alone.
    try:
        return run(sys.argv[1:])
    except Exception as e:
        log("STEP FAILED, and deliberately not failing the build: %r" % e)
        log("no placement file was written or replaced.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
