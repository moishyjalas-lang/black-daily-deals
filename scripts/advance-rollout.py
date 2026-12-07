#!/usr/bin/env python3
"""Let each staged store publish one more day's batch.

Run once per day, after the catalogues are downloaded and before they are
imported:

    python3 scripts/advance-rollout.py <file.txt> [<file2.txt> ...]

It reads each catalogue with the importer's own parser, so the row counts are
the real ones, then raises that store's allowance by store_rollout.DAILY_STEP
up to the full catalogue size.

Advancing is deliberately NOT part of the import. Imports run several times a
day and can be re-run by hand; if advancing lived there, a busy afternoon
would push a staged store to full size in hours, which is the whole thing
this was built to avoid. store_rollout.advance() also records the date it
last stepped, so running this twice in one day is harmless.
"""
import importlib.util
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent


def _load(name, filename=None):
    spec = importlib.util.spec_from_file_location(name, HERE / (filename or (name + ".py")))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main():
    files = sys.argv[1:]
    if not files:
        print("nothing to advance: no catalogue files given")
        return 0

    ir = _load("import_rakuten", "import-rakuten.py")
    rollout = _load("store_rollout")

    moved = 0
    for f in files:
        path = pathlib.Path(f)
        if not path.exists():
            print("  %-34s (absent)" % path.name)
            continue
        try:
            mid, merchant, rows = ir.parse(str(path))
        except SystemExit as e:
            # A truncated download is the import's problem to refuse, not
            # this script's to crash on.
            print("  %-34s skipped: %s" % (path.name, e))
            continue

        total = len(rows)
        if total <= rollout.FULL_AT_ONCE:
            print("  %-22s %6d rows  all at once, nothing to stage"
                  % ((merchant or mid)[:22], total))
            continue

        before, after = rollout.advance(mid, total)
        if after == before:
            print("  %-22s %6d rows  already advanced today, still %d"
                  % ((merchant or mid)[:22], total, after))
            continue
        moved += 1
        left = total - after
        print("  %-22s %6d rows  allowance %d -> %d (%d still waiting)"
              % ((merchant or mid)[:22], total, before, after, left))
        if left == 0:
            print("        this store is now fully published")

    print("\nadvanced %d store(s)" % moved)
    return 0


if __name__ == "__main__":
    sys.exit(main())
