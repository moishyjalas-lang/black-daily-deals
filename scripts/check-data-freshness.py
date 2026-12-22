#!/usr/bin/env python3
"""Every data file the browser fetches must have a scheduled job behind it.

WHY THIS CHECK EXISTS

On 22 Dec the coupon chips went live reading data/store-coupons.json. The
file was built by hand from one run of the importer, and nothing rebuilt it.
js/ebf-card.js refuses a coupon file older than eight hours, so the system was
eight hours from switching itself off. Nothing would have errored. No run
would have failed. The chips would simply have stopped appearing, and the most
likely reading of that would have been "the coupon code is broken again"
rather than "the file behind it went stale".

That is the whole class of fault worth a check: a file the SITE reads at
runtime, with no JOB writing it. The gate cannot see stale data -- but it can
see that nothing is scheduled to refresh it, which is the cause rather than
the symptom.

HOW IT TELLS PERISHABLE FROM STRUCTURAL

A file that carries a "built" timestamp is declaring itself perishable: it is
a snapshot of something that changes outside this repo, and its own writer
thought the read-time age mattered enough to record. Those need a job.

Files without one are structural -- data/config.json, the eBay and Amazon
category maps, data/announcements.json. They change when a person decides
something changes, not when a shop withdraws an offer, so "stale" is not a
state they can be in and a cron would have nothing to do.

That rule is deliberately a property of the DATA rather than a list kept
here. Any new live feed that stamps itself gets this check for free, which is
the opposite of how store-coupons.json slipped through: nothing had to be
remembered.

WHAT IT DOES NOT CHECK

It does not check that the data is correct, or that the last run succeeded;
run-failed.yml covers a failing job. It does not check files the BUILD reads
(data/category-tree.json and friends) -- those are baked into pages at build
time, so a stale one shows up as stale pages, which other checks catch.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# A data file may legitimately have no job: one a person maintains by hand and
# that does not go out of date on its own. Each entry needs a reason, so that
# adding one is a decision rather than a way to quiet the check.
BY_HAND = {
    "data/store-coupons-test.json": "fixture for scripts/test_cj_coupons.py, never served",
}


def perishable(rel):
    """True when the file's own writer stamped it with a build time."""
    import json

    try:
        doc = json.loads((ROOT / rel).read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return False
    return isinstance(doc, dict) and "built" in doc


def fetched_by_browser():
    """Data files that js/ or css/ ask for at runtime."""
    want = {}
    for d in ("js", "css"):
        for f in sorted((ROOT / d).rglob("*")):
            if f.suffix not in (".js", ".css"):
                continue
            text = f.read_text(encoding="utf-8", errors="replace")
            for m in re.finditer(r"['\"(](/?(?:data/[\w./-]+\.json))['\"?)]", text):
                want.setdefault(m.group(1).lstrip("/"), set()).add(
                    str(f.relative_to(ROOT))
                )
    return want


def script_that_writes(rel):
    """The script whose source names this path as something it writes."""
    out = []
    for f in sorted((ROOT / "scripts").glob("*.py")) + sorted(
        (ROOT / "scripts").glob("*.sh")
    ):
        # A gate check never writes site data, and this one names every data
        # path it inspects -- without this it reports ITSELF as the writer of
        # whatever it is checking, which would hide a file that has no real
        # writer at all.
        if f.name.startswith(("check-", "test_")):
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        # a write looks like write_text / open(..., "w") / json.dump near the path
        if rel.split("/")[-1] not in text:
            continue
        if re.search(r"write_text|open\([^)]*['\"]w|json\.dump", text):
            out.append(f.name)
    return out


def scheduled_scripts():
    """Scripts that some workflow runs on a cron, not only on dispatch."""
    runs = set()
    for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        text = wf.read_text(encoding="utf-8", errors="replace")
        if not re.search(r"^\s*schedule:", text, re.M):
            continue
        for m in re.finditer(r"(?:python3?\s+)?scripts/([\w.-]+\.(?:py|sh))", text):
            runs.add(m.group(1))
        # rebuild-site.py runs a list of scripts of its own
        if "rebuild-site.py" in text:
            rb = (ROOT / "scripts" / "rebuild-site.py").read_text(
                encoding="utf-8", errors="replace"
            )
            for m in re.finditer(r"['\"]([\w.-]+\.py)['\"]", rb):
                runs.add(m.group(1))
    return runs


def main():
    want = fetched_by_browser()
    sched = scheduled_scripts()
    problems, structural = [], []

    for rel in sorted(want):
        if rel in BY_HAND:
            continue
        if not (ROOT / rel).exists():
            problems.append(
                "%s is fetched by %s but does not exist"
                % (rel, ", ".join(sorted(want[rel])))
            )
            continue
        if not perishable(rel):
            structural.append(rel)
            continue
        writers = script_that_writes(rel)
        if not writers:
            problems.append(
                "%s is fetched by %s and no script in scripts/ writes it"
                % (rel, ", ".join(sorted(want[rel])))
            )
            continue
        if not (set(writers) & sched):
            problems.append(
                "%s is fetched by %s. %s writes it, but NO scheduled workflow "
                "runs it -- the file can only go stale.\n"
                "        Give it a cron (see .github/workflows/refresh-coupons.yml)"
                % (rel, ", ".join(sorted(want[rel])), " or ".join(writers))
            )

    if problems:
        print("Data files the browser reads with nothing keeping them fresh:")
        for p in problems:
            print("  - " + p)
        return 1

    live = [r for r in want if r not in BY_HAND and perishable(r)]
    print(
        "data freshness: %d live file(s) with a scheduled job, %d structural"
        % (len(live), len(structural))
    )
    for r in sorted(live):
        print("    live: %s (%s)" % (r, " or ".join(script_that_writes(r))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
