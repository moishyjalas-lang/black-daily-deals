#!/usr/bin/env bash
# =============================================================
# Rebuild everything the gate will rebuild — BEFORE staging.
# 22 Dec 2026
# -------------------------------------------------------------
# Why this file exists.
#
# The gate rebuilds generated pages itself and then asks: did the
# rebuild change anything nobody is going to commit? That question
# is only fair if the caller already rebuilt the same things and
# staged them.
#
# It did not. The gate ran build-type-pages.py; not one of the six
# gated workflows did. So every time the catalogue count moved --
# which is most runs -- the gate regenerated type/*.html AFTER the
# workflow had staged, saw two files it had just written sitting
# unstaged, and went red. "amazon shelf check" died this way at
# 16:38 on 22 Dec after doing all its real work.
#
# Adding the missing line to six workflows would have fixed today
# and drifted again the next time a builder joined the gate, because
# the gate's list and the workflows' lists were maintained in
# different places by different hands.
#
# So there is one list, here, and check-rebuild-list.py fails the
# gate if it ever stops matching what the gate runs.
# =============================================================
set -euo pipefail

echo "rebuilding generated pages (shared list)"
python3 scripts/build-type-pages.py
python3 scripts/build-sitemap.py

# Stamp AFTER rebuilding and BEFORE staging, exactly as ship.sh does.
#
# This script existed so that every workflow rebuilds what the gate
# rebuilds -- but it never stamped, and the gate's very next check asks
# whether every page's ?v= matches the file it points at. So a workflow
# could rebuild correctly, stage correctly, and still be failed by the
# gate for a stamp it was never given a chance to write. That is what
# killed "amazon shelf check" five times, most recently at 17:16 on
# 23 Dec, after it had finished all of its real work.
#
# ship.sh gets this right by hand; every workflow now gets it from here.
# A department added here must answer at the bare path too -- /electronics/
# as well as /deals/electronics/. Generated, because a hand-kept list of
# thirty-two names drifts silently the first time someone adds a department.
# The coupons page reads the two coupon files, which every store refresh
# rewrites. Rebuilt here so a code that expired this morning is off the page
# by the next refresh rather than sitting there wasting someone's time.
# The everyday-items band. Searches every Amazon row by staple name, which
# cannot be done in the browser: there are 14 toilet-paper products in 20,282
# and they are never in the best 600 by discount. Writes ASINs only.
# Amazon -> type mapping. MUST run before build-type-pages.py, which reads
# the file it writes. ASINs only: titles are read to decide the type and
# thrown away, because this repo is the live web root.
# Give any new shelf a product type BEFORE anything classifies stock.
# MJ, 25 Dec: "Automatic. So when I give you more subcategories, you
# also fill." It reads the committed category tree, so it is
# deterministic and adds nothing once a shelf already has a type.
# THE FOUR BUILDERS CALLED THROUGH fetch_build FETCH FROM AMAZON.
#
# THEY DO NOT RUN HERE UNLESS ASKED. Set EBF_FETCH=1 to turn them on.
#
# Why the default is off. Every caller of this script is a CHECKER -- it
# rebuilds the site and asks what changed, to catch pages that were built but
# never committed (the 3-4 Dec bug). A checker that re-fetches Amazon first is
# comparing today's catalogue against an older commit, so it goes red whenever
# stock moved, on work that is perfectly correct. MJ had a failure email for
# nearly every push on 25 Dec because of it.
#
# The first fix was a flag the checkers had to remember to set. That lasted
# an hour: two workflows had not been changed, and then a PR branch cut before
# the fix ran its own older copy of the workflow and failed again. A safeguard
# you must remember to switch on is not a safeguard.
#
# So the danger is opt-in now. A caller that says nothing -- including every
# branch cut before this commit, and anything written later -- does not fetch
# and cannot fail this way. Refreshing from Amazon is the nightly jobs' work,
# and they use scripts/rebuild-site.py, which is unaffected.
fetch_build () {
  if [ "${EBF_FETCH:-0}" = "1" ]; then
    python3 "$1"
  else
    echo "  skipped (set EBF_FETCH=1 to fetch): $1"
  fi
}

python3 scripts/autofill-types.py
fetch_build scripts/build-amazon-types.py
fetch_build scripts/build-amazon-subcats.py

fetch_build scripts/build-everyday-items.py

fetch_build scripts/build-coupons-page.py

python3 scripts/build-redirects.py

python3 scripts/stamp-assets.py

echo "rebuild done"
