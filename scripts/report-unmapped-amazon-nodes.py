#!/usr/bin/env python3
"""Which Amazon browse nodes we have no home for, and how many products sit in them.

WHY THIS IS THE USEFUL HALF

scripts/place-amazon-products.py places what it can. This one reports what it
could not, which is the only thing that tells us what the tree is actually
missing. The site has 233 declared shelves and a large number of them have
never held a product; the arguments about which of them are real have so far
been arguments about guesses. Amazon is the biggest catalogue we will ever
read, and every product it returns carries the browse nodes Amazon itself
files it under. So this is the evidence: a node Amazon keeps sending that we
have no row for is either a shelf we are missing or a shelf we should not
have, and the product count says which.

WHAT IT PRINTS

  1. every browse node with no row in scripts/amazon_browse_nodes.py, most
     products first, with its Amazon id and example products
  2. every node we DO have a row for, so the table can be read against real
     traffic rather than against itself
  3. which of the tree's 233 shelves the table can reach, and which it cannot
  4. the held products: those whose nodes placed them nowhere

It reads and writes nothing by default. --json PATH writes the same report as
a file, for anything that wants to read it rather than look at it.

Usage:
    python3 scripts/report-unmapped-amazon-nodes.py [--in PATH] [--json PATH]
                                                    [--top N] [--all]
"""
import importlib.util
import json
import pathlib
import sys
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import amazon_browse_nodes as nodes   # noqa: E402
import category_tree                  # noqa: E402
from safe_write import write_json     # noqa: E402

# Whether a product is held is decided by place-amazon-products.py's own
# decide(), imported here rather than restated, so the report and the placement
# can never disagree about what was held -- the same reason the mapping table
# lives in one module instead of two.
_spec = importlib.util.spec_from_file_location(
    "place_amazon", ROOT / "scripts" / "place-amazon-products.py")
place = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(place)

IN = ROOT / "data" / "amazon-live.json"


def log(msg=""):
    print(msg, flush=True)


def _opt(argv, flag, default=None):
    if flag in argv:
        i = argv.index(flag)
        if i + 1 < len(argv):
            return argv[i + 1]
    return default


def read_items(path):
    """ASIN -> record, or None when there is nothing safe to read."""
    if not path.exists():
        log("%s does not exist yet, so there is nothing to report on. Run "
            "scripts/fetch-amazon-prices.py once Amazon's eligibility review "
            "clears." % path)
        return None
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        log("%s is empty. Nothing to report." % path)
        return None
    try:
        payload = json.loads(raw)
    except Exception as e:
        log("%s is not readable JSON (%s). Nothing to report." % (path, e))
        return None
    items = (payload or {}).get("items")
    if not isinstance(items, dict) or not items:
        log("%s carries no items -- that is what a failed Amazon fetch looks "
            "like, not an empty catalogue. Nothing to report." % path)
        return None
    return payload


