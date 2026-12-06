#!/usr/bin/env python3
"""Refuse to finish a refresh that built something and did not commit it.

WHY THIS EXISTS
---------------
Found 6 Dec 2026. Every refresh run rebuilt index.html (build-daily-bests.py
and build-gift-plans-section.py write product links straight into it), the
link check validated that freshly rebuilt homepage and passed, and then the
commit step never staged index.html. The rebuilt file was thrown away at the
end of the job.

So the site kept a homepage linking to products that had left the feed, whose
deal pages had just been deleted -- while the workflow reported success every
three hours. A green tick on work that was discarded is worse than a red one,
because nobody goes looking.

The same shape of bug hit the type pages on 3-4 Dec. It will happen again the
next time a build script starts writing a file nobody thought to stage. This
script makes that impossible to miss: run it AFTER the commit step, and if a
tracked file is still modified, something was built and dropped.

Run: python3 scripts/check-all-committed.py
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Files that legitimately differ after a run and are deliberately not
# committed. Keep this short, and give every entry a reason -- it is the
# escape hatch, and an over-full escape hatch is how the original bug hid.
IGNORE = {
    # Written by the governor plugin's own tooling, not by the site build.
    "RESUME.auto.md": "local agent checkpoint, never part of the site",
}


def changed() -> list:
    out = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=no"],
        cwd=ROOT, capture_output=True, text=True, check=False)
    if out.returncode != 0:
        print("::error::git status failed: %s" % out.stderr.strip())
        sys.exit(1)
    rows = []
    for line in out.stdout.splitlines():
        if not line.strip():
            continue
        status, _, path = line[:2], line[2], line[3:]
        path = path.strip().strip('"')
        if path in IGNORE:
            continue
        rows.append((status.strip() or "??", path))
    return rows


def main() -> int:
    rows = changed()
    if not rows:
        print("OK  nothing was built and left uncommitted")
        return 0

    print("::error::%d generated file(s) were built but not committed" % len(rows))
    for status, path in rows[:40]:
        print("   %-3s %s" % (status, path))
    if len(rows) > 40:
        print("   ... and %d more" % (len(rows) - 40))
    print(
        "\n  A build step wrote these and the commit step did not stage them,\n"
        "  so the run threw the work away and reported success. Add the path\n"
        "  to the 'git add' list in the workflow that built it.\n"
        "\n  If a file genuinely should not be committed, add it to IGNORE in\n"
        "  this script with a reason, or to .gitignore.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
