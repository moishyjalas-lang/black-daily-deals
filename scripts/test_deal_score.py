#!/usr/bin/env python3
"""The deal score, proved -- and proved to be the SAME in both copies.

Job 4. The score lives twice, in js/deal-score.js for the shelves and in
scripts/deal_score.py for the picker and the poster, because plain page
scripts have no module system to share one. Two copies drift. This runs the
real function out of each over the same cases and fails if they disagree.

The case that is the whole point of the job is MJ's own:

    a 70%-off $4 phone case must NOT outrank a 35%-off $600 television

Ordering on percent off alone got that backwards, and it is asserted here
directly rather than left to be inferred from two scores.
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import deal_score  # noqa: E402

FAILED: list[str] = []

# (label, percent off, price now)
CASES = [
    ("70% off, $4 phone case",        70, 4),
    ("35% off, $600 television",      35, 600),
    ("90% off, $0.22 trinket",        90, 0.22),
    ("80% off, $20 item",             80, 20),
    ("10% off, $18000 laptop",        10, 18000),
    ("15% off, $100 item",            15, 100),
    ("50% off, $50 item",             50, 50),
    ("no discount at all",             0, 40),
    ("free (100% off) -- not a deal", 100, 10),
    ("negative price",                30, -5),
    ("nonsense percent",             -20, 40),
]


def check(label, got, want) -> None:
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label:<58} {got!r}")
    if not ok:
        FAILED.append(f"{label}: got {got!r}, wanted {want!r}")


def js_scores() -> list:
    src = (ROOT / "js" / "deal-score.js").read_text(encoding="utf-8")
    prog = (
        "const window = { addEventListener(){} };\n"
        + src.replace(
            "})(typeof window !== 'undefined' ? window : this);",
            "})(window);")
        + "\nconst cs = " + json.dumps([[c[1], c[2]] for c in CASES]) + ";\n"
        + "console.log(JSON.stringify("
          "cs.map(c => window.EBFScore.score(c[0], c[1]))));\n"
    )
    out = subprocess.run(["node", "-e", prog], capture_output=True,
                         text=True, cwd=ROOT)
    if out.returncode != 0:
        FAILED.append(f"deal-score.js would not run: {out.stderr[:400]}")
        return [None] * len(CASES)
    return json.loads(out.stdout)


def main() -> int:
    print("The deal score\n")

    print("The two copies agree, case by case:")
    js = js_scores()
    for (label, off, price), j in zip(CASES, js):
        p = deal_score.score(off, price)
        agree = j is not None and abs(float(j) - p) < 1e-9
        print(f"  {'ok  ' if agree else 'FAIL'} {label:<40} "
              f"js={j if j is None else round(float(j), 3)!r:<12} py={round(p, 3)!r}")
        if not agree:
            FAILED.append(f"{label}: js {j} != py {p}")
    print()

    print("The ordering the job exists to fix:")
    case = deal_score.score(70, 4)
    tv = deal_score.score(35, 600)
    check("the $600 television outranks the $4 phone case", tv > case, True)
    check("percent off alone would have got this backwards", 70 > 35, True)
    print()

    print("Shape of the curve -- real money counts, without swamping:")
    check("80% off / $20 beats 10% off / $18000",
          deal_score.score(80, 20) > deal_score.score(10, 18000), True)
    check("10% off / $18000 still beats a 90%-off trinket",
          deal_score.score(10, 18000) > deal_score.score(90, 0.22), True)
    check("50% off / $50 beats 15% off / $100",
          deal_score.score(50, 50) > deal_score.score(15, 100), True)
    print()

    print("Nothing scores as a deal when it is not one:")
    for label, off, price in CASES[-4:]:
        check(label, deal_score.score(off, price), deal_score.NO_DEAL)
    print()

    print("score_offer() works from real prices and prefers them:")
    check("50% off from prices",
          round(deal_score.score_offer(
              {"price": "10.00", "original_price": "20.00"}), 3),
          round(50 * math.sqrt(10), 3))
    check("no was-price is NO_DEAL, not zero",
          deal_score.score_offer({"price": "10.00", "original_price": None}),
          deal_score.NO_DEAL)
    check("a stated discount cannot override the prices",
          deal_score.score_offer(
              {"price": "20.00", "original_price": "20.00", "discount": 90}),
          deal_score.NO_DEAL)
    print()

    print("rank() puts the best first and is stable on ties:")
    rows = [
        {"id": "case", "price": "4.00", "original_price": "13.33"},
        {"id": "tv", "price": "600.00", "original_price": "923.08"},
        {"id": "nowas", "price": "99.00", "original_price": None},
        {"id": "tie_a", "price": "10.00", "original_price": "20.00"},
        {"id": "tie_b", "price": "10.00", "original_price": "20.00"},
    ]
    order = [r["id"] for r in deal_score.rank(rows)]
    check("television first", order[0], "tv")
    check("no-was-price last", order[-1], "nowas")
    check("equal scores keep their order",
          order.index("tie_a") < order.index("tie_b"), True)
    print()

    if FAILED:
        print(f"{len(FAILED)} FAILED:")
        for f in FAILED:
            print("  - " + f)
        return 1
    print("all checks passed -- both copies of the score agree.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
