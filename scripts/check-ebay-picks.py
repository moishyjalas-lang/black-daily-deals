#!/usr/bin/env python3
"""Re-check curated eBay listings and report the ones that have ended.

Individual eBay listings end. A card pointing at a dead listing, or showing a
price that has since moved, is worse than no card at all -- it is exactly the
thing that makes a shopper distrust the site. This script re-reads every item
in data/ebay-picks.json and reports which still resolve.

eBay blocks plain command-line requests, so --report only lists what needs
re-checking in the browser. Pass --drop with a list of dead item ids to remove
them, which is what the browser check feeds back in.
"""
import json
import pathlib
import sys
from datetime import date, datetime

ROOT = pathlib.Path(__file__).resolve().parent.parent
PICKS = ROOT / "data" / "ebay-picks.json"


def load():
    if not PICKS.exists():
        sys.exit("data/ebay-picks.json does not exist yet.")
    return json.loads(PICKS.read_text(encoding="utf-8"))


def save(items):
    PICKS.write_text(json.dumps(items, indent=1, ensure_ascii=False) + "\n",
                     encoding="utf-8")


def main():
    items = load()
    args = sys.argv[1:]

    if "--drop" in args:
        dead = set(a for a in args[args.index("--drop") + 1:] if a.isdigit())
        if not dead:
            sys.exit("--drop needs at least one item id.")
        kept = [x for x in items if x.get("id") not in dead]
        removed = len(items) - len(kept)
        save(kept)
        print(f"dropped {removed} dead listing(s); {len(kept)} remain")
        return

    today = date.today()
    by_cat, stale = {}, []
    for x in items:
        by_cat[x.get("category", "?")] = by_cat.get(x.get("category", "?"), 0) + 1
        try:
            age = (today - datetime.fromisoformat(x["checked"]).date()).days
        except Exception:
            age = 999
        if age >= 7:
            stale.append((age, x.get("category"), x.get("id")))

    print(f"{len(items)} curated eBay listings across {len(by_cat)} departments")
    for cat in sorted(by_cat):
        print(f"  {cat}: {by_cat[cat]}")
    if stale:
        print(f"\n{len(stale)} not checked in 7+ days -- re-check these in the browser:")
        for age, cat, item_id in sorted(stale, reverse=True):
            print(f"  {item_id}  ({cat}, {age}d)")
    else:
        print("\nAll listings checked within the last 7 days.")


if __name__ == "__main__":
    main()
