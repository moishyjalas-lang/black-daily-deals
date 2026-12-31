/* More of this type, from Amazon, read live from the database.
 * ---------------------------------------------------------------------------
 * WHAT CHANGED, 31 Dec 2026
 *
 * This used to fetch data/amazon-types.json -- a committed list of ASINs per
 * type, rebuilt from that day's discounts -- and then look each ASIN up. The
 * list went stale the moment prices moved, and rebuilding it changed every
 * type page, so the pages were never current and never reproducible.
 *
 * Now each product's type is filed once, as a fact, in catalog_items
 * (scripts/stamp-product-types.py), and this asks deals_live -- the one table
 * every page reads -- for "Amazon deals of this type, right now". The site's
 * rules apply in that one place: in stock, 15% off or more, proven above 70%,
 * price fresh, deal not ended. Nothing about a deal is baked into the page.
 *
 * Amazon's Operating Agreement: titles, prices and images are fetched live
 * here and never stored in the site; the time the prices were read is shown
 * under the cards (clause 2(i)).
 *
 * WHAT IT WILL NOT DO
 *
 * If the database is silent, slow or has too few deals, the band removes
 * itself and the page is exactly what the builder wrote. A heading with
 * nothing under it is worse than no heading.
 */
(function () {
  'use strict';

  var MIN_ITEMS = 3;     // fewer than this reads as a mistake, not a shelf
  /* 50: MJ, 24 Dec -- "every subcategory gets the 50". */
  var MAX_ITEMS = 50;

  var cfg = window.EBF_SUPABASE || {};
  var BASE = (cfg.url || 'https://ncdmhmgkurfphdrjvhin.supabase.co') + '/rest/v1/deals_live';
  var KEY = cfg.publishableKey || 'sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j';
  var COLS = 'store,external_id,title,image_url,affiliate_url,price,original_price,pct_off,' +
             'fetched_at,deal_badge,deal_ends,coupon_label,family';

  function priceStamp(host, rows) {
    var oldest = null;
    rows.forEach(function (r) {
      if (r.fetched_at && (!oldest || r.fetched_at < oldest)) oldest = r.fetched_at;
    });
    if (!oldest) return;
    var p = document.createElement('p');
    p.className = 'amz-stamp';
    var d = new Date(oldest);
    p.textContent = 'Amazon prices checked ' +
      d.toLocaleString(undefined, { hour: 'numeric', minute: '2-digit', day: 'numeric', month: 'long' }) +
      '. Prices and availability are accurate as of that time and may change.';
    host.appendChild(p);
  }

  /* The card code (ebf-card.js) may load after this file: deferred scripts
     run in page order and that order differs between page types. Every
     deferred script has run by DOMContentLoaded, so wait for that if the card
     code is not here yet -- never give up on a race. */
  function whenCards(fn, fail) {
    if (window.EBFCard && window.EBFCard.live) return fn();
    var done = false;
    function go() {
      if (done) return; done = true;
      if (window.EBFCard && window.EBFCard.live) fn(); else fail();
    }
    document.addEventListener('DOMContentLoaded', go);
    window.addEventListener('load', go);
  }

  function start() {
    var host = document.getElementById('type-amazon-body');
    if (!host) return;
    var slug = (document.body.getAttribute('data-ptype') || '').trim();
    var band = host.closest('.type-amazon');
    function giveUp() { if (band) band.remove(); }
    if (!slug || !/^[a-z0-9-]+$/.test(slug)) return giveUp();

    var q = BASE + '?select=' + COLS + '&store=eq.Amazon&product_type=eq.' + encodeURIComponent(slug) +
            '&order=pct_off.desc,saving.desc&limit=' + (MAX_ITEMS * 2);
    fetch(q, { headers: { apikey: KEY, accept: 'application/json' } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (rows) {
        if (!rows) return giveUp();
        whenCards(function () { render(rows); }, giveUp);
      })
      .catch(giveUp);

    function render(rows) {
        /* one card per product family: sizes and colours of one item are one deal */
        var seen = {}, live = [];
        rows.forEach(function (r) {
          var f = r.family || r.external_id;
          if (seen[f] || live.length >= MAX_ITEMS) return;
          seen[f] = 1; live.push(r);
        });
        if (live.length < MIN_ITEMS) return giveUp();

        var grid = document.createElement('div');
        grid.className = 'deals-grid';
        live.forEach(function (r) { grid.appendChild(window.EBFCard.live(r)); });
        host.appendChild(grid);
        priceStamp(host, live);
        if (window.EBFCard.paint) { try { window.EBFCard.paint(host); } catch (e) {} }
        if (band) band.hidden = false;

        /* The page was written before anyone knew whether Amazon would answer,
           so it may say we have nothing from our own feeds. Now we know
           otherwise -- a page showing live deals must not also say it has none. */
        var sf = document.getElementById('type-standfirst');
        if (sf) {
          sf.textContent = 'Live from Amazon, biggest discounts first. ' +
            'Prices and stock are checked continuously and shown with the time they were read.';
        }
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }
})();
