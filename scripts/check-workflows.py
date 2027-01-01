#!/usr/bin/env python3
"""Refuse to let the two refresh workflows drift apart.

WHY THIS EXISTS
---------------
On 6 Dec 2026 the Rakuten refresh failed and the CJ refresh passed, every
three hours, and the difference was not in any Python file. refresh-rakuten.yml
simply did not run build-daily-bests.py or build-gift-plans-section.py. Both
write product links INTO index.html. So a Rakuten run would rebuild the
catalogue, delete the deal pages of products that had left, and leave the
homepage still linking to them -- and the link check would correctly refuse to
publish the build.

Nothing was wrong with the code. The two lists had drifted, by hand, and
nothing was watching. That is the failure this script exists to make
impossible: it compares the build sequences of the two refresh workflows and
fails loudly when one gains or loses a step the other does not.

Run: python3 scripts/check-workflows.py
"""

import re
import pathlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WF = ROOT / ".github" / "workflows"

A = WF / "refresh-products.yml"      # CJ
B = WF / "refresh-rakuten.yml"       # Rakuten

# Steps that legitimately belong to only one of the two, with the reason.
# Anything NOT listed here must appear in both. Add to this only with a
# reason a person can check -- it is the escape hatch, so it should be small.
ALLOWED_ONLY_IN = {
    A.name: {
        # CJ imports from CJ's feeds; Rakuten from Rakuten's FTP drop. The
        # import step itself is necessarily different.
        "import-cj.py": "CJ's own importer",
        # Sends the CJ codes import-cj-coupons.py just wrote into deal_coupons.
        # It follows that step, which only this path runs.
        "ingest-coupons.py": "sends the CJ coupon codes from this path",
        "check-approved.py": "finds newly approved CJ advertisers",
        # Asks CJ's API for every approved advertiser's live promotional
        # links. Rakuten has no equivalent call on this path, and the script
        # mentions Rakuten nowhere, so running it here would do nothing.
        "refresh-offers.py": "reads CJ's promotional-link API only",
        # Same reasoning, different CJ query: this one asks Link Search for
        # promotion-type=coupon and reads coupon-code. Rakuten's coupons do
        # not come down this pipe at all, so running it on that path would
        # ask CJ about advertisers Rakuten does not have.
        "import-cj-coupons.py": "reads CJ's coupon query only",
    },
    B.name: {
        "import-rakuten.py": "Rakuten's own importer",
        # Rakuten rebuilds the department counts explicitly; the CJ workflow
        # reaches the same state through build-catalog.py.
        "build-departments.py": "explicit department rebuild on this path",
    },
}


def sequence(path: Path) -> list:
    """Every `python3 scripts/<name>.py` in the file, in order."""
    text = path.read_text(encoding="utf-8")
    return re.findall(r"python3\s+scripts/([a-zA-Z0-9_-]+\.py)", text)


def main() -> int:
    if not A.exists() or not B.exists():
        print("::error::cannot find both refresh workflows")
        return 1

    sa, sb = sequence(A), sequence(B)
    seta, setb = set(sa), set(sb)

    only_a = sorted(seta - setb - set(ALLOWED_ONLY_IN[A.name]))
    only_b = sorted(setb - seta - set(ALLOWED_ONLY_IN[B.name]))

    print("%s: %d build steps" % (A.name, len(sa)))
    print("%s: %d build steps" % (B.name, len(sb)))

    if not only_a and not only_b:
        print("\nOK  both refresh workflows run the same build steps")
        return 0

    print("\n::error::the two refresh workflows have drifted apart")
    if only_a:
        print("\n  %s runs these and %s does not:" % (A.name, B.name))
        for s in only_a:
            print("    - %s" % s)
    if only_b:
        print("\n  %s runs these and %s does not:" % (B.name, A.name))
        for s in only_b:
            print("    - %s" % s)
    print(
        "\n  Either add the missing step to the other workflow, or -- if it\n"
        "  genuinely belongs to one path only -- add it to ALLOWED_ONLY_IN in\n"
        "  this script with a reason.\n"
        "\n  This matters most for any script that writes into index.html or\n"
        "  the sitemap: if only one workflow runs it, the other will publish a\n"
        "  homepage that disagrees with the catalogue, and the link check will\n"
        "  refuse the build.")
    return 1


