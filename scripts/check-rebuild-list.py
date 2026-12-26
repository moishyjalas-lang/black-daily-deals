#!/usr/bin/env python3
"""The shared rebuild list must match what the gate rebuilds.

This is the guard on scripts/rebuild-generated.sh. Workflows call that
script before staging so the gate's own rebuild is a no-op. If a
builder is added to the gate and not to the script, every gated
workflow starts going red on files the gate wrote itself -- which is
exactly what happened on 22 Dec.

Rather than trust two lists to stay in step, this reads both.
"""
import re
import sys
import pathlib

root = pathlib.Path(__file__).resolve().parent.parent
gate = (root / "scripts" / "gate.py").read_text()
shell = (root / "scripts" / "rebuild-generated.sh").read_text()

# every builder the gate runs as a step
in_gate = set(re.findall(r'"python3",\s*"(scripts/build-[a-z0-9-]+\.py)"', gate))
# fetch_build is the wrapper that EBF_NO_FETCH switches off, so a builder
# called through it is still 'run by the shell script' for this check.
in_shell = set(re.findall(
    r'(?:python3|fetch_build)\s+(scripts/build-[a-z0-9-]+\.py)', shell))

# the heavy full-site rebuild the three store refreshes use must also
# cover everything the gate rebuilds, for the same reason
site = (root / "scripts" / "rebuild-site.py").read_text()
in_site = set("scripts/" + m for m in re.findall(r'Step\("(build-[a-z0-9-]+\.py)"', site))

# Builders that FETCH FROM AMAZON. These must run before staging and must
# NOT run inside the gate.
#
# 25 Dec: the gate ran them, so every CI run re-fetched Amazon, rebuilt the
# data from whatever was in stock at that moment, and then found that the
# pages built from it differed from the ones committed minutes earlier. Check
# 43 went red and mailed MJ a failure notice for work that was entirely
# correct -- the live catalogue had simply moved underneath it.
#
# The gate's job is to prove the committed pages match the committed DATA.
# Refreshing the data is the nightly jobs' job. Keeping the two apart is what
# makes the gate deterministic.
LIVE_DATA_BUILDERS = {
    "scripts/build-amazon-subcats.py",
    "scripts/build-amazon-types.py",
    "scripts/build-coupons-page.py",
    "scripts/build-everyday-items.py",
}

missing = sorted(in_gate - in_shell)
extra = sorted(in_shell - in_gate - LIVE_DATA_BUILDERS)

# they still have to run somewhere, or the data would never refresh at all
orphaned = sorted(LIVE_DATA_BUILDERS - in_shell) + sorted(LIVE_DATA_BUILDERS - in_site)
if orphaned:
    print("  ! these fetch from Amazon and nothing refreshes them any more:")
    for o in sorted(set(orphaned)):
        print("  !   %s" % o)
    print("  ! add them back to rebuild-generated.sh and rebuild-site.py.")
site_missing = sorted(in_gate - in_site)

if site_missing:
    print("  ! the gate rebuilds these and scripts/rebuild-site.py does not:")
    for m in site_missing:
        print("  !   %s" % m)
    print("  ! the three store refreshes would go red on the gate's own output.")

if missing:
    print("  ! the gate rebuilds these, and rebuild-generated.sh does not:")
    for m in missing:
        print("  !   %s" % m)
    print("  ! every gated workflow will go red on files the gate wrote itself.")
    print("  ! add them to scripts/rebuild-generated.sh.")
if extra:
    print("  ! rebuild-generated.sh runs these and the gate does not:")
    for e in extra:
        print("  !   %s" % e)
    print("  ! harmless, but it means the two lists have drifted.")

# NO WORKFLOW THAT RUNS THE GATE MAY TURN FETCHING ON.
#
# rebuild-generated.sh does not fetch unless EBF_FETCH=1, so the ordinary case
# is safe without anyone remembering anything -- including branches cut before
# that change, which is what failed on 26 Dec after the first fix looked done.
#
# This catches the remaining way to break it: a workflow that runs the gate
# AND deliberately switches fetching back on. That would put it right back to
# judging today's catalogue against an older commit.
wf = root / ".github" / "workflows"
fetching = []
for f in sorted(wf.glob("*.yml")):
    body = f.read_text()
    if "gate.py" not in body:
        continue
    for line in body.splitlines():
        bare = line.strip()
        if bare.startswith("#"):
            continue          # a comment mentioning it is not running it
        if "EBF_FETCH=1" in bare:
            fetching.append("%s: %s" % (f.name, bare))

if fetching:
    print("  ! these run the gate and switch fetching on:")
    for x in fetching:
        print("  !   %s" % x)
    print("  ! the gate would judge today's stock against an older commit.")
    print("  ! drop EBF_FETCH=1 from them; refreshing is the nightly jobs' work.")

if missing or extra or site_missing or orphaned or fetching:
    sys.exit(1)

print("  gate, rebuild-generated.sh and rebuild-site.py agree on all %d builders" % len(in_gate))
