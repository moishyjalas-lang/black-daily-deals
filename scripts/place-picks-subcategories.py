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

        placed = 0
        for p in items:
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
        print(f"  {rel}: {placed} of {len(items)} placed ({pct}%)")
        grand_placed += placed
        grand_total += len(items)

    left = grand_total - grand_placed
    print(f"\n{grand_placed} of {grand_total} picks now carry a subcategory; "
          f"{left} stay on their department page, unguessed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
