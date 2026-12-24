/* Retire a card only on PROOF the deal died. Never on a glitch.
 * ---------------------------------------------------------------------------
 * MJ, 24 Dec 2026: "make sure that it just only goes [if] something glitch
 * happened ... don't go off the table, that would be very scary."
 *
 * He is right, and the asymmetry is the whole design. A stale card costs one
 * shopper one wasted click. An empty shelf costs the shop its credibility, and
 * it happens to EVERY shopper at once, silently, until someone notices. So
 * this file is built to fail in the direction of showing too much.
 *
 * THE RULE
 *
 *   A card is retired only when the live feed positively says the deal is
 *   over -- out of stock, or the price has climbed back up. Every other
 *   outcome, including every kind of not-knowing, keeps the card.
 *
 * Absence of evidence is never evidence of absence here. If the feed does not
 * mention a product, that means the feed did not mention it: maybe the product
 * is gone, maybe the request was truncated, maybe Supabase blinked. Those look
 * identical from here, and two of the three are reasons to do nothing.
 *
 * THE GLITCH GUARD
 *
 * Per-card caution is not enough, because the dangerous failure is the one
 * that hits every card at once. If the feed answers for almost nobody, or
 * answers that almost everything is dead, that is a broken feed and not three
 * hundred expired deals. safeToApply() refuses the whole batch in that case
 * and the page is left exactly as the builder wrote it.
 *
 * This mirrors scripts/check-store-floors.py, which already refuses a rebuild
 * when a store vanishes from the catalogue. Same reasoning, same instinct:
 * a sudden total loss is a bug until proven otherwise.
 *
 * WHAT IT DOES NOT DO
 *
 * Only Amazon rows can be checked this way, because only Amazon prices load
 * live in the browser. Cards from the other stores are left completely alone:
 * their freshness is a build-time question and guessing about them here would
 * be exactly the unfounded removal this file exists to prevent.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.EBFSwap = factory();
}(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  var LIMITS = {
    /* A price can drift a little between the build and the visit without the
       deal being over. Below this, say nothing. */
    priceTolerance: 0.05,
    /* Share of checked cards the feed must actually answer for before any
       answer is trusted. Under this, assume the feed failed. */
    minAnswerShare: 0.60,
    /* Share of answered cards that may be retired in one pass. At or above
       this, assume we are wrong rather than that the shop emptied. */
    maxRetireShare: 0.30,
    /* Never act on a handful: too small a sample to tell a dead deal from a
       flaky request. */
    minCards: 8
  };

  function num(v) {
    var n = Number(v);
    return (typeof v !== 'undefined' && v !== null && v !== '' && isFinite(n)) ? n : null;
  }

  /* 'keep' or 'retire' for ONE card. Everything unknown is 'keep'. */
  function verdict(card, live) {
    if (!card || !live) return 'keep';              // no answer: we know nothing

    /* Explicitly out of stock is the one unambiguous death. Note the test is
       === false, not falsy: a missing in_stock is not an out-of-stock. */
    if (live.in_stock === false) return 'retire';

    var was = num(card.price);
    var now = num(live.price);
    if (was === null || now === null) return 'keep';  // cannot compare
    if (was <= 0 || now <= 0) return 'keep';          // nonsense figures

    /* The price climbed back up, so the deal we advertised is over. */
    if (now > was * (1 + LIMITS.priceTolerance)) return 'retire';
    return 'keep';
  }

  /* May this whole batch of verdicts be acted on at all? */
  function safeToApply(counts) {
    if (!counts) return false;
    var checked = num(counts.checked), answered = num(counts.answered),
        retire = num(counts.retire);
    if (checked === null || answered === null || retire === null) return false;
    if (checked < LIMITS.minCards) return false;
    if (answered < 0 || retire < 0 || answered > checked) return false;
    /* more retirements than answers is incoherent; something is wrong */
    if (retire > answered) return false;
    if (answered / checked < LIMITS.minAnswerShare) return false;   // feed failed
    if (answered === 0) return false;
    if (retire / answered >= LIMITS.maxRetireShare) return false;   // mass extinction
    return true;
  }

  /* ------------------------------------------------------------------
     THE BROWSER HALF.
     ------------------------------------------------------------------
     Everything above is pure and tested. This part touches the page, and it
     is written so that every single way it can go wrong ends in "leave the
     page exactly as it was".

     On "swap" rather than "hide": a shelf already renders every product it
     has -- 340 on /deals/electronics/ with none held back -- so there is no
     reserve to promote. Hiding a retired card lets the grid close the gap,
     and at 340 cards nobody can tell the difference. Inventing a replacement
     from somewhere else would mean putting a deal on a shelf the builder did
     not choose for it, which is a new way to be wrong in exchange for
     nothing a shopper would notice.
     ------------------------------------------------------------------ */

  function isAmazon(el) {
    var store = (el.getAttribute('data-store') || '').toLowerCase();
    var id = el.getAttribute('data-id') || '';
    /* must look like an ASIN as well as claim to be Amazon: a card from
       another store must never be judged by Amazon's feed */
    return store === 'amazon' && /^(B0[A-Z0-9]{8}|[0-9]{9}[0-9X])$/.test(id);
  }

  function run(opts) {
    opts = opts || {};
    var d = opts.document || (typeof document !== 'undefined' ? document : null);
    var feed = opts.feed || (typeof window !== 'undefined' ? window.EBFAmazon : null);
    if (!d || !feed || typeof feed.byIds !== 'function') return;   // nothing to do

    var cards = [];
    try {
      var all = d.querySelectorAll('a.card[data-id], .deal-card[data-id]');
      for (var i = 0; i < all.length; i++) {
        if (isAmazon(all[i])) cards.push(all[i]);
      }
    } catch (e) { return; }
    if (cards.length < LIMITS.minCards) return;    // too few to judge

    var ids = cards.map(function (c) { return c.getAttribute('data-id'); });

    /* A slow feed must not leave the page half-judged, so the whole pass is
       abandoned if it has not answered in time. */
    var done = false;
    var timer = setTimeout(function () { done = true; }, opts.timeoutMs || 8000);

    feed.byIds(ids).then(function (live) {
      clearTimeout(timer);
      if (done) return;                            // too late; do nothing
      live = live || {};

      var answered = 0, doomed = [];
      for (var i = 0; i < cards.length; i++) {
        var row = live[ids[i]];
        if (!row) continue;                        // silence is not death
        answered++;
        var v = verdict({ id: ids[i], price: cards[i].getAttribute('data-price') }, row);
        if (v === 'retire') doomed.push(cards[i]);
      }

      var counts = { checked: cards.length, answered: answered, retire: doomed.length };
      if (!safeToApply(counts)) {
        /* Deliberately loud in the console and silent on the page. If this
           fires often it means the feed is unwell, and that is worth seeing
           without a single shopper noticing anything. */
        if (typeof console !== 'undefined' && console.info) {
          console.info('[EBF] deal check skipped, feed looks unwell', counts);
        }
        return;
      }

      for (var j = 0; j < doomed.length; j++) {
        doomed[j].setAttribute('data-ended', '1');
        doomed[j].style.display = 'none';
      }
      if (typeof console !== 'undefined' && console.info && doomed.length) {
        console.info('[EBF] retired ' + doomed.length + ' ended deal(s) of '
                     + answered + ' checked');
      }
    })['catch'](function () {
      clearTimeout(timer);
      /* A failed request is a failed request. The page keeps every card. */
    });
  }

  if (typeof document !== 'undefined' && typeof window !== 'undefined') {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', function () { run(); });
    } else {
      run();
    }
  }

  return { verdict: verdict, safeToApply: safeToApply, run: run, LIMITS: LIMITS };
}));
