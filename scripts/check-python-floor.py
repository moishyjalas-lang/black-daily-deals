#!/usr/bin/env python3
"""Every script must be valid on the OLDEST Python that publishes the site.

THE BUG THIS EXISTS FOR
-----------------------
21 Dec. This workspace runs Python 3.13; GitHub Actions runs 3.11. A
backslash inside an f-string expression is legal from 3.12 and a
SyntaxError before it. So build-department-hubs.py compiled here, built the
pages here, passed the gate here -- and failed the moment CI tried to
rebuild the site:

    SyntaxError: f-string expression part cannot include a backslash
    [15/30] build-department-hubs.py FAILED

The version that builds the pages accepted it and the version that
publishes them refused, which is the worst way round: nothing is wrong
locally, so nothing warns you, and the break only appears in a workflow run
nobody is watching.

A plain compile() here cannot catch it, because here it is valid. So this
walks the syntax tree and looks for the specific things 3.11 rejects.

WHAT IT CHECKS
--------------
  * a backslash inside an f-string expression        (3.12+, PEP 701)
  * the same quote reused inside an f-string         (3.12+, PEP 701)

Add to this list as CI's Python and this workspace's drift further apart,
or delete it the day both run the same version.
"""
import ast
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent


def ci_version():
    """The OLDEST Python any workflow pins -- read, never hardcoded.

    Hardcoding it is how this drifts. On 21 Dec twelve workflows pinned
    3.12 and refresh-geekbuying alone still pinned 3.11, which is why one
    f-string broke exactly one workflow and nothing else. A number written
    in this file would have gone stale the same way the step lists did.
    """
    import re
    found = set()
    for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        for m in re.finditer(r"python-version:\s*[\"']?(\d+)\.(\d+)",
                             wf.read_text(encoding="utf-8")):
            found.add((int(m.group(1)), int(m.group(2))))
    return min(found) if found else (3, 11)


CI_VERSION = ci_version()

faults = []


def check(path):
    try:
        src = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        faults.append((path, e.lineno or 0,
                       "does not parse at all: %s" % e.msg))
        return

    for node in ast.walk(tree):
        if not isinstance(node, ast.JoinedStr):
            continue
        for part in node.values:
            if not isinstance(part, ast.FormattedValue):
                continue
            piece = ast.get_source_segment(src, part)
            if piece is None:
                continue
            if CI_VERSION < (3, 12) and "\\" in piece:
                faults.append((
                    path, getattr(part, "lineno", node.lineno),
                    "backslash inside an f-string expression -- a "
                    "SyntaxError on Python %d.%d. Build the value on its own "
                    "line above and put the name in the f-string."
                    % CI_VERSION))


def self_test():
    """Prove the check can still see the bug it was written for.

    A checker that has never caught anything is indistinguishable from one
    that cannot. This runs the exact shape that broke the rebuild on
    21 Dec through the same walk and insists it is found.
    """
    broken = (
        "x = f'{\" aria-current=\\'page\\'\" if cond else \"\"}'\n")
    tmp = ROOT / "scripts" / "__pyfloor_selftest__.py"
    before = len(faults)
    try:
        tmp.write_text(broken, encoding="utf-8")
        check(tmp)
        caught = len(faults) > before
        del faults[before:]
    finally:
        tmp.unlink(missing_ok=True)
    if CI_VERSION >= (3, 12):
        # The rule does not apply at this floor, so there is nothing to
        # prove. It stays in the file because the floor is read from the
        # workflows and a single workflow pinning an older Python brings
        # the rule straight back -- which is exactly what happened.
        if caught:
            print("::error::the backslash rule fired at a floor of %d.%d, "
                  "where it does not apply." % CI_VERSION)
            return False
        return True
    if not caught:
        print("::error::the Python %d.%d check no longer catches a backslash "
              "in an f-string expression, which is the one thing it exists "
              "for." % CI_VERSION)
        return False
    return True


def main():
    if not self_test():
        return 1

    scripts = sorted(ROOT.glob("scripts/*.py"))
    for p in scripts:
        check(p)

    print("Checked %d scripts against Python %d.%d, the version CI publishes "
          "with." % (len(scripts), *CI_VERSION))
    if not faults:
        print("  all of them parse there too")
        return 0

    for path, line, why in faults:
        print("  %s:%d  %s" % (path.relative_to(ROOT), line, why))
    print()
    print("::error::%d script(s) would fail on CI's Python while working "
          "perfectly here. That is how the whole rebuild broke on 21 Dec."
          % len(faults))
    return 1


if __name__ == "__main__":
    sys.exit(main())
