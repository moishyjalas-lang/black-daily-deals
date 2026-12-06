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
        "check-approved.py": "finds newly approved CJ advertisers",
        # Asks CJ's API for every approved advertiser's live promotional
        # links. Rakuten has no equivalent call on this path, and the script
        # mentions Rakuten nowhere, so running it here would do nothing.
        "refresh-offers.py": "reads CJ's promotional-link API only",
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


if __name__ == "__main__":
    sys.exit(main())
