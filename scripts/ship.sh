#!/usr/bin/env bash
#
# ship.sh -- the ONLY way to put work on the site.
#
# WHY THIS EXISTS
#
# The rule is "push only green". The gate enforces it correctly: gate.py ends
# in sys.exit(main()) and returns 1 on any failure. The rule still got broken
# on 22 Dec, and not by the gate:
#
#     python3 scripts/gate.py 2>&1 | tail -3 && git add -A && git commit ...
#
# A pipeline's exit status is the LAST command's. tail always succeeds, so the
# gate printed "GATE RED. Do not push." and `&&` read exit 0 and pushed. The
# same trap had already bitten once that session, in a test harness:
#
#     python3 something.py 2>&1 | tail -5; echo "exit=$?"   # tail's code, not python's
#
# Twice is a pattern, and a pattern needs a fix in the tooling, not a promise
# to be careful. So: the gate is never piped here, its status is read
# directly, and nothing after it runs unless it passed.
#
# It also runs the gate AFTER staging. Check 19 asks "is every generated page
# committed", which can only answer honestly once the work is staged -- run
# before, it reports red for files that are about to be committed anyway, and
# that false red is what made the 22 Dec output confusing enough to push past.
#
# USAGE
#     scripts/ship.sh "commit subject
#
#     body..."
#
#     scripts/ship.sh --dry-run "subject"   stage and gate, do not commit
#
set -euo pipefail

cd "$(dirname "$0")/.."

DRY=0
if [ "${1:-}" = "--dry-run" ]; then DRY=1; shift; fi

MSG="${1:-}"
if [ -z "$MSG" ]; then
  echo "ship.sh: need a commit message as the first argument" >&2
  exit 2
fi

# Before staging, never after: a stamp written after `git add` is a stamp
# that does not get committed.
#
# 22 Dec. ebf-card.js and ebf-card.css changed about a dozen times in one
# day and every page kept asking for them as "?v=20261222a", a string typed
# by hand months ago. The files at the origin were new; every browser that
# had loaded a page that morning kept serving itself the morning's copy.
# MJ saw old discount tags and no coupons on a site where both had shipped
# hours earlier. Nothing was wrong with the code. His browser was not asking
# for it.
#
# The stamp is now a hash of the file's own bytes, so it moves when the file
# moves and stays put when it does not.
echo "=== stamping the shared assets ==="
python3 scripts/stamp-assets.py

echo "=== staging ==="
git add -A
if git diff --cached --quiet; then
  echo "nothing staged -- there is nothing to ship."
  exit 0
fi
git diff --cached --name-only | sed 's/^/    /'

echo
echo "=== gate ==="
# NOT piped. Its exit status is the whole point of this file.
if ! python3 scripts/gate.py; then
  echo
  echo "GATE RED -- nothing committed, nothing pushed."
  echo "The work is still staged. Fix what the gate named, then run ship.sh again."
  exit 1
fi

if [ "$DRY" = "1" ]; then
  echo
  echo "--dry-run: gate is green, stopping before the commit."
  exit 0
fi

echo
echo "=== commit and publish ==="
# publish.sh owns the commit AND the push: it stages, commits with this
# message, then pushes with the rebase/retry/yield handling that the three
# store workflows share. ship.sh must not commit first -- doing that once
# left publish.sh with nothing staged and the work sitting unpushed on a
# local commit, which looks exactly like success until you check the branch.
scripts/publish.sh "$MSG" "Moishy Jalas" "moishyjalas@gmail.com"

echo
echo "=== landed ==="
git log --oneline -1
git status -sb | head -1
