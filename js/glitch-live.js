/* Job 12 -- Amazon's live glitch prices.
 *
 * The Associates IP licence, clause 2(h): ASINs may be kept indefinitely,
 * prices and titles cached 24 hours at most, images never stored. This
 * repository is PUBLIC, so a committed Amazon price is permanent storage and
 * a breach. So these rows are read in the shopper's browser at the moment
 * they look, and nothing here is written back.
 *
 * 80% off and up, computed from the prices rather than read from a discount
 * field, exactly as js/amazon-live.js and scripts/offer_rules.py do it. A
 * merchant's stated discount is a claim; the two prices are the fact.
 *
 * Every card carries "Glitch price, may not last". Not conditional, not
 * collapsible, not shown only on hover: stores do cancel these orders, and a
 * shopper deserves to know before clicking rather than after.
 */
(function () {
  'use strict';

  var API = 'https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1/live_prices_fresh';
  var KEY = 'sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j';  // read-only
  var GLITCH_AT = 80;
  var MAX = 48;
  var WARNING = 'Glitch price, may not last';

  var grid = document.getElementById('deals');
  if (!grid) return;

  function money(n) {
    return '$' + Number(n).toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  }

  function offOf(row) {
    var p = Number(row.price), o = Number(row.original_price);
    if (!p || !o || o <= 0 || o <= p) return null;
    return (o - p) / o * 100;
  }

  /* Amazon gives some deals an end time, and our price can stay in its
     23-hour window long after it. Past that time the deal price is no longer
     a fact, so the row is not shown until the price engine reads it again.
     No end time, or one we cannot read, means we do not know: leave it. */
  function hasEnded(row) {
    var ends = Date.parse(row.deal_ends || '');
    return !isNaN(ends) && ends <= Date.now();
  }

  function card(row, off) {
    var a = document.createElement('a');
    a.className = 'card';
    a.setAttribute('data-off', String(Math.round(off)));
    a.setAttribute('data-price', Number(row.price).toFixed(2));
    a.setAttribute('data-store', 'Amazon');
    a.setAttribute('data-amazon', '1');
    a.href = row.affiliate_url ||
             ('https://www.amazon.com/dp/' + row.external_id);
    a.target = '_blank';
    a.rel = 'sponsored nofollow noopener';

    var shot = '';
    if (row.image_url) {
      shot = '<div class="shot"><img src="' + row.image_url + '" alt="" ' +
             'loading="lazy" decoding="async" ' +
             'onerror="this.closest(\'.card\').style.display=\'none\'">' +
             '<span class="off">' + Math.round(off) + '% off</span></div>';
    }

    a.innerHTML = shot +
      '<div class="meat">' +
        '<span class="name"></span>' +
        '<span class="meta">Amazon &middot; <b>' + money(row.price) +
          '</b><s>' + money(row.original_price) + '</s></span>' +
        '<span class="warn">' + WARNING + '</span>' +
      '</div>';
    // textContent, not innerHTML: the title is Amazon's text, not ours.
    a.querySelector('.name').textContent = row.title || row.external_id;
    return a;
  }

  fetch(API + '?select=external_id,title,price,original_price,in_stock,' +
        'image_url,affiliate_url,deal_ends&store=eq.Amazon&in_stock=is.true' +
        '&original_price=not.is.null&order=discount.desc.nullslast&limit=400', {
    headers: { apikey: KEY, accept: 'application/json' }
  })
    .then(function (r) { return r.ok ? r.json() : []; })
    .catch(function () { return []; })
    .then(function (rows) {
      var hits = [];
      for (var i = 0; i < rows.length; i++) {
        if (rows[i].in_stock !== true) continue;
        if (hasEnded(rows[i])) continue;
        var off = offOf(rows[i]);
        if (off === null || off < GLITCH_AT) continue;
        hits.push([rows[i], off]);
      }
      hits.sort(function (x, y) { return y[1] - x[1]; });
      /* hits are [row, percent] pairs, already worked out from the two
         prices rather than any stated discount. Rotate inside bands so the
         shelf reads differently each hour without a weaker glitch ever
         jumping above a stronger one. */
      if (window.EBFRotate) {
        hits = window.EBFRotate.byHour(hits, {
          discountOf: function (h) { return Math.round(h[1]); }
        });
      }

      if (!hits.length) {
        var p = document.createElement('p');
        p.className = 'empty';
        p.textContent = 'Nothing on Amazon is at ' + GLITCH_AT +
          '% off right now. This shelf fills itself the moment something is, ' +
          'so it is worth another look later.';
        grid.parentNode.insertBefore(p, grid);
        return;
      }

      var frag = document.createDocumentFragment();
      hits.slice(0, MAX).forEach(function (h) {
        frag.appendChild(card(h[0], h[1]));
      });
      grid.appendChild(frag);

      // Rank by the same score the rest of the site uses, so the strongest
      // glitch leads rather than whichever row the API returned first.
      if (window.EBFScore) window.EBFScore.sortGrid(grid);
    });
})();
