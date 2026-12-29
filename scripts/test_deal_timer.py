"""The countdown on a deal badge has to count down, and stop on time.

Tested on the live /deals/computers/ shelf on 29 Dec, before this existed: a
card whose end time was moved to twenty seconds away still read "ends in 11
days", and after the time had passed it STILL read "ends in 11 days" and
stayed on the page. ebf-card.js draws the badge once --

    function dealBadge(card) {
      if (card.querySelector('.ebf-deal')) return;

-- and never returns to it. "Ends in 5 days" was a sentence printed at page
load, not a timer.

These run the real js/deal-timer.js against a fake page.
"""
import json
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent
TIMER = ROOT / "js" / "deal-timer.js"

# enough of a DOM for the file to load and tick without a browser
STUB = """
let NOW = Date.now();
const realNow = Date.now;
Date.now = () => NOW;

function mkEl(tag) {
  return {
    tagName: tag, _attrs: {}, _kids: [], className: '', textContent: '',
    parentNode: null,
    setAttribute(k, v) { this._attrs[k] = String(v); },
    getAttribute(k) { return k in this._attrs ? this._attrs[k] : null; },
    removeAttribute(k) { delete this._attrs[k]; },
    appendChild(c) { c.parentNode = this; this._kids.push(c); return c; },
    removeChild(c) { this._kids = this._kids.filter(x => x !== c); c.parentNode = null; },
    closest(sel) {
      if (sel === '.deal-card') return null;
      if (sel === 'a.card') return this.tagName === 'a' ? this : this.parentNode;
      return null;
    },
    querySelector(sel) {
      if (sel === '.ebf-deal')
        return this._kids.find(k => k.className === 'ebf-deal') || null;
      return null;
    },
    dispatchEvent() { return true; }
  };
}

const CARDS = [];
global.CustomEvent = function () {};
global.document = {
  readyState: 'complete',
  addEventListener() {},
  createElement: mkEl,
  querySelectorAll(sel) {
    if (sel === '[data-deal-ends]')
      return CARDS.filter(c => c.getAttribute('data-deal-ends') != null);
    return [];
  },
  body: { contains: () => true }
};
global.window = { document: global.document };
// the file schedules itself forever; let it, but do not let that hold
// node open or every test would sit here until the timeout killed it
global.setTimeout = () => 0;
global.clearTimeout = () => {};

function addCard(opts) {
  const c = mkEl('a');
  c.setAttribute('data-id', opts.id);
  if (opts.ends) c.setAttribute('data-deal-ends', opts.ends);
  if (opts.badge) c.setAttribute('data-deal-badge', opts.badge);
  if (opts.off != null) c.setAttribute('data-off', opts.off);
  if (opts.price != null) c.setAttribute('data-price', opts.price);
  const grid = { removeChild(x) { CARDS.splice(CARDS.indexOf(x), 1); } };
  c.parentNode = grid;
  const badge = mkEl('span');
  badge.className = 'ebf-deal';
  badge.textContent = opts.text || '';
  c.appendChild(badge);
  CARDS.push(c);
  return c;
}
"""


def _run(js):
    prog = (STUB + TIMER.read_text(encoding="utf-8")
            + "\nconst T = window.EBFDealTimer;\n" + js)
    out = subprocess.run(["node", "-e", prog], capture_output=True, text=True,
                         timeout=120)
    assert out.returncode == 0, out.stderr[:600]
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_the_wording_counts_down_through_every_unit():
    got = _run("""
      const s = ms => T.untilText(ms);
      console.log(JSON.stringify({
        d5:  s(5 * 86400000),
        d1:  s(1 * 86400000 + 3600000),
        h3:  s(3 * 3600000),
        h1:  s(3600000 + 60000),
        m40: s(40 * 60000),
        m1:  s(61000),
        s30: s(30000),
        s1:  s(1500),
        gone: s(0),
        past: s(-5000)
      }));
    """)
    assert got["d5"] == "5 days", got
    assert got["d1"] == "1 day", got
    assert got["h3"] == "3 hours", got
    assert got["h1"] == "1 hour", got
    assert got["m40"] == "40 minutes", got
    assert got["m1"] == "1 minute", got
    assert got["s30"] == "30 seconds", got
    assert got["s1"] == "1 second", got
    assert got["gone"] == "" and got["past"] == "", \
        "a finished deal still produced wording: %s" % got


