#!/usr/bin/env python3
"""There is exactly ONE way to work out a ?v= stamp, and this proves it.

The bug this guards against is not a typo, it is two reasonable fixes
fighting. Three scripts each stamped the same attribute in their own
format:

    stamp-assets.py     js/catalog.js    v = 67ea219b       sha256, 8 hex
    sync-catalog-js.py  js/catalog.js    v = 20261228fadb   date + 4 hex
    build-showroom.py   js/showroom.js   v = 4d167258d0     sha1, 10 hex

`stamp-assets.py --check` is what the gate believes, so whichever of the
others ran last left `main` carrying what the gate calls a stale stamp.
Re-stamping fixed it until the next daily run wrote the other form back.
That loop is why the same four pages -- index, search, categories, beauty
-- came back stale on 22 Dec, in PR #18, and again on 28 Dec. Each time it
looked like a fresh bug. It was the same one.

A fourth convention would reopen it, and would look just as reasonable as
the first three. So this test fails the moment a script starts hashing an
asset by itself instead of asking asset_stamp.
"""
import hashlib
import importlib.util
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import pathlib as _pl, sys as _sys
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent))
import asset_stamp  # noqa: E402

fails = []


def check(name, got, want):
    if got != want:
        fails.append(f"{name}: got {got!r}, wanted {want!r}")


# --- the algorithm itself is pinned -----------------------------------
# If this ever has to change, every stamp on the site changes with it, so
# it should be a deliberate act and not a quiet edit.
blob = b"everyday black friday"
check("stamp is sha256, first 8 hex",
      asset_stamp.stamp_bytes(blob),
      hashlib.sha256(blob).hexdigest()[:8])
check("stamp is 8 characters", len(asset_stamp.stamp_bytes(blob)), 8)

# Same bytes, same stamp -- it must not depend on the date, which is the
# property the date-based version did not have.
check("same bytes give the same stamp twice",
      asset_stamp.stamp_bytes(blob), asset_stamp.stamp_bytes(blob))
if asset_stamp.stamp_bytes(b"a") == asset_stamp.stamp_bytes(b"b"):
    fails.append("different bytes gave the same stamp")

# A real file agrees with its own bytes.
cat = ROOT / "js" / "catalog.js"
if cat.exists():
    check("js/catalog.js stamp matches its bytes",
          asset_stamp.stamp_of("js/catalog.js"),
          asset_stamp.stamp_bytes(cat.read_bytes()))

# --- nobody rolls their own --------------------------------------------
# The real regression guard. A script that hashes an asset itself has
# started a second convention, whatever format it picked.
# Line-based on purpose. A regex over the whole statement cannot be
# trusted here: the obvious one, matching sha1(...).hexdigest() with a
# js path inside, silently fails on the real thing --
#
#     hashlib.sha1((ROOT / "js" / "showroom.js").read_bytes()).hexdigest()
#
# because the nested parens stop any [^)]* from reaching across. That
# version of this test passed with the bug reintroduced, which is worse
# than no test. Every legitimate hexdigest in scripts/ hashes a URL or a
# string and never names a .js or .css file, so "both on one line" is
# the clean signal.
ASSET_FILE = re.compile(r"[\"'][^\"']*\.(js|css)[\"']|/\s*[\"'](js|css)[\"']")
DATEISH = re.compile(r"strftime\(\s*[\"']%Y%m%d[\"']\s*\)")

for path in sorted(ROOT.glob("scripts/*.py")):
    if path.name in ("asset_stamp.py", "test_asset_stamp.py"):
        continue  # the definition, and this test, may name the algorithm
    for n, line in enumerate(
            path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        if "hexdigest(" in line and ASSET_FILE.search(line):
            fails.append(
                f"{path.name}:{n} hashes a js/css asset itself -- import "
                f"asset_stamp instead, or this starts a second convention")
        if DATEISH.search(line) and "hexdigest(" in line:
            fails.append(
                f"{path.name}:{n} builds a date-based stamp -- that churns "
                f"every page daily and the gate reads it as stale")

if fails:
    print("FAIL  the one-stamp rule is broken:")
    for line in fails:
        print("  - " + line)
    sys.exit(1)

print("OK  asset stamps: one definition (sha256[:8]), no script rolls its own")
