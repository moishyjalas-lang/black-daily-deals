/* More of this type, from Amazon, loaded live.
 * ---------------------------------------------------------------------------
 * THE GAP THIS CLOSES, measured 24 Dec 2026
 *
 * build-type-pages.py reads four pool files and Amazon is in none of them, so
 * not one of Amazon's 20,282 products could reach a /type/ page. 122 types had
 * nothing at all while the stock to fill them was already fetched, already
 * discounted, sitting in the database. The shelves were not empty because we
 * have nothing; they were empty because nothing joined the two halves.
 *
 * WHY THE DATA FILE HOLDS ONLY ASINS
 *
 * Amazon's Operating Agreement 2(h) allows a 24-hour cache of titles, prices
 * and images; ASINs indefinitely. This repository is the live website root, so
 * anything written into it is published and kept -- the breach undone on
 * 20 Dec. scripts/build-amazon-types.py therefore reads titles, decides the
 * type, and throws the titles away. Everything a shopper reads here is fetched
 * live, now, in their browser.
 *
 * That is also why Amazon cannot simply be added to POOLS: the builder writes
 * whatever title and price it is handed into static HTML.
 *
 * WHAT IT WILL NOT DO
 *
 * If the feed is silent, slow or broken, the block removes itself and the page
 * is exactly what the builder wrote. A heading with nothing under it is worse
 * than no heading -- the same rule the everyday-items band follows.
 */
(function () {
  'use strict';

  var FEED = '/data/amazon-types.json';
  var MIN_ITEMS = 3;     // fewer than this reads as a mistake, not a shelf
  /* 50, not 24. MJ, 24 Dec: "every subcategory gets the 50, it pulls in
     50 automatic, right?" The shelf band already took 50; this one was
     still on the old 24 and the two disagreed on the same question. */
  var MAX_ITEMS = 50;

  function start() {
    var host = document.getElementById('type-amazon-body');
    if (!host) return;
    var slug = (document.body.getAttribute('data-ptype') || '').trim();
    var band = host.closest('.type-amazon');
    function giveUp() { if (band) band.remove(); }

    if (!slug) return giveUp();
    var feed = window.EBFAmazon;
    if (!feed || typeof feed.rowsByIds !== 'function') return giveUp();

    fetch(FEED, { cache: 'no-cache' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        var asins = data && data.types && data.types[slug];
        if (!asins || asins.length < MIN_ITEMS) return giveUp();
        return feed.rowsByIds(asins.slice(0, MAX_ITEMS)).then(function (rows) {
          var live = (rows || []).filter(function (r) { return r.in_stock !== false; });
          if (live.length < MIN_ITEMS) return giveUp();

          var grid = document.createElement('div');
          grid.className = 'deals-grid';
          live.forEach(function (r) {
            grid.appendChild(window.EBFCard.make(feed.toDeal(r)));
          });
          host.appendChild(grid);
          if (band) band.hidden = false;

          /* The page was written before anyone knew whether Amazon would
             answer, so it says we have nothing from our own feeds. Now we
             know otherwise, correct it -- a page showing fifty live deals
             must not also be telling the shopper it has nothing. */
          var sf = document.getElementById('type-standfirst');
          if (sf) {
            sf.textContent = 'Live from Amazon, biggest discounts first. '
              + 'Prices and stock are checked the moment this page opens.';
          }
          if (window.EBFCard && typeof window.EBFCard.upgrade === 'function') {
            try { window.EBFCard.upgrade(host); } catch (e) {}
          }
        });
      })
      .catch(giveUp);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }
})();
