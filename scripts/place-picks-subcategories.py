#!/usr/bin/env python3
"""Put the eBay and Amazon picks on their subcategory shelves.

The gap this closes. search.html already loads data/ebay-picks.json and
data/amazon-picks.json, and already filters the grid with
`x.subcategory === activeSub`. The picks never carried a `subcategory`, so
of the 226 subcategories in the tree only 51 had anything on them -- the
ones CJ's own TITLE_SUBS could name. 175 were empty shelves with the stock
standing one level above them.

This reads the department rules in sub_rules_picks.py, plus CJ's existing
TITLE_SUBS for the nine departments it already covers, and writes a
`subcategory` onto each pick whose title clearly says where it belongs.

**A pick that matches nothing is left alone.** import-cj.py states the rule
and it holds here: never guess. An empty subcategory is honest; a product on
the wrong shelf is not, and it is the kind of error nobody notices for weeks.

Run:  python3 scripts/place-picks-subcategories.py
"""

import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from sub_rules_picks import RULES                      # noqa: E402
import safe_write                                      # noqa: E402

FILES = ["data/ebay-picks.json", "data/amazon-picks.json"]


def cj_title_subs() -> dict:
    """CJ's own rules, for the nine departments it already covers. Imported
    rather than copied, so the two can never drift apart."""
    spec = importlib.util.spec_from_file_location(
        "cj", ROOT / "scripts" / "import-cj.py")
    cj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cj)
    return dict(cj.TITLE_SUBS)


def build_table() -> dict:
    table = cj_title_subs()
    for dept, rules in RULES.items():
        table.setdefault(dept, [])
        # ours go after CJ's, so an existing rule keeps its say
        table[dept] = list(table[dept]) + list(rules)
    return {d: [(re.compile(p, re.I), name) for p, name in rs]
            for d, rs in table.items()}


# ---------------------------------------------------------------------------
# Two groups were in the wrong department, not missing a rule.
#
# 26 tents sat in `sports`, while `outdoors -> Camping & Hiking` stood empty
# with no stock at all. 34 Keurigs and KitchenAids sat in `appliances`, which
# has no small-appliance shelf, while `home -> Small Kitchen Appliances` stood
# empty. In both cases the empty shelf's name names the product exactly, so
# this is a correction, not a guess.
#
# It is only a data field, re-derived on every run, so it is undone by
# deleting these four lines. Anything less obvious than "a tent is camping
# gear" does not belong here.
# ---------------------------------------------------------------------------

# Matched on the title alone, never on the department the pick is currently
# in, so running this twice on the same file changes nothing the second time.
# The earlier version keyed off the old department and silently stripped the
# shelf back off on a re-run.
MISFILED = [
    # The tents are NOT here, and that was tested the hard way: moving them to
    # `outdoors -> Camping & Hiking` took them off the site completely. The
    # search page builds its department list from data/facets.json, which is
    # built from the catalogue, and the catalogue has zero `outdoors`
    # products -- so `?cat=outdoors` renders "All deals, 0 available" with no
    # department chip at all. Same for `home-improvement` and
    # `mens-grooming`. A department with no catalogue stock is not reachable,
    # whatever the picks say, so the tents stay in `sports` where a shopper
    # can at least reach them.
    (r"\b(keurig|coffee makers?|k-?cup|espresso machines?|stand mixers?|toasters?"
     r"|electric kettles?|air fryers?|instant pot|pressure cookers?|slow cookers?"
     r"|food processors?|air fry\b)\b",
     "home", "Small Kitchen Appliances", None),
    # 10 Dec. "Ninja CRISPi 5-in-1 Portable Glass Air Fry Cooking System" is
    # a countertop air fryer, but it says "Air Fry", not "air fryer", so
    # neither the line above nor the appliances rules could see it. `air fry\b`
    # does not match "air fryer", so nothing already placed moves.
    #
    # Bed linen sat in `mattresses`, which has Mattresses, Toppers &
    # Protectors, Pillows and Bed Frames & Bases -- no shelf for sheets --
    # while `home -> Bedding & Bath` is the shelf whose name names it.
    # Scoped to `mattresses` and `home` so "dryer sheets" in `everyday` can
    # never be swept in, and so a second run is a no-op.
    # The negative lookahead is not decoration: without it, two Serta
    # "Mattress Protector Sheet Set" bundles were pulled OFF
    # `mattresses -> Toppers & Protectors`, where they already belonged,
    # because the title happens to contain "Sheet Set". A bundle whose first
    # word is the protector stays with the protectors.
    (r"^(?!.*\b(protector|topper|encasement)s?\b).*"
     r"\b(sheet sets?|bed ?sheets?|\d+ ?pc sheets?|duvet|comforter"
     r"|pillowcases?|bamboo sheets?)\b",
     "home", "Bedding & Bath", ("mattresses", "home")),
    # The tents, third attempt, and the second one was wrong in a way worth
    # recording.
    #
    # Attempt 1 sent them to `outdoors -> Camping & Hiking`, which took them
    # off the site: that department was not browsable.
    # Attempt 2 matched on the title alone, across every department, and
    # swept in 29 portable power stations whose titles say "for Camping" and
    # a dog bed called a "Tent Dog House". Exactly the error the rule at the
    # top of this file exists to prevent, committed by the rule itself.
    #
    # So it is scoped two ways now: only picks already in `sports` or
    # `garden` are eligible, and anything that is plainly a generator, a
    # solar panel or a pet product is excluded even then. Including `garden`
    # keeps a second run a no-op.
    (r"^(?!.*\b(power station|generator|solar panel|inverter|power bank"
     r"|dog|puppy|kennel)\b).*\b(tents?|camping|backpacking|glamping"
     r"|sleeping bags?)\b",
     "garden", "Camping & Outdoor", ("sports", "garden")),
]


def refile(items) -> int:
    """Move the two groups above, and mark them so the rules below skip them."""
    moved = 0
    for p in items:
        title = p.get("title") or p.get("name") or ""
        for pat, to_dept, to_sub, only in MISFILED:
            if only and p.get("category") not in only:
                continue
            if re.search(pat, title, re.I):
                p["category"] = to_dept
                p["subcategory"] = to_sub
                p["_refiled"] = True
                moved += 1
                break
    return moved


def main() -> int:
    table = build_table()
    grand_placed = grand_total = 0

    for rel in FILES:
        path = ROOT / rel
        if not path.exists():
            print(f"  {rel}: not present, skipped")
            continue
        items = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(items, list):
            print(f"  {rel}: unexpected shape, skipped")
            continue

        moved = refile(items)
        placed = 0
        for p in items:
            if p.pop("_refiled", False):
                placed += 1
                continue
            dept = p.get("category")
            # eBay picks call it "title", Amazon picks call it "name".
            title = p.get("title") or p.get("name") or ""
            rules = table.get(dept)
            if not rules or not title:
                continue
            for rx, name in rules:
                if rx.search(title):
                    p["subcategory"] = name
                    placed += 1
                    break

        safe_write.write_text(
            path, json.dumps(items, indent=1, ensure_ascii=False) + "\n")
        pct = round(placed / len(items) * 100) if items else 0
        print(f"  {rel}: {placed} of {len(items)} placed ({pct}%)"
              + (f", {moved} refiled" if moved else ""))
        grand_placed += placed
        grand_total += len(items)

    left = grand_total - grand_placed
    print(f"\n{grand_placed} of {grand_total} picks now carry a subcategory; "
          f"{left} stay on their department page, unguessed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
