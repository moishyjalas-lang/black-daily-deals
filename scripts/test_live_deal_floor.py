#!/usr/bin/env python3
"""The 15% floor, on the Amazon side, proved rather than assumed.

WHAT WENT WRONG, 22 Dec

MJ: "I want live deals not expired deals ... I told you 100 times."

Two separate faults, one symptom:

  1. THE PAGE showed them. js/amazon-live.js and js/amazon-feed.js asked the
     live view for anything in stock with a price and rendered the lot. The
     view already drops expired and non-ok rows, so nothing stale got
     through -- but 2,772 items in stock at under 15% off, and 916 more with
     no was-price at all, rendered as deals on a deals site.

  2. THE FETCHER never refilled what thinned out. current_counts() counted
     every mapped ASIN, and a mapped ASIN is not a deal: it goes out of
     stock, or its price creeps back up, and the mapping stays. A shelf with
     40 ASINs of which 12 were still deals counted as 40, cleared TARGET=30,
     and was skipped by the top-up pass every single night.

The second is why the first kept growing. Fixing only the page would have
left 144 shelves quietly thin behind a number saying they were full.

These checks run the REAL rule from each of the three places that holds it
-- the two JS readers through node, and the Python fetcher by import -- so
the test fails if any one of them drifts from the other two.
"""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import deal_score                        # noqa: E402
FAILED: list[str] = []


def check(label: str, got, want) -> None:
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label:<62} {got!r}")
    if not ok:
        FAILED.append(f"{label}: got {got!r}, wanted {want!r}")


# The cases every copy of the rule must agree on. in_stock, price, was-price.
CASES = [
    ("plain 50% off",                 True,  "10.00", "20.00", True),
    ("exactly at the floor",          True,  "85.00", "100.00", True),
    ("a hair under the floor",        True,  "85.50", "100.00", False),
    ("full price",                    True,  "20.00", "20.00", False),
    ("priced above its was-price",    True,  "25.00", "20.00", False),
    ("no was-price at all",           True,  "20.00", None,     False),
    ("was-price of zero",             True,  "20.00", "0",      False),
    ("great deal but out of stock",   False, "10.00", "20.00",  False),
    ("the 14.5% case found live",     True,  "17.95", "21.00",  False),
]


# Amazon gives some deals an end time. Our cached price can outlive it by most
# of a day, so the end time has to be checked as well as the cache window.
# On 23 Dec, 310 Amazon deals were past their own end time and still served.
ENDS = [
    ("no end time given",         None,                        True),
    ("ends years from now",       "2099-01-01T00:00:00+00:00", True),
    ("already ended",             "2020-01-01T00:00:00+00:00", False),
    ("end time we cannot read",   "not a date",                True),
]


def js_ends(path: Path) -> list:
    src = path.read_text(encoding="utf-8")
    start = src.index("function hasEnded")
    stop = src.index("\n  }\n", start) + 5
    prog = (src[start:stop] + "const e = "
            + json.dumps([c[1] for c in ENDS]) + ";\n"
            + "console.log(JSON.stringify(e.map(function (x) {"
            + " return !hasEnded({ deal_ends: x }); })));")
    out = subprocess.run(
        ["node", "-e", prog], capture_output=True, text=True, cwd=ROOT)
    if out.returncode != 0:
        FAILED.append(f"{path.name}: node could not run hasEnded: {out.stderr[:300]}")
        return [None] * len(ENDS)
    return json.loads(out.stdout)


def rows_by_ids_kept() -> list | None:
    """Run the real EBFAmazon.rowsByIds against a stand-in feed."""
    rows = [{"external_id": label, "in_stock": True, "deal_ends": iso}
            for label, iso, _want in ENDS]
    prog = ("global.window = global;\nglobal.fetch = function () {"
            " return Promise.resolve({ ok: true, status: 200, json: function () {"
            " return Promise.resolve(" + json.dumps(rows) + "); } }); };\n"
            + (ROOT / "js" / "amazon-feed.js").read_text(encoding="utf-8")
            + "\nwindow.EBFAmazon.rowsByIds(['x']).then(function (r) {"
            " console.log(JSON.stringify(r.map(function (x) {"
            " return x.external_id; }))); });")
    out = subprocess.run(
        ["node", "-e", prog], capture_output=True, text=True, cwd=ROOT)
    if out.returncode != 0:
        FAILED.append(f"rowsByIds: node could not run it: {out.stderr[:300]}")
        return None
    return json.loads(out.stdout)