def run(argv):
    in_path = pathlib.Path(_opt(argv, "--in") or IN)
    json_out = _opt(argv, "--json")
    top = int(_opt(argv, "--top", "40"))
    show_all = "--all" in argv

    bad = nodes.validate(category_tree)
    if bad:
        log("REFUSED. The mapping table names shelves the tree does not have:")
        for b in bad:
            log("   " + b)
        return 1

    payload = read_items(in_path)
    if payload is None:
        return 0
    items = payload.get("items")

    unmapped, mapped, dropped = {}, {}, {}
    held, no_nodes = [], []
    for asin, rec in sorted(items.items()):
        if not isinstance(rec, dict):
            continue
        browse = rec.get("browseNodes") or []
        title = (rec.get("title") or "")[:70]
        dept, sub, why = place.decide(browse)
        if dept is None and not why.startswith("DROP"):
            held.append({"asin": asin, "title": title, "why": why,
                         "nodes": [{"id": (n or {}).get("id"),
                                    "name": (n or {}).get("name")}
                                   for n in browse]})
        if not browse:
            no_nodes.append({"asin": asin, "title": title})
            continue
        for n in browse:
            name = (n or {}).get("name") or "(node with no name)"
            nid = (n or {}).get("id")
            got = nodes.lookup(name)
            if got is None:
                bucket = unmapped
            elif got[0] == "drop":
                bucket = dropped
            else:
                bucket = mapped
            row = bucket.setdefault(name, {"count": 0, "ids": set(),
                                           "examples": [], "goes": None})
            row["count"] += 1
            if nid:
                row["ids"].add(str(nid))
            if len(row["examples"]) < 3:
                row["examples"].append("%s  %s" % (asin, title))
            if got and got[0] == "shelf":
                row["goes"] = "%s / %s" % got[1]
            elif got and got[0] == "department":
                row["goes"] = "%s / (department front)" % got[1]

    def rows(bucket):
        return sorted(bucket.items(), key=lambda kv: (-kv[1]["count"], kv[0]))

    log()
    log("AMAZON BROWSE NODES, read from %s" % in_path)
    log("fetched %s, %d products" % (payload.get("fetchedAt") or "(no time)",
                                     len(items)))
    log("=" * 72)

    log()
    log("1. NO HOME IN OUR TREE -- %d node name(s), seen on %d product slot(s)"
        % (len(unmapped), sum(r["count"] for r in unmapped.values())))
    log("   Each of these is a shelf we may be missing, or a row somebody has")
    log("   to write in scripts/amazon_browse_nodes.py. Nothing was placed")
    log("   from them.")
    shown = rows(unmapped) if show_all else rows(unmapped)[:top]
    for name, r in shown:
        log("   %5d  %-46s  amazon id %s"
            % (r["count"], name[:46], ",".join(sorted(r["ids"])) or "-"))
        for ex in r["examples"]:
            log("          e.g. %s" % ex)
    if not show_all and len(unmapped) > len(shown):
        log("   ... %d more, use --all" % (len(unmapped) - len(shown)))
    if not unmapped:
        log("   none -- every node that came back has a row.")

    log()
    log("2. NODES WE DO HAVE A ROW FOR -- %d name(s)" % len(mapped))
    for name, r in (rows(mapped) if show_all else rows(mapped)[:top]):
        log("   %5d  %-46s  ->  %s" % (r["count"], name[:46], r["goes"]))
    if not show_all and len(mapped) > top:
        log("   ... %d more, use --all" % (len(mapped) - top))

    if dropped:
        log()
        log("3. DELIBERATELY NOT STOCK -- %d name(s)" % len(dropped))
        for name, r in rows(dropped):
            log("   %5d  %s" % (r["count"], name))

    reached, unreached = nodes.reach(category_tree)
    log()
    log("4. SHELF REACH -- this table can reach %d of the tree's %d shelves"
        % (len(reached), len(reached) + len(unreached)))
    log("   Shelves no Amazon row points at:")
    for d, s in unreached:
        log("       %s / %s" % (d, s))

    log()
    log("5. HELD -- %d product(s) place-amazon-products.py placed nowhere."
        % len(held))
    log("   %d of them came back with no browse nodes at all, which is "
        "Amazon's" % len(no_nodes))
    log("   answer and not a gap in the table. None of these are on the site.")
    for h in (held if show_all else held[:top]):
        log("   %s  %-52s %s" % (h["asin"], h["title"], h["why"]))
        for n in h["nodes"]:
            log("        node %s  %s" % (n["id"], n["name"]))
    if not show_all and len(held) > top:
        log("   ... %d more, use --all" % (len(held) - top))

    if json_out:
        write_json(pathlib.Path(json_out), {
            "note": "Written by scripts/report-unmapped-amazon-nodes.py. "
                    "Counts are product slots, not products: one product in "
                    "three nodes counts once in each.",
            "reportedAt": datetime.now(timezone.utc).isoformat(
                timespec="seconds"),
            "source": str(in_path),
            "products": len(items),
            "unmapped": [{"name": n, "count": r["count"],
                          "amazonIds": sorted(r["ids"]),
                          "examples": r["examples"]}
                         for n, r in rows(unmapped)],
            "mapped": [{"name": n, "count": r["count"], "goes": r["goes"]}
                       for n, r in rows(mapped)],
            "dropped": [{"name": n, "count": r["count"]}
                        for n, r in rows(dropped)],
            "shelvesReached": ["%s / %s" % p for p in reached],
            "shelvesNotReached": ["%s / %s" % p for p in unreached],
            "held": held,
            "withoutBrowseNodes": no_nodes,
        })
        log()
        log("   -> %s" % json_out)
    return 0


def main():
    try:
        return run(sys.argv[1:])
    except Exception as e:
        log("report failed, and nothing was written: %r" % e)
        return 0


if __name__ == "__main__":
    sys.exit(main())
