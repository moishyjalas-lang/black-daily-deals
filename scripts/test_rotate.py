"""The hourly rotation must not quietly make the shop worse.

MJ asked for every page to change every hour. The obvious way to do that is
to shuffle, and shuffling is the one thing that must not happen: the pages
are sorted best-first on purpose, and a shopper who lands on a shelf should
see the biggest genuine saving at the top, not a 20% deal because the clock
said so.

So the rotation only moves products WITHIN bands of near-equal discount, and
these tests hold it to that. They run the real js/rotate.js under node rather
than describing what it ought to do.
"""
import json
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent
ROTATE = ROOT / "js" / "rotate.js"

# a shelf shaped like a real one: a couple of stars, a deep middle
SHELF = []
for disc, count in ((92, 1), (88, 3), (76, 8), (62, 20),
                    (54, 60), (47, 40), (42, 80), (33, 100)):
    for i in range(count):
        SHELF.append({"id": "%d-%d" % (disc, i), "discount": disc - (i % 5)})


def _run(js):
    """Run a snippet with rotate.js loaded, and read back its JSON."""
    prog = ("global.window = {};\n"
            + ROTATE.read_text(encoding="utf-8")
            + "\nconst R = window.EBFRotate;\n"
            + "const SHELF = " + json.dumps(SHELF) + ";\n"
            + js)
    out = subprocess.run(["node", "-e", prog], capture_output=True, text=True,
                         timeout=120)
    assert out.returncode == 0, out.stderr[:400]
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_the_best_deal_stays_on_top():
    """Whatever the hour, the biggest saving leads."""
    got = _run("""
      const tops = [];
      for (let h = 0; h < 24; h++) tops.push(R.byHour(SHELF, {hour: h})[0].discount);
      console.log(JSON.stringify(tops));
    """)
    assert set(got) == {92}, \
        "the best deal was pushed off the top by the rotation: saw %s" % sorted(set(got))


def test_nothing_is_lost_or_duplicated():
    got = _run("""
      const out = R.byHour(SHELF, {hour: 11});
      const ids = out.map(r => r.id);
      console.log(JSON.stringify({n: ids.length, uniq: new Set(ids).size,
                                  src: SHELF.length}));
    """)
    assert got["n"] == got["src"], "rows went missing: %s" % got
    assert got["uniq"] == got["src"], "rows were duplicated: %s" % got


def test_bands_never_cross():
    """A worse band must never be promoted above a better one."""
    got = _run("""
      let worst = null;
      for (let h = 0; h < 24; h++) {
        const out = R.byHour(SHELF, {hour: h});
        let prev = 1e9;
        for (const r of out) {
          const band = Math.floor(r.discount / R.BAND);
          if (band > prev) { worst = {h: h, band: band, prev: prev}; break; }
          prev = band;
        }
        if (worst) break;
      }
      console.log(JSON.stringify(worst));
    """)
    assert got is None, \
        "a lower-value band jumped above a higher one: %s" % got


def test_the_page_actually_changes():
    """The whole point. If it does not move, it is not doing its job."""
    got = _run("""
      const seen = new Set();
      for (let h = 0; h < 6; h++)
        seen.add(R.byHour(SHELF, {hour: h}).slice(0, 24).map(r => r.id).join(','));
      console.log(JSON.stringify(seen.size));
    """)
    assert got >= 5, \
        "only %d distinct first pages across 6 hours; the shelf barely moves" % got


def test_quality_of_the_first_page_holds_up():
    """Changing is worthless if hour 3 is visibly worse than hour 2."""
    got = _run("""
      const rows = [];
      for (let h = 0; h < 12; h++) {
        const top = R.byHour(SHELF, {hour: h}).slice(0, 24).map(r => r.discount);
        rows.push(Math.min.apply(null, top));
      }
      console.log(JSON.stringify({lowest: Math.min.apply(null, rows),
                                  highest: Math.max.apply(null, rows)}));
    """)
    assert got["highest"] - got["lowest"] <= R_SPREAD, \
        ("the worst deal on the first page swings by %d points between hours; "
         "some hours get a visibly weaker page" % (got["highest"] - got["lowest"]))


# A band is 5 points, so the weakest deal on a first page can legitimately
# move by about one band as the rotation brings in neighbours.
R_SPREAD = 6


def test_a_list_it_cannot_score_is_handed_back_untouched():
    got = _run("""
      const odd = [{id:'a'},{id:'b'},{id:'c'}];
      const out = R.byHour(odd, {hour: 4});
      console.log(JSON.stringify(out.map(r => r.id)));
    """)
    assert got == ["a", "b", "c"], \
        "rows with no discount were reordered: %s" % got


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("  rotate: best stays on top, bands never cross, nothing lost, "
          "the page still changes")
