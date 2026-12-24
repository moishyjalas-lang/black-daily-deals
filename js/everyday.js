/* The everyday-items band -- the boring things people actually buy.
 * ---------------------------------------------------------------------------
 * MJ, 23 Dec: "there should be like a section where people need everyday
 * items like toilet paper, paper towels, like umbrellas, these type of
 * styles."
 *
 * And again on 24 Dec, after the first version: "when I said useful items ...
 * I said earpods, I didn't only mean earbuds. I meant like toilet paper,
 * tissues and all these type of stuff."
 *
 * The first version asked a department-shaped question -- give me the best
 * deals on the home, appliances and everyday SHELVES -- and got back earbuds,
 * trash bags and chargers. Earbuds are a gadget. The band he asked for is the
 * weekly shop.
 *
 * WHERE THE LIST COMES FROM NOW
 *
 * scripts/build-everyday-items.py searches every Amazon row by staple NAME,
 * on word boundaries, and writes data/everyday-items.json. That search cannot
 * happen here: EBFAmazon.load() returns the best 600 rows by discount, and
 * there are 14 toilet-paper products in 20,282 -- they are never in the best
 * 600 of anything. Doing it in the browser would mean shipping the whole
 * table to every visitor.
 *
 * WHAT IS IN THAT FILE: ASINS AND NOTHING ELSE
 *
 * Amazon's Operating Agreement 2(h) allows a 24-hour cache of titles, prices
 * and images; ASINs may be kept indefinitely. This repository is the live
 * website root, so a file written there is published and kept. Every title
 * and price you see in this band is fetched live, here, when the page opens.
 *
 * A group with fewer than MIN_ITEMS live products is not shown. A band with
 * two lonely cards in it looks broken rather than curated, and on 24 Dec that
 * silently hid Tissues (0 products), Laundry detergent (3), Dish soap (1) --
 * which is the right outcome: we do not pretend to sell what we do not have.
 */
(function () {
  'use strict';

  var FEED = '/data/everyday-items.json';
  var MIN_ITEMS = 4;      // below this a group is hidden entirely

  function get(url) {
    return fetch(url, { cache: 'no-cache' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; });
  }

  function card(row) {
    /* One card builder for the whole site -- see EBFCard.make in
       js/ebf-card.js. This file used to keep its own copy. */
    return window.EBFCard.make(row);
  }

  function render(host, groups) {
    var shown = 0;
    groups.forEach(function (g) {
      if (!g.rows || g.rows.length < MIN_ITEMS) return;    // never a thin shelf
      shown++;
      var sec = document.createElement('section');
      sec.className = 'ebf-everyday-cat';
      var h = document.createElement('h3');
      h.className = 'ebf-everyday-head';
      h.textContent = g.label;
      sec.appendChild(h);
      var grid = document.createElement('div');
      grid.className = 'deals-grid';
      g.rows.forEach(function (row) { grid.appendChild(card(row)); });
      sec.appendChild(grid);
      host.appendChild(sec);
    });

    var band = host.closest('.ebf-everyday');
    if (!shown) {
      if (band) band.remove();         // never leave an empty heading behind
      return;
    }
    if (band) band.hidden = false;

    /* Let the shared card script finish these exactly like any other card --
       store badge, gem, coupon pill, stale-price guard. Calling a name that
       does not exist would leave them half-built, which is the class of bug
       that produced the blue prices on 23 Dec. */
    if (window.EBFCard && typeof window.EBFCard.upgrade === 'function') {
      try { window.EBFCard.upgrade(host); } catch (e) {}
    }
  }

  function start() {
    var host = document.getElementById('ebf-everyday-body');
    if (!host) return;

    var feed = window.EBFAmazon;
    if (!feed || typeof feed.rowsByIds !== 'function') {
      var b0 = host.closest('.ebf-everyday');
      if (b0) b0.remove();
      return;
    }

    get(FEED).then(function (data) {
      var groups = (data && data.groups) || [];
      if (!groups.length) {
        var b1 = host.closest('.ebf-everyday');
        if (b1) b1.remove();
        return;
      }

      /* One request for every ASIN in the band, then split the answer back
         into its groups. Asking per group would be twenty round trips for
         the same rows. */
      var all = [];
      groups.forEach(function (g) {
        (g.asins || []).forEach(function (a) { if (all.indexOf(a) === -1) all.push(a); });
      });

      return feed.rowsByIds(all).then(function (rows) {
        var by = {};
        (rows || []).forEach(function (r) { by[r.external_id] = r; });

        var filled = groups.map(function (g) {
          var live = [];
          (g.asins || []).forEach(function (a) {
            var r = by[a];
            if (r && r.in_stock !== false) live.push(feed.toDeal(r));
          });
          return { label: g.label, rows: live };
        });
        render(host, filled);
      });
    }).catch(function () {
      var band = document.querySelector('.ebf-everyday');
      if (band) band.remove();        // never leave an empty heading behind
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }
})();
