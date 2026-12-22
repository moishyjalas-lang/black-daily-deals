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
in_shell = set(re.findall(r'python3\s+(scripts/build-[a-z0-9-]+\.py)', shell))

# the heavy full-site rebuild the three store refreshes use must also
# cover everything the gate rebuilds, for the same reason
site = (root / "scripts" / "rebuild-site.py").read_text()
in_site = set("scripts/" + m for m in re.findall(r'Step\("(build-[a-z0-9-]+\.py)"', site))

missing = sorted(in_gate - in_shell)
extra = sorted(in_shell - in_gate)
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

if missing or extra or site_missing:
    sys.exit(1)

print("  gate, rebuild-generated.sh and rebuild-site.py agree on all %d builders" % len(in_gate))