def test_the_badge_text_actually_changes_as_time_passes():
    """The whole complaint. It said 11 days with twenty seconds left."""
    got = _run("""
      const c = addCard({ id: 'B01', badge: 'Limited time deal',
                          ends: new Date(Date.now() + 90000).toISOString(),
                          off: 40, text: 'Limited time deal - ends in 11 days' });
      const seen = [];
      T.tick();                       seen.push(c.querySelector('.ebf-deal').textContent);
      NOW += 31000;  T.tick();        seen.push(c.querySelector('.ebf-deal').textContent);
      NOW += 30000;  T.tick();        seen.push(c.querySelector('.ebf-deal').textContent);
      console.log(JSON.stringify(seen));
    """)
    assert got[0] != "Limited time deal - ends in 11 days", \
        "the badge was never corrected from its stale text: %s" % got
    assert len(set(got)) == 3, \
        "the badge did not change as time passed: %s" % got
    assert "second" in got[-1] or "minute" in got[-1], got


def test_it_goes_off_on_time_and_the_card_goes_with_it():
    """Deal over, and nothing left on the card to prove it was a deal."""
    got = _run("""
      const c = addCard({ id: 'B02', badge: 'Limited time deal',
                          ends: new Date(Date.now() + 10000).toISOString(),
                          off: 0, price: 20, text: 'ends in 10 seconds' });
      T.tick();
      const before = { badge: !!c.querySelector('.ebf-deal'), inPage: CARDS.includes(c) };
      NOW += 11000;
      T.tick();
      console.log(JSON.stringify({
        before: before,
        badge_after: !!c.querySelector('.ebf-deal'),
        card_after: CARDS.includes(c),
        attrs_cleared: c.getAttribute('data-deal-ends') === null
      }));
    """)
    assert got["before"]["badge"] and got["before"]["inPage"]
    assert not got["badge_after"], "the badge survived its own deadline"
    assert got["attrs_cleared"], "the end time was left on the card"
    assert not got["card_after"], \
        "the card stayed after the deal ended and it was not still a deal"


def test_a_product_that_is_still_a_deal_keeps_its_card():
    """A finished countdown proves the countdown finished, nothing more.

    deal-swap.js: "a stale card costs one shopper one wasted click. An empty
    shelf costs the shop its credibility." Same instinct -- the badge goes,
    the card only goes if the price agrees.
    """
    got = _run("""
      const c = addCard({ id: 'B03', badge: 'Limited time deal',
                          ends: new Date(Date.now() - 1000).toISOString(),
                          off: 45, price: 30, text: 'ends in 1 minute' });
      T.tick();
      console.log(JSON.stringify({
        badge: !!c.querySelector('.ebf-deal'),
        card_kept: CARDS.includes(c)
      }));
    """)
    assert not got["badge"], "the expired badge was kept"
    assert got["card_kept"], \
        "a product still 45% off was removed because its countdown ended"


def test_a_card_with_no_end_time_is_left_alone():
    got = _run("""
      const c = addCard({ id: 'B04', badge: 'Deal', off: 30, text: 'Deal' });
      T.tick();
      console.log(JSON.stringify({ kept: CARDS.includes(c),
                                   badge: !!c.querySelector('.ebf-deal') }));
    """)
    assert got["kept"] and got["badge"], \
        "a card without a countdown was touched: %s" % got


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("  deal timer: counts down, goes off on time, takes the card only "
          "when the price agrees")
