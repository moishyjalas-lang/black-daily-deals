/* Stock for a subcategory shelf, from Amazon, read live from the database.
 * ---------------------------------------------------------------------------
 * The sibling of js/type-amazon.js. Same rules, different shelf.
 *
 * WHAT CHANGED, 31 Dec 2026
 *
 * This used to fetch data/amazon-subcats.json -- ASINs per shelf, rebuilt from
 * that day's discounts (14,901 slots) -- and look each one up. The list went
 * stale whenever prices moved and rebuilding it changed every shelf page.
 * Shelf membership is now a fact stored with each product
 * (catalog_items.shelves, scripts/stamp-product-types.py), and this asks
 * deals_live -- the one table every page reads -- for "Amazon deals on this
 * shelf, right now": in stock, 15% off or more, proven above 70%, price
 * fresh, deal not ended. The site's rules, applied in one place.
 *
 * Amazon's Operating Agreement: titles, prices and images are fetched live
 * here and never stored in the site; the time the prices were read is shown
 * under the cards (clause 2(i)).
 *
 * WHAT IT WILL NOT DO
 *
 * It does not touch the pins, the subcategory strip, the card design or the
 * page's own stock. MJ, 24 Dec: "make sure you don't break the pins or change
 * the designs or anything. I like the way it is."
 *
 * If the database is silent, slow or has too few deals, the block removes
 * itself and the page is exactly what the builder wrote.
 */
(function () {
  'use strict';

  var MIN_ITEMS = 6;      // fewer reads as a fault, not a shelf
  /* MJ, 28 Dec: "I want 40 minimum till unlimited. Any good deal should be in
     there." PAGE is a first page, not a ceiling; the rest is one tap away. */
  var PAGE = 240;
  var ASK_CEILING = 1200;  // runaway guard, not a budget: no shelf is near it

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
    var host = document.getElementById('subcat-amazon-body');
    if (!host) return;
    var key = (document.body.getAttribute('data-subcat') || '').trim();
    var band = host.closest('.subcat-amazon');
    function giveUp() { if (band) band.remove(); }
    if (!key || !/^[a-z0-9-]+\/[a-z0-9-]+$/.test(key)) return giveUp();

    var q = BASE + '?select=' + COLS + '&store=eq.Amazon&shelves=cs.' + encodeURIComponent('{"' + key + '"}') +
            '&order=pct_off.desc,saving.desc&limit=' + ASK_CEILING;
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
          if (seen[f]) return;
          seen[f] = 1; live.push(r);
        });
        if (live.length < MIN_ITEMS) return giveUp();

        var grid = document.createElement('div');
        grid.className = 'deals-grid';
        live.slice(0, PAGE).forEach(function (r) { grid.appendChild(window.EBFCard.live(r)); });
        host.appendChild(grid);

        /* Everything past the first page, one tap away. No button when nothing
           is waiting, which is most shelves. */
        var waiting = live.slice(PAGE);
        if (waiting.length) {
          var more = document.createElement('button');
          more.type = 'button';
          more.className = 'ebf-more';
          more.textContent = 'Show ' + waiting.length + ' more deal' + (waiting.length === 1 ? '' : 's');
          more.style.cssText = 'display:block;margin:26px auto 6px;padding:' +
            '13px 30px;background:transparent;color:#f4d699;border:1px ' +
            'solid rgba(244,214,153,.42);border-radius:999px;' +
            'font-size:15px;font-weight:600;cursor:pointer;';
          more.addEventListener('click', function () {
            more.disabled = true;
            waiting.forEach(function (r) { grid.appendChild(window.EBFCard.live(r)); });
            if (window.EBFCard.paint) { try { window.EBFCard.paint(host); } catch (e) {} }
            more.remove();
          });
          host.appendChild(more);
        }
        priceStamp(host, live);
        if (window.EBFCard.paint) { try { window.EBFCard.paint(host); } catch (e) {} }
        if (band) band.hidden = false;
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }
})();
