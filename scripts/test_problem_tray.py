#!/usr/bin/env python3
"""One odd product must not take a whole store down with it.

On 7 Dec a single Verb row -- "Ghost Shampoo", both price columns at 10.00
with the discount blank -- stopped the entire import. MJ got a "Run failed"
email over one shampoo, and the other 269 products never reached the site.

The guard was right to distrust that row. It was wrong for one row to be
fatal. So an unreadable row now goes into a needs-a-look tray and the rest of
the store publishes.

But the opposite mistake is worse and quieter: if a merchant changes their
file's shape, nearly every row becomes unreadable, and publishing the handful
that still parse would silently shrink the store to a fraction of itself with
no error at all. So a large share unreadable still stops the run.

This checks both, by running the real importer on real-shaped files.
"""
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
FAILED = []


def check(label, got, want):
    if got == want:
        print("  ok    %-50s %s" % (label, got))
    else:
        print("  FAIL  %-50s got %r, wanted %r" % (label, got, want))
        FAILED.append(label)


def read_live_tray():
    """The real data/needs-a-look.json, or None. Used to prove this test
    leaves it exactly as it found it."""
    f = ROOT / "data" / "needs-a-look.json"
    return f.read_text() if f.exists() else None


def row(pid, title, cat, sale, retail, disc, dtype="amount"):
    f = [""] * 26
    f[0], f[1], f[3] = pid, title, cat
    f[5] = "https://click.linksynergy.com/deeplink?id=x&murl=https://e.com/" + pid
    f[6] = "https://cdn.example.com/%s.jpg" % pid
    f[10], f[11] = disc, dtype
    f[12], f[13] = sale, retail
    f[16], f[20], f[22], f[25] = "Anker", "Anker Solix", "in-stock", "USD"
    return "|".join(f)


def good(i):
    """A normal discounted row: retail - discount == sale, as the guard needs."""
    retail = 100.0 + i
    sale = retail - 10
    return row("ok%03d" % i, "Anker SOLIX C1000 Unit %03d" % i, "C1000",
               "%.2f" % sale, "%.2f" % retail, "10.00")


def bad(i):
    """The Ghost Shampoo shape the guard cannot read: blank discount,
    different prices. Genuinely ambiguous -- which column is which?"""
    return row("bad%03d" % i, "Odd Product %03d" % i, "C1000",
               "8.00", "16.00", "")


def write_feed(path, rows):
    path.write_text("\n".join(["HDR|53552|Anker Solix|20261207"] + rows
                              + ["TRL|%d" % len(rows)]) + "\n")


def run_import(feed, out):
    env = dict(os.environ, RAKUTEN_OUT=str(out))
    return subprocess.run([sys.executable, str(SCRIPTS / "import-rakuten.py"), str(feed)],
                          capture_output=True, text=True, env=env, timeout=600)


def main():
    ir_spec = importlib.util.spec_from_file_location("ir", SCRIPTS / "import-rakuten.py")
    ir = importlib.util.module_from_spec(ir_spec)
    ir_spec.loader.exec_module(ir)
    floor, share = ir.FORMAT_CHANGE_FLOOR, ir.FORMAT_CHANGE_SHARE
    print("thresholds: at least %d bad rows AND over %.0f%% of the file\n"
          % (floor, share * 100))

    work = pathlib.Path(tempfile.mkdtemp(prefix="tray-"))
    live_tray_before = read_live_tray()

    # 1. A few odd rows: set aside, everything else published.
    print("A few odd products in a healthy store:")
    feed = work / "53552_a_mp.txt"
    out = work / "a.json"
    n_bad = floor - 1                       # under the floor on purpose
    write_feed(feed, [good(i) for i in range(80)] + [bad(i) for i in range(n_bad)])
    r = run_import(feed, out)
    check("the run survives", r.returncode, 0)
    if out.exists():
        check("the good products published", len(json.loads(out.read_text())), 80)
    else:
        FAILED.append("no output written")
        print((r.stdout or "")[-500:])
    tray = work / "needs-a-look.json"
    check("a tray was written", tray.exists(), True)
    if tray.exists():
        t = json.loads(tray.read_text())
        check("every odd row is in the tray", len(t["rows"]), n_bad)
        check("the tray says which store", t["rows"][0]["store"], "Anker Solix")
        check("the tray keeps the raw prices",
              (t["rows"][0]["sale"], t["rows"][0]["retail"], t["rows"][0]["discount"]),
              ("8.00", "16.00", ""))
    # data/needs-a-look.json legitimately exists once a real run has
    # committed one, so its presence proves nothing. What matters is that
    # THIS test did not touch it.
    check("the live tray was not touched",
          live_tray_before == read_live_tray(), True)

    # 2. A changed file shape: most rows unreadable. Must stop.
    print("\nThe merchant changes their file's shape:")
    feed2 = work / "53552_b_mp.txt"
    out2 = work / "b.json"
    write_feed(feed2, [good(i) for i in range(20)] + [bad(i) for i in range(60)])
    r2 = run_import(feed2, out2)
    check("the run stops", r2.returncode != 0, True)
    said = (r2.stdout or "") + (r2.stderr or "")
    check("it says the shape changed", "shape" in said.lower(), True)
    check("it refuses to publish a fraction",
          "fraction" in said.lower(), True)
    check("yesterday's catalogue is left alone", out2.exists(), False)

    if FAILED:
        print("\n%d check(s) failed" % len(FAILED))
        return 1
    print("\nAll problem-tray checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
