#!/usr/bin/env python3
"""A job that commits one file must be able to rebase over the others.

WHAT HAPPENED, 24 Dec 2026

refresh-products.yml grew a step that commits data/cj-run-health.json on its
own, with if: always(), so the run-health ledger survives a failed import.
It did not survive. The log:

    ! [rejected]  main -> main (fetch first)
    error: cannot pull with rebase: You have unstaged changes.
    error: Please commit or stash them.
    ##[warning]could not push the run-health ledger

The import writes products.json, catalog.json and a dozen other files before
it fails. The step deliberately commits ONLY the ledger, so all of those sit
there unstaged -- and git refuses to rebase over unstaged changes. The push
was rejected because the remote had moved on, the rebase could not run, and
the one file worth keeping from that run was thrown away with the runner.

THE RULE

If a job commits everything (`git add -A`) there is nothing unstaged and a
plain rebase is fine -- that is what scripts/publish.sh does. If it commits a
single path, it must rebase with autoStash, which sets the other files aside
and puts them back. Four other workflows had the same latent flaw and had
simply not lost a race yet.

autoStash is harmless on a clean tree, so the cheap rule is: any `git pull
--rebase` outside a `git add -A` job carries it.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
PLACES = sorted(list((ROOT / ".github" / "workflows").glob("*.yml"))
                + list((ROOT / "scripts").glob("*.sh")))

# "pull --rebase", not "git pull --rebase": once a line is fixed it reads
# `git -c rebase.autoStash=true pull --rebase`, which no longer contains
# the longer string -- so the first version of this check stopped looking
# at exactly the files it had just been taught to care about, and counted
# 3 jobs where there are 7.
REBASE = "pull --rebase"
AUTOSTASH = "rebase.autoStash"
STAGES_EVERYTHING = "git add -A"


def main():
    checked = bad = 0
    for p in PLACES:
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:                          # noqa: BLE001
            continue
        if REBASE not in text:
            continue
        checked += 1
        rel = p.relative_to(ROOT)
        if AUTOSTASH in text or STAGES_EVERYTHING in text:
            continue
        bad += 1
        print("  %s rebases without autoStash and does not stage everything"
              % rel)
        print("      A push race there loses whatever it just committed.")
        print("      Use: git -c rebase.autoStash=true pull --rebase origin main")
    if bad:
        print("\n  %d job(s) at risk" % bad)
        return 1
    print("  %d job(s) rebase; every one either stages everything or "
          "uses autoStash" % checked)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
