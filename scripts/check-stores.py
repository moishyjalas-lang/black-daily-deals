#!/usr/bin/env python3
"""Job 1: the registry and the workflows must not disagree.

data/stores.json declares each store once -- its importer, its credentials and
its cadence. A declaration nothing checks is a comment, so this is the check.

WHAT IT IS GUARDING AGAINST, FROM MEMORY OF THE REAL FAULT

Three refresh workflows had drifted into three different builds of the same
site: 37 steps, 36 and 8. Geekbuying skipped place-catalog-subcategories.py,
the exact script whose absence dropped 478 products off their shelves on
18 Dec, plus the three checks that catch a bad publish. It had been
publishing a part-built site for weeks and nothing said so.

The build is shared now, so that particular drift cannot come back. What can
still drift is the per-store part: a workflow renamed, a secret added to the
registry and never wired in, a cadence changed in one place and not the
other, or a brand-new importer that nobody registered. Each of those is
quiet, and each is caught here.

It deliberately does NOT try to verify that a store is "ready". Whether
Banggood's account is approved is not something a file can know, so that is
recorded as status and left alone.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REG = ROOT / "data" / "stores.json"

problems: list[str] = []
notes: list[str] = []


def main() -> int:
    doc = json.loads(REG.read_text(encoding="utf-8"))
    stores = doc.get("stores", [])
    print(f"store registry: {len(stores)} stores declared\n")

    seen_importers = set()
    for s in stores:
        slug = s.get("slug") or "?"
        imp = s.get("importer")
        wf = s.get("workflow")
        status = s.get("status") or "?"
        line = f"  {slug:<12} {status:<20}"

        if not imp:
            problems.append(f"{slug}: no importer declared")
        else:
            seen_importers.add(imp)
            if not (ROOT / imp).exists():
                problems.append(f"{slug}: importer {imp} does not exist")

        if wf:
            path = ROOT / wf
            if not path.exists():
                problems.append(f"{slug}: workflow {wf} does not exist")
            else:
                text = path.read_text(encoding="utf-8")

                # The workflow must actually run the importer the registry
                # names. A renamed script that nobody updated here is exactly
                # the kind of silent drift this file exists for.
                stem = Path(imp).name if imp else ""
                if stem and stem not in text:
                    problems.append(
                        f"{slug}: {wf} never runs {stem}, which the registry "
                        f"says is its importer")

                # Every declared secret must be wired into that workflow.
                for sec in s.get("secrets", []):
                    if f"secrets.{sec}" not in text:
                        problems.append(
                            f"{slug}: {wf} does not pass {sec}, which the "
                            f"registry declares")

                # And the cadence must be where the registry says it is.
                cad = s.get("cadence") or {}
                by, cron = cad.get("by"), cad.get("cron")
                has_gh_cron = bool(re.search(r"^\s*-\s*cron:", text, re.M))
                if by == "github" and cron and not has_gh_cron:
                    problems.append(
                        f"{slug}: registry says a GitHub cron of {cron!r}, "
                        f"but {wf} has no uncommented cron")
                if by == "github" and cron and has_gh_cron:
                    if cron not in text:
                        problems.append(
                            f"{slug}: registry says {cron!r} but {wf} carries "
                            f"a different cron")
                if by == "pg_cron" and has_gh_cron:
                    problems.append(
                        f"{slug}: registry says pg_cron fires this, but {wf} "
                        f"also has its own GitHub cron -- it would run twice")
            line += f"{wf}"
        else:
            if status == "live":
                problems.append(
                    f"{slug}: marked live but has no workflow, so nothing "
                    f"refreshes it")
            line += "(no workflow)"
        print(line)

    # An importer in the tree that nobody registered. Not fatal -- it may be
    # deliberate -- but it is the thing that makes a registry go stale, so it
    # is said out loud every run.
    for path in sorted(ROOT.glob("scripts/import-*.py")):
        rel = str(path.relative_to(ROOT))
        if rel.startswith("scripts/import-") and rel not in seen_importers:
            if "test" in path.name:
                continue
            notes.append(f"{rel} is not in data/stores.json")

    print()
    if notes:
        print("Worth knowing:")
        for n in notes:
            print(f"  - {n}")
        print()

    if problems:
        print(f"{len(problems)} PROBLEM(S):")
        for p in problems:
            print(f"  - {p}")
        return 1

    print("OK  every live store's workflow runs the importer the registry "
          "names, passes the secrets it declares, and is fired by the system "
          "it says.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
