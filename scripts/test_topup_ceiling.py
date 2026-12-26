#!/usr/bin/env python3
"""The Amazon top-up stops at the number of products the engine can price.

Runs the real main() with Amazon and the live view replaced by stand-ins, so
nothing here touches the network or data/amazon-asins.json.
"""
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))


def run(mapped: int, ceiling: int) -> tuple[int, int, bool]:
    """(products afterwards, searches made, every old product still there)"""
    spec = importlib.util.spec_from_file_location(
        "fa", SCRIPTS / "fetch-amazon-all.py")
    fa = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fa)
    calls = []

    def search(_token, _index, _kw, _page):
        calls.append(1)
        n = len(calls)
        # one product already mapped, then nine new ones
        new = [f"NEW{n:04d}{i}" for i in range(9)]
        return [{"asin": a} for a in ["OLD0"] + new], False

    with tempfile.TemporaryDirectory() as tmp:
        fa.ROOT = Path(tmp)
        fa.OUT = Path(tmp) / "asins.json"
        old = {f"OLD{i}" for i in range(mapped)}
        fa.OUT.write_text(json.dumps({"asins": [
            {"asin": a, "category": "home", "subcategory": "x"}
            for a in sorted(old)]}))
        fa.MAX_CATALOGUE, fa.PAUSE = ceiling, 0
        fa.search = search
        fa.get_token = lambda *_: "t"
        fa.has_real_was_price = lambda _: True
        fa.live_deal_asins = lambda: set()     # every price overdue: the loop
        fa.log = lambda *_: None
        sys.argv = ["fetch-amazon-all.py", "--topup"]
        fa.main()
        after = {r["asin"] for r in json.loads(fa.OUT.read_text())["asins"]}
    return len(after), len(calls), old <= after


def main() -> int:
    os.environ["AMAZON_CREATORS_CLIENT_ID"] = "x"
    os.environ["AMAZON_CREATORS_CLIENT_SECRET"] = "x"
    bad = []
    size, calls, kept = run(mapped=100, ceiling=120)
    if (size, kept) != (120, True):
        bad.append(f"room for 20: ended with {size}, old ones kept: {kept}")
    size, calls, kept = run(mapped=130, ceiling=120)
    if (size, calls, kept) != (130, 0, True):
        bad.append(f"already over: {size} products, {calls} searches, {kept}")
    for b in bad:
        print("FAIL", b)
    print("top-up ceiling:", "FAILED" if bad else "holds, and removes nothing")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