# One shared concurrency group for every workflow that commits to main.
#
# Added after 7 Dec. refresh-products and refresh-rakuten each had their own
# group, so GitHub was free to run both at once. Both write data/catalog.json,
# deal/, sitemap*.xml and api/. CJ ran 13:51-14:32; Rakuten committed at 14:29
# in the middle of it; CJ's own commit then hit conflicts and the run failed
# holding forty minutes of finished work. Six of that day's failure emails were
# this, not a bug in any script.
#
# A workflow that commits must therefore share the group, so the second one
# queues instead of racing. A workflow that only reads needs no group.
SHARED_GROUP = "commits-to-main"


def check_concurrency():
    bad = []
    for path in sorted(pathlib.Path(".github/workflows").glob("*.yml")):
        text = path.read_text()
        commits = re.search(r"^\s*git commit", text, re.M)
        if not commits:
            continue
        # Read the group with a regex rather than a YAML parser. The CI
        # runner has no PyYAML, and importing it here turned the gate red on
        # 7 Dec after it had just gone green locally -- the exact gap this
        # gate exists to close. Everything else in this script reads the
        # workflow files as text, so this does too.
        m = re.search(r"^concurrency:\s*$(?:\n[ \t]+.*$)*", text, re.M)
        group = None
        if m:
            g = re.search(r"^[ \t]+group:[ \t]*(\S+)", m.group(0), re.M)
            group = g.group(1).strip("\"'") if g else None
        if group != SHARED_GROUP:
            bad.append((path.name, group))
    if not bad:
        print("\nOK  every workflow that commits shares one concurrency group")
        return 0
    print("\n::error::a workflow that commits to main can race another")
    for name, group in bad:
        print("    %-26s group: %s" % (name, group or "(none)"))
    print(
        "\n  Two runs that both commit the same generated files will collide:\n"
        "  the second one's commit hits conflicts and the run dies holding\n"
        "  work it already finished. Give each of the above:\n"
        "\n    concurrency:\n      group: %s\n      cancel-in-progress: false\n"
        % SHARED_GROUP)
    return 1


def check_parse():
    """Every workflow file must be valid YAML with at least one trigger.

    31 Dec 2026: stamp-product-types.yml shipped with a colon inside an
    unquoted run: line. GitHub could not read the file, saw no triggers, and
    refused every dispatch with "Workflow does not have 'workflow_dispatch'
    trigger" -- while the gate passed, because nothing here ever parsed the
    files. A workflow that cannot run must not get past the gate.
    """
    try:
        import yaml   # installed in CI by pr-check.yml (INSTALLED_IN_CI)
    except ImportError:
        print("FAIL  PyYAML is not installed, so the workflow files cannot be checked: "
              "python3 -m pip install pyyaml")
        return 1
    bad = 0
    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        try:
            doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as e:
            mark = getattr(e, "problem_mark", None)
            where = f" line {mark.line + 1}" if mark else ""
            print(f"FAIL  {path.name} is not valid YAML{where}: GitHub cannot run it")
            bad += 1
            continue
        # PyYAML reads the bare key `on` as True
        triggers = doc.get("on", doc.get(True)) if isinstance(doc, dict) else None
        if not triggers:
            print(f"FAIL  {path.name} has no trigger (no 'on:'), so nothing can start it")
            bad += 1
    if not bad:
        print("OK  every workflow file parses and has a trigger")
    return 1 if bad else 0


def check_step_refs():
    """Every `steps.<id>.outputs` a job reads must name a step in that job.

    31 Dec 2026: refresh-products.yml gated its whole site rebuild on
    `steps.changed.outputs.changed == 'yes'`. No step had `id: changed`
    after 21 Dec, so GitHub read the missing output as empty, the condition
    was false, and the rebuild silently never ran on any CJ refresh for ten
    days. A reference to a step that does not exist is never what anyone
    means, and GitHub will not warn about it.
    """
    try:
        import yaml
    except ImportError:
        return 0          # check_parse already failed loudly on this
    bad = 0
    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        try:
            doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            continue      # reported by check_parse
        for name, job in (doc.get("jobs") or {}).items():
            steps = [st for st in (job or {}).get("steps") or [] if isinstance(st, dict)]
            ids = {st.get("id") for st in steps if st.get("id")}
            text = yaml.safe_dump(job)
            for ref in sorted(set(re.findall(r"steps\.([A-Za-z0-9_-]+)\.(?:outputs|outcome|conclusion)", text))):
                if ref not in ids:
                    print(f"FAIL  {path.name} job '{name}' reads steps.{ref}, but no step there "
                          f"has id: {ref} -- the value is always empty")
                    bad += 1
    if not bad:
        print("OK  every steps.<id> a workflow reads names a real step")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main() or check_concurrency() or check_parse() or check_step_refs())