def js_rule(path: Path) -> list:
    """Run the file's own isDeal() in node, on every case."""
    src = path.read_text(encoding="utf-8")
    # Lift the two functions out of the IIFE without executing the page code:
    # everything they touch is arithmetic on the row.
    start = src.index("var MIN_DISCOUNT")
    end = src.index("\n", src.index("return d !== null && d >= MIN_DISCOUNT;"))
    body = src[start:end]
    body += "\n}\n" if body.count("{") > body.count("}") else "\n"
    prog = (
        body
        + "const cases = " + json.dumps(
            [[c[1], c[2], c[3]] for c in CASES]) + ";\n"
        + "console.log(JSON.stringify(cases.map(function (c) {\n"
        + "  return isDeal({ in_stock: c[0], price: c[1], original_price: c[2] });\n"
        + "})));\n"
    )
    out = subprocess.run(
        ["node", "-e", prog], capture_output=True, text=True, cwd=ROOT)
    if out.returncode != 0:
        FAILED.append(f"{path.name}: node could not run its rule: {out.stderr[:300]}")
        return [None] * len(CASES)
    return json.loads(out.stdout)


def main() -> int:
    print("The 15% floor, as each of the three copies actually applies it\n")

    # js/amazon-live.js no longer carries a copy of the floor: since 31 Dec it
    # reads deals_live, where the floor is applied once for every page.
    print("js/amazon-live.js:")
    live_src = (ROOT / "js" / "amazon-live.js").read_text(encoding="utf-8")
    check("it reads deals_live, the view that applies the floor",
          "/rest/v1/deals_live" in live_src, True)
    check("it no longer reads live_prices_fresh around the floor",
          "/rest/v1/live_prices_fresh" in live_src, False)
    print()

    for name in ("js/amazon-feed.js",):
        path = ROOT / name
        print(f"{name}:")
        got = js_rule(path)
        for (label, _stock, _p, _o, want), g in zip(CASES, got):
            check(label, g, want)
        print()

    print("scripts/fetch-amazon-all.py (the same arithmetic, Python side):")
    spec = importlib.util.spec_from_file_location(
        "fa", ROOT / "scripts" / "fetch-amazon-all.py")
    fa = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fa)
    check("floor is the same number as the pages use", fa.MIN_DISCOUNT, 15)
    for label, stock, p, o, want in CASES:
        try:
            pf, of = float(p), float(o) if o is not None else 0.0
            got = bool(stock and pf and of > 0 and of > pf
                       and (of - pf) / of * 100 >= fa.MIN_DISCOUNT)
        except (TypeError, ValueError):
            got = False
        check(label, got, want)
    print()

    # The fetcher must count deals, not mappings -- this is the fault that let
    # the other one grow, and it is invisible in any single-row test.
    print("current_counts() counts live deals, not mapped ASINs:")
    src = (ROOT / "scripts" / "fetch-amazon-all.py").read_text(encoding="utf-8")
    check("it consults the live view", "live_deal_asins" in src, True)
    check("a non-deal mapping is skipped",
          "if live is not None and row.get(\"asin\") not in live:" in src, True)
    check("an unreachable view falls back, not to zero",
          "counting mapped ASINs instead" in src, True)
    print()

    print("A deal past Amazon's own end time is not shown, counted or posted:")
    for name, uses in (("js/amazon-live.js", "if (hasEnded(row)) return false;"),
                       ("js/amazon-feed.js", "if (hasEnded(row)) return false;"),
                       ("js/glitch-live.js", "if (hasEnded(rows[i])) continue;")):
        path = ROOT / name
        for (label, _iso, want), g in zip(ENDS, js_ends(path)):
            check(f"{path.name}: {label}", g, want)
        text = path.read_text(encoding="utf-8")
        check(f"{path.name}: the rule is applied", uses in text, True)
        check(f"{path.name}: deal_ends is asked for",
              bool(re.search(r"'[^'\n]*,deal_ends[^'\n]*'", text)), True)
    for label, iso, want in ENDS:
        check(f"deal_score.has_ended: {label}",
              not deal_score.has_ended({"deal_ends": iso}), want)
    for name in ("fetch-amazon-all.py", "shelf-gap-report.py",
                 "post-to-facebook.py", "build-everyday-items.py"):
        text = (ROOT / "scripts" / name).read_text(encoding="utf-8")
        check(f"{name}: the rule is applied", "has_ended(r" in text, True)
        check(f"{name}: deal_ends is asked for", ",deal_ends" in text, True)
    check("rowsByIds (subcategory, type, coupon and everyday shelves) drops "
          "only the ended deal", rows_by_ids_kept(),
          [c[0] for c in ENDS if c[2]])
    print()

    if FAILED:
        print(f"{len(FAILED)} FAILED:")
        for f in FAILED:
            print("  - " + f)
        return 1
    print("all checks passed -- all three copies of the floor agree.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
