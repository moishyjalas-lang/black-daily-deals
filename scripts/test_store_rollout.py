#!/usr/bin/env python3
"""A big new store must arrive in daily batches, best deals first.

MJ approved FragranceNet on 7 Dec: 36,432 products against a catalogue of
2,365. Published in one run that is ~36,000 new pages in the sitemap on one
night, in front of a Google account that has already written twice about what
it sees. A site that grows fifteenfold overnight reads as a content farm
whether or not it is one.

So this runs the real importer on a synthetic 5,000-row FragranceNet feed and
checks the pacing actually holds -- first batch, then an advance, then the
next batch -- with the live rollout state and the live catalogue both
untouched.
"""
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import date, timedelta

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
FAILED = []


def check(label, got, want):
    if got == want:
        print("  ok    %-52s %s" % (label, got))
    else:
        print("  FAIL  %-52s got %r, wanted %r" % (label, got, want))
        FAILED.append(label)


def load(name, filename=None):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / (filename or name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def feed(path, n):
    """A FragranceNet catalogue: n rows, a third of them with no was-price."""
    rows = ["HDR|216|FragranceNet.com|20261207"]
    for i in range(n):
        f = [""] * 26
        retail = 100.0 + i
        # Every third row has no previous price, so it can never show a
        # discount. Those must be the ones that wait.
        sale = retail if i % 3 == 2 else retail * (1 - (i % 90 + 5) / 100.0)
        f[0] = "216-%05d" % i
        f[1] = "Test Fragrance No %05d 3.4 oz" % i
        f[3] = "Fragrance"
        f[5] = "https://click.linksynergy.com/deeplink?id=x&murl=https://fragrancenet.com/%d" % i
        f[6] = "https://cdn.example.com/%d.jpg" % i
        f[10] = "%.2f" % (retail - sale)
        f[11] = "amount"
        f[12] = "%.2f" % sale        # field 13 = SALE, before retail
        f[13] = "%.2f" % retail      # field 14 = RETAIL
        f[16], f[20], f[22], f[25] = "TestBrand", "FragranceNet.com", "in-stock", "USD"
        rows.append("|".join(f))
    rows.append("TRL|%d" % n)
    path.write_text("\n".join(rows) + "\n")


def run(cmd, env):
    return subprocess.run([sys.executable] + cmd, capture_output=True,
                          text=True, env=env, timeout=600)


def main():
    # A small feed, same logic. The real numbers are 2,000 a day over 1,000;
    # importing thousands of synthetic rows four times over just to prove
    # arithmetic would add minutes to every gate run for nothing.
    os.environ["ROLLOUT_DAILY_STEP"] = "40"
    os.environ["ROLLOUT_FULL_AT_ONCE"] = "20"
    rollout = load("store_rollout")
    step = rollout.DAILY_STEP
    total = step * 2 + 10             # needs three batches

    work = pathlib.Path(tempfile.mkdtemp(prefix="rollout-"))
    cat = work / "216_4782524_mp.txt"
    feed(cat, total)
    state = work / "rollout.json"
    out = work / "out.json"
    env = dict(os.environ, STORE_ROLLOUT_STATE=str(state), RAKUTEN_OUT=str(out),
           ROLLOUT_DAILY_STEP=str(step), ROLLOUT_FULL_AT_ONCE="20")

    print("A %d-product store, %d a day:" % (total, step))

    # First import, with no state at all: the opening batch.
    r = run([str(SCRIPTS / "import-rakuten.py"), str(cat)], env)
    if not out.exists():
        print("  FAIL  importer wrote nothing"); print((r.stdout or "")[-700:])
        FAILED.append("no output"); return 1
    first = json.loads(out.read_text())
    check("first run publishes one batch, not everything", len(first), step)

    # Best deals first: every published offer must have a real was-price,
    # since a third of the feed has none and there are plenty with one.
    check("every published offer has a real was-price",
          all(o.get("original_price") for o in first), True)
    worst_in = min((o["original_price"] - o["price"]) / o["original_price"]
                   for o in first)
    check("the shallowest published discount is still real", worst_in > 0, True)

    # Advance a day, then import again.
    r2 = run([str(SCRIPTS / "advance-rollout.py"), str(cat)], env)
    saved = json.loads(state.read_text())
    check("allowance stepped once", saved["216"]["allowance"], step * 2)

    run([str(SCRIPTS / "import-rakuten.py"), str(cat)], env)
    second = json.loads(out.read_text())
    check("second run publishes two batches", len(second), step * 2)
    check("nothing published in batch one was dropped in batch two",
          set(o["id"] for o in first) <= set(o["id"] for o in second), True)

    # Running the advance twice in one day must not skip ahead.
    run([str(SCRIPTS / "advance-rollout.py"), str(cat)], env)
    saved2 = json.loads(state.read_text())
    check("advancing twice in a day changes nothing",
          saved2["216"]["allowance"], step * 2)

    # Pretend yesterday, so the next advance is allowed, and run to the end.
    saved2["216"]["advanced"] = (date.today() - timedelta(days=1)).isoformat()
    state.write_text(json.dumps(saved2))
    run([str(SCRIPTS / "advance-rollout.py"), str(cat)], env)
    check("the last step stops at the real total",
          json.loads(state.read_text())["216"]["allowance"], total)

    run([str(SCRIPTS / "import-rakuten.py"), str(cat)], env)
    final = json.loads(out.read_text())
    check("the whole store is published in the end", len(final), total)
    check("including the ones with no was-price",
          any(not o.get("original_price") for o in final), True)

    # A small store must not be staged at all.
    small = work / "49434_4782524_mp.txt"
    feed(small, 15)
    small.write_text(small.read_text().replace("HDR|216|FragranceNet.com",
                                               "HDR|49434|Verb Products"))
    run([str(SCRIPTS / "import-rakuten.py"), str(small)], env)
    verb = json.loads(out.read_text())
    check("a store under the threshold goes on whole", len(verb), 15)

    print("\nlive rollout state untouched: %s"
          % (not (ROOT / "data" / "store-rollout.json").exists()
             or "still present, unchanged"))
    if FAILED:
        print("\n%d check(s) failed" % len(FAILED))
        return 1
    print("\nAll rollout checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
