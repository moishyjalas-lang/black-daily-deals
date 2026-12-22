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
echo "rebuild done"
