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


def test_the_score_path_is_the_one_that_actually_runs():
    """deal-score.js has the last word on order, so the rotation lives there.

    The first attempt rotated inside amazon-live.js, subcat-amazon.js and
    glitch-live.js, before the cards were rendered. It did nothing: sortGrid
    re-sorts every grid afterwards by percentOff * sqrt(dollarsSaved) and put
    it all back. The live shelf came back 76, 89, 66, 40 -- not even
    descending. The rotation has to happen after that sort.
    """
    src = (ROOT / "js" / "deal-score.js").read_text(encoding="utf-8",
                                                    errors="replace")
    body = src[src.find("function sortGrid("):src.find("function sortAllGrids(")]
    assert "byHourScored" in body, \
        "sortGrid does not rotate; whatever rotates earlier is undone here"
    assert body.find("scored.sort") < body.find("byHourScored"), \
        "the rotation runs before the score sort, which undoes it"

    for other in ("amazon-live.js", "subcat-amazon.js", "glitch-live.js"):
        o = (ROOT / "js" / other).read_text(encoding="utf-8", errors="replace")
        assert "EBFRotate" not in o, \
            ("%s rotates too, which does nothing and reads as if it does "
             "something" % other)


def test_the_score_rotation_keeps_the_page_good():
    got = _run("""
      const items = [];
      for (let i = 0; i < 200; i++) {
        const off = 20 + Math.floor(i / 4) % 60, saved = 5 + (i * 7) % 300;
        items.push({ id: 'c' + i, s: off * Math.sqrt(saved) });
      }
      items.sort((a, b) => b.s - a.s);
      const seen = new Set();
      let worstOfFirstPage = [];
      for (let h = 0; h < 6; h++) {
        const out = R.byHourScored(items, x => x.s, { hour: h });
        seen.add(out.slice(0, 24).map(x => x.id).join(','));
        worstOfFirstPage.push(Math.min.apply(null, out.slice(0, 24).map(x => x.s)));
      }
      const flat = R.byHourScored(items, x => x.s, { hour: 3 });
      let worstJump = 1;
      for (let i = 1; i < flat.length; i++)
        worstJump = Math.max(worstJump, flat[i].s / flat[i - 1].s);
      console.log(JSON.stringify({
        distinct: seen.size, kept: flat.length === items.length,
        worstJump: worstJump,
        spread: Math.max.apply(null, worstOfFirstPage)
                - Math.min.apply(null, worstOfFirstPage),
        best: Math.max.apply(null, worstOfFirstPage)
      }));
    """)
    assert got["distinct"] >= 5, \
        "only %d distinct first pages over 6 hours" % got["distinct"]
    assert got["kept"], "the score rotation lost rows"
    # The cap is HARD_FLOOR in rotate.js: a band never reaches past half the
    # leader's score, so nothing can sit above a card more than twice as good.
    # This used to assert 1.25x. That was the earlier, tighter design, and it
    # bought so little movement that the page was reordered without a shopper
    # ever seeing a different deal -- 0 or 1 new card an hour on the real
    # /deals/computers/ curve. Loosening it to the hard floor is what makes
    # "a different page every hour" true; 2x is the line, and it is enforced
    # here rather than assumed.
    assert got["worstJump"] <= 2.0 + 1e-9, \
        ("a card was shown above one %.2fx better than it; the hard floor is "
         "meant to cap that at 2.00x" % got["worstJump"])
    assert got["spread"] < got["best"] * 0.12, \
        ("the weakest card on the first page swings by %d between hours; some "
         "hours get a visibly worse page" % got["spread"])


def test_the_first_page_genuinely_changes_on_a_real_curve():
    """Reordering is not changing.

    Scores off the live /deals/computers/ shelf on 29 Dec: 3172, 2236, 1929,
    1690, 1560, ... then a long slow tail. Early versions reordered the first
    page every hour while showing a shopper the same 24 products, because the
    band start moved by exactly one card an hour however large the band. The
    step is now proportional to the band.
    """
    got = _run("""
      const top = [3172,2236,1929,1690,1560,1544,1534,1501,1386,1326];
      const items = [];
      top.forEach((s, i) => items.push({ id: 't' + i, s: s }));
      for (let i = 0; i < 330; i++)
        items.push({ id: 'r' + i, s: 1300 * Math.pow(0.992, i) });
      items.sort((a, b) => b.s - a.s);
      const page = h => R.byHourScored(items, x => x.s, { hour: h }).slice(0, 24);
      const a = page(0).map(x => x.id);
      const b = page(1).map(x => x.id);
      const seen = new Set();
      for (let h = 0; h < 8; h++) seen.add(page(h).map(x => x.id).join(','));
      let bestOnPage = true;
      for (let h = 0; h < 8; h++)
        if (!page(h).some(x => x.s === 3172)) bestOnPage = false;
      console.log(JSON.stringify({
        fresh: b.filter(x => !a.includes(x)).length,
        distinct: seen.size,
        bestAlwaysOnFirstPage: bestOnPage
      }));
    """)
    assert got["fresh"] >= 6, \
        ("only %d of the first 24 cards changed in an hour; the page is being "
         "reordered, not changed" % got["fresh"])
    assert got["distinct"] >= 7, \
        "only %d distinct first pages over 8 hours" % got["distinct"]
    assert got["bestAlwaysOnFirstPage"], \
        "the best deal fell off the first page; it must always be visible"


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
