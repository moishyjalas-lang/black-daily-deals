/* Put Amazon's deal badge and real end time onto cards that were built
   into the page.

   WHY THIS EXISTS

   MJ, 28 Dec: "Show the deal badge and the real end date on every card."
   And: "everything has to update and be updated 100%... nothing frozen."

   The shelf pages do this already, inside js/amazon-live.js, which sets
   data-deal-badge when it builds each card from the live feed. The home
   page never could, for a reason that is easy to miss: it does not load
   amazon-live.js at all. Its Amazon cards are written into the HTML at
   build time, and nothing afterwards touches them.

   Measured on the live home page, 29 Dec: 383 of its 452 cards are Amazon,
   and NOT ONE carried a deal badge -- while 4,321 Amazon deals were running
   in the database with real end times. The information existed, the design
   to show it existed, and the two never met on that page.

   WHAT IT DOES

   Finds cards whose data-id looks like amz-B00TXSHA1W, asks the same live
   view the shelf pages read, and sets the same two attributes ebf-card.js
   already knows how to draw. It renders nothing itself: the card's own
   dealBadge() does that, so the home page and a shelf page cannot drift
   apart in wording or style.

   A card whose deal has ended, or that has none, is left exactly as it was.
   Nothing is removed and nothing moves -- MJ's rule is that the design does
   not change, and this only fills in a line the design already has room
   for. */
(function () {
  'use strict';

  var BATCH = 120;        // same as amazon-live.js: keeps each URL short
  var CEILING = 8;        // batches; 960 cards is far past any real page

  function run() {
    if (!window.EBFAmazon || typeof window.EBFAmazon.rowsByIds !== 'function') {
      return;             // the feed is not on this page; nothing to do
    }

    // amz-B00TXSHA1W -> B00TXSHA1W, and remember which card to update.
    var byAsin = {};
    var asins = [];
    var cards = document.querySelectorAll('[data-id^="amz-"]');
    for (var i = 0; i < cards.length; i++) {
      var id = cards[i].getAttribute('data-id') || '';
      var asin = id.slice(4);
      if (!/^[A-Z0-9]{10}$/.test(asin)) continue;
      // Already carries its badge, or was looked up on an earlier pass.
      if (cards[i].getAttribute('data-deal-badge')) continue;
      if (seen[asin] && !byAsin[asin]) continue;
      // The same product can appear twice on a page, so keep a list.
      if (!byAsin[asin]) { byAsin[asin] = []; asins.push(asin); }
      byAsin[asin].push(cards[i]);
    }
    if (!asins.length) return;
    asins.forEach(function (a) { seen[a] = 1; });

    var chunks = [];
    for (var j = 0; j < asins.length && chunks.length < CEILING; j += BATCH) {
      chunks.push(asins.slice(j, j + BATCH));
    }

    Promise.all(chunks.map(function (c) {
      // A failed chunk must not take the others with it: a page with some
      // badges is better than a page with none.
      return window.EBFAmazon.rowsByIds(c).catch(function () { return []; });
    })).then(function (lists) {
      var touched = 0;
      lists.forEach(function (rows) {
        (rows || []).forEach(function (row) {
          if (!row || !row.deal_badge && !row.deal_ends) return;
          // An ended deal is not a deal. The view already drops expired
          // rows, but deal_ends is its own clock and can pass between the
          // last refresh and this page opening.
          if (row.deal_ends && Date.parse(row.deal_ends) <= Date.now()) return;
          var list = byAsin[row.external_id] || [];
          list.forEach(function (card) {
            if (row.deal_badge) {
              card.setAttribute('data-deal-badge', row.deal_badge);
            }
            if (row.deal_ends) {
              card.setAttribute('data-deal-ends', row.deal_ends);
            }
            touched++;
          });
        });
      });
      // ebf-card.js owns the drawing, so the wording and the styling are
      // the card's own and match every other page.
      if (touched && window.EBFCard && typeof window.EBFCard.upgrade === 'function') {
        try { window.EBFCard.upgrade(document); } catch (e) {}
      }
    }).catch(function () { /* badges are a bonus, never a blocker */ });
  }

  /* WHEN to run, which is the whole difference between working and not.

     The first version ran on DOMContentLoaded and set zero badges on a page
     where 84 cards had live deals. The cards were not there yet: this page
     writes its Amazon grid with JavaScript after that event, so the selector
     matched nothing and the script quietly finished with nothing to do --
     the most believable kind of failure, because every part of it worked.

     So it runs when there is something to run on, and again when more
     arrives. The observer also covers the cards the feed adds later, which
     is how a card that appears after the first pass still gets its badge.

     Both ends are bounded: it stops watching after two minutes, and never
     looks up the same ASIN twice. */
  var seen = {};          // ASINs already looked up, across every pass
  var pending = null;     // a coalescing timer, so a burst is one pass

  function sweep() {
    pending = null;
    run();
  }

  function nudge() {
    if (pending) return;
    pending = setTimeout(sweep, 250);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', nudge);
  } else {
    nudge();
  }
  window.addEventListener('load', nudge);

  if (window.MutationObserver) {
    var watcher = new MutationObserver(function (records) {
      for (var i = 0; i < records.length; i++) {
        if (records[i].addedNodes && records[i].addedNodes.length) {
          nudge();
          return;
        }
      }
    });
    try {
      watcher.observe(document.body, { childList: true, subtree: true });
      setTimeout(function () { watcher.disconnect(); }, 120000);
    } catch (e) { /* no observer: the two passes above still run */ }
  }
}());
