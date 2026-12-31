#!/usr/bin/env python3
"""A run log must never end up in a commit.

WHY THIS EXISTS
---------------
Every `amazon shelf check` failure on 21-22 Dec 2026 was one mistake, made
once and then repeated by four scheduled runs:

    - name: Ask Amazon where each product belongs
      run: python3 -I scripts/check-amazon-shelves.py --apply | tee shelf.txt

`tee shelf.txt` writes at the repository root. The next step runs
`git add -A`, so the log goes into the commit. publish.sh then compares the
commit against its list of generated paths, finds a file "a refresh never
writes", and -- correctly, this is the guard that saved three hand-written
source files on 22 Dec -- refuses to yield on a rebase conflict and exits 1.

The work itself was fine every time. Amazon had been asked, the shelves had
been decided, the pages had been rebuilt, the gate was green. The run died
holding a log file.

MJ, on the call: "you have to fix it because I got from 157. A lot of runs
failed. A lot of emails." Fixing the four runs is not the fix. This is: the
next workflow step that tees a log into the repo fails here, on a branch,
before it can fail a scheduled run at 4am.

WHAT IT CHECKS
--------------
For every workflow, every path written with `| tee X` or `> X`:
  1. it must be under $RUNNER_TEMP (or runner.temp), or
  2. it must sit inside publish.sh's generated set -- a real site file that
     a rebuild produces, like posts/today.txt.
Anything else is a run log in the working tree, and is reported.

It also fails on any such path that git is currently tracking, which is the
state the repo was actually in: shelf.txt, retire.txt, retired-count.txt and
gap-count.txt were all committed files.

Run: python3 scripts/check-no-run-logs.py
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"

# Read the generated set from publish.sh rather than keeping a second copy.
# Two lists that must agree is the drift that check-rebuild-list.py exists
# for; this one reads the original.
def generated_pattern():
    sh = (ROOT / "scripts" / "publish.sh").read_text()
    m = re.search(r"^GENERATED='(\^.*)'\s*$", sh, re.M)
    if not m:
        print("::error::could not find GENERATED= in scripts/publish.sh")
        sys.exit(1)
    return re.compile(m.group(1))


# `| tee foo.txt` and `> foo.txt`, but not `>> /dev/null`, `>&2`, etc.
TEE = re.compile(r"\|\s*tee\s+(?:-a\s+)?([^\s|;&]+)")
# `=` and `-` are excluded before the `>` so inline JavaScript is not read as
# a shell redirect: `r=>console.log(...)` is an arrow function, not a file
# called console.log (31 Dec, coupon-bridge.yml). Same for `>=` and `->`.
REDIR = re.compile(r"(?<![0-9>=-])>\s*([A-Za-z0-9_./-]+\.(?:txt|log|md|json|csv))")

TEMPISH = ("$RUNNER_TEMP", "${RUNNER_TEMP}", "${{ runner.temp }}",
           "/tmp/", "$GITHUB_OUTPUT", "$GITHUB_STEP_SUMMARY", "/dev/")


def tracked() -> set:
    out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                         capture_output=True, text=True, check=False)
    return set(out.stdout.split())


def main() -> int:
    gen = generated_pattern()
    live = tracked()
    faults = []

    for wf in sorted(WORKFLOWS.glob("*.yml")):
        text = wf.read_text()
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            for m in list(TEE.finditer(line)) + list(REDIR.finditer(line)):
                raw = m.group(1).strip().strip('"').strip("'")
                if any(k in m.group(0) or k in raw for k in TEMPISH):
                    continue
                if raw.startswith("/") or raw.startswith("$"):
                    continue
                path = raw.lstrip("./")
                if gen.match(path):
                    continue            # a real generated site file
                faults.append((wf.name, path, "written into the working tree"))
                if path in live:
                    faults.append((wf.name, path, "AND git is tracking it"))

    # Belt and braces: a tracked run log at the repo root, whoever wrote it.
    for path in sorted(live):
        if "/" in path:
            continue
        if re.fullmatch(r"(shelf|retire|retired-count|gap-count|static|clicks|body|out|log)\.(txt|md|log)", path):
            faults.append(("(tracked)", path, "a run log is committed at the repo root"))

    if faults:
        print("::error::a run log can reach a commit, which is how four "
              "scheduled runs died on 21-22 Dec:")
        for wf, path, why in faults:
            print("    %-28s %-22s %s" % (wf, path, why))
        print()
        print("Write it to \"$RUNNER_TEMP/<name>\" instead, and keep it out of git.")
        print("If it is genuinely a site file, add its directory to GENERATED")
        print("in scripts/publish.sh -- and only then.")
        return 1

    print("no workflow writes a run log into the working tree")
    return 0


if __name__ == "__main__":
    sys.exit(main())
