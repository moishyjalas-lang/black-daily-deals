/* Stock for a subcategory shelf, from Amazon, loaded live.
 * ---------------------------------------------------------------------------
 * The sibling of js/type-amazon.js. Same gap, same rules, different shelf.
 *
 * THE GAP, measured 24 Dec 2026
 *
 * The site has 402 subcategory shelves. 79 had stock. 326 were empty, and the
 * hub builder will not let Google index a page with fewer than 25 items on it,
 * so most of MJ's shelves were pages nobody could find, holding nothing. They
 * were not empty because we have nothing: Amazon had 12,331 products in stock
 * at 15% off or better. Nothing joined the two halves.
 *
 * WHY THE DATA FILE HOLDS ONLY ASINS
 *
 * Amazon's Operating Agreement 2(h) allows a 24-hour cache of titles, prices
 * and images; ASINs indefinitely. This repository is the live website root, so
 * anything written into it is published and kept. scripts/build-amazon-subcats
 * .py reads titles, decides the shelf, and throws the titles away. Every word
 * and price a shopper reads here is fetched live, in their browser, now.
 *
 * WHAT IT WILL NOT DO
 *
 * It does not touch the pins, the subcategory strip, the card design or the
 * page's own stock. MJ, 24 Dec: "make sure you don't break the pins or change
 * the designs or anything. I like the way it is." This only fills a shelf that
 * would otherwise be empty, using the card component the site already has.
 *
 * If the feed is silent, slow or broken, the block removes itself and the page
 * is exactly what the builder wrote. A heading with nothing under it is worse
 * than no heading.
 */
(function () {
  'use strict';

  var FEED = '/data/amazon-subcats.json';
  var MIN_ITEMS = 6;      // fewer reads as a fault, not a shelf
  /* MJ asked for 50 -- and on 28 Dec he changed it: "I want 40 minimum till
     unlimited. Any good deal should be in there... let's say computers today,
     there's 1,000 deals. Why should we only take 40?"

     This was the LAST of three caps on the same thing, and the only one a
     shopper actually met on a shelf page. The other two came off first:
     TARGET_PER_SHELF in build-amazon-subcats.py, which grew the shelves from
     11,492 slots to 20,717, and MAX in amazon-live.js. Neither reached here,
     because this file slices the list BEFORE asking Supabase -- pets/dog sent
     50 of its 607 ASINs and the other 557 were never even looked up.

     PAGE is a first page now, not a ceiling; the rest is one tap away. */
  var PAGE = 240;
  var ASK_CEILING = 1200;  // runaway guard, not a budget: no shelf is near it

  function start() {
    var host = document.getElementById('subcat-amazon-body');
    if (!host) return;
    var key = (document.body.getAttribute('data-subcat') || '').trim();
    var band = host.closest('.subcat-amazon');
    function giveUp() { if (band) band.remove(); }

    if (!key) return giveUp();
    var feed = window.EBFAmazon;
    if (!feed || typeof feed.rowsByIds !== 'function') return giveUp();

    fetch(FEED, { cache: 'no-cache' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        var asins = data && data.shelves && data.shelves[key];
        if (!asins || asins.length < MIN_ITEMS) return giveUp();
        return feed.rowsByIds(asins.slice(0, ASK_CEILING)).then(function (rows) {
          /* in_stock can go false between the build and this request. A
             shopper must never be sent to a page that no longer sells it. */
          var live = (rows || []).filter(function (r) { return r.in_stock !== false; });
          /* Same shelf, different face each hour: rotation inside bands of
             near-equal discount, never across them. */
          if (window.EBFRotate) {
            live = window.EBFRotate.byHour(live, {
              discountOf: function (r) {
                return (r.original_price > r.price)
                  ? Math.round((r.original_price - r.price) / r.original_price * 100)
                  : null;
              }
            });
          }
          if (live.length < MIN_ITEMS) return giveUp();

          var grid = document.createElement('div');
          grid.className = 'deals-grid';
          live.slice(0, PAGE).forEach(function (r) {
            grid.appendChild(window.EBFCard.make(feed.toDeal(r)));
          });
          host.appendChild(grid);

          /* Everything past the first page, one tap away. No button when
             nothing is waiting, which is most shelves. */
          var waiting = live.slice(PAGE);
          if (waiting.length) {
            var more = document.createElement('button');
            more.type = 'button';
            more.className = 'ebf-more';
            more.textContent = 'Show ' + waiting.length + ' more deal'
                             + (waiting.length === 1 ? '' : 's');
            more.style.cssText = 'display:block;margin:26px auto 6px;padding:'
              + '13px 30px;background:transparent;color:#f4d699;border:1px '
              + 'solid rgba(244,214,153,.42);border-radius:999px;'
              + 'font-size:15px;font-weight:600;cursor:pointer;';
            more.addEventListener('click', function () {
              more.disabled = true;
              waiting.forEach(function (r) {
                grid.appendChild(window.EBFCard.make(feed.toDeal(r)));
              });
              if (window.EBFCard && typeof window.EBFCard.upgrade === 'function') {
                try { window.EBFCard.upgrade(host); } catch (e) {}
              }
              more.remove();
            });
            host.appendChild(more);
          }
          if (band) band.hidden = false;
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
