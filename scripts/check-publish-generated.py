#!/usr/bin/env python3
"""Every directory a build script writes must be inside publish.sh's GENERATED.

WHY

scripts/publish.sh resolves a push race by yielding: if another run published a
complete build of the same catalogue first, this run's rebuild is superseded
and it resets. That is only safe for generated files, so before resetting it
checks whether the commit carries anything outside a pattern called GENERATED,
and refuses if it does -- a guard added on 22 Dec after a yield destroyed three
brand-new source files.

The guard is only as good as the pattern. On 23 Dec a Rakuten refresh hit a
conflict confined to generated paths, and the guard stopped it anyway:

    this commit carries files a refresh never writes, so yielding would
    destroy them:
        glitch/index.html

glitch/index.html is written by build-glitch-shelf.py like every other shelf.
It simply was not in the pattern, so the guard read a generated file as
hand-written source and failed the whole refresh. Nothing was destroyed, which
is the guard working -- but the store lost its refresh, and the only signal was
a red workflow among several.

WHAT THIS CHECKS

Every `ROOT / "<dir>"` output a build script declares is matched by the
pattern. It does not check the reverse: the pattern may legitimately cover
paths no build script declares (sitemap*.xml, index.html, search.html and the
rest are written by scripts that name the file, not a directory).
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
PUBLISH = ROOT / "scripts" / "publish.sh"
SCRIPTS = ROOT / "scripts"

# OUT_DIR = ROOT / "glitch"   /   OUT = ROOT / "posts"
DECL = re.compile(r'(?:OUT_DIR|OUT|OUTDIR)\s*=\s*ROOT\s*/\s*["\']([A-Za-z0-9_-]+)["\']')


def pattern():
    for line in PUBLISH.read_text(encoding="utf-8").splitlines():
        if line.startswith("GENERATED="):
            return line.split("=", 1)[1].strip().strip("'\"")
    return None


def declared_dirs():
    found = {}
    for f in sorted(SCRIPTS.glob("build-*.py")):
        for d in DECL.findall(f.read_text(encoding="utf-8", errors="replace")):
            found.setdefault(d, f.name)
    return found


def main():
    pat = pattern()
    if not pat:
        print("  could not find GENERATED= in scripts/publish.sh")
        return 1
    rx = re.compile(pat)
    dirs = declared_dirs()
    missing = {d: s for d, s in dirs.items() if not rx.match(f"{d}/x.html")}
    print(f"  {len(dirs)} output director(ies) declared by build scripts")
    if missing:
        print("  NOT covered by publish.sh's GENERATED pattern:")
        for d, s in sorted(missing.items()):
            print(f"      {d}/   (written by scripts/{s})")
        print("  A refresh that touches one of these cannot yield a push race;")
        print("  it fails instead. Add the directory to GENERATED in publish.sh.")
        return 1
    print("  every one of them is inside publish.sh's GENERATED pattern")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
