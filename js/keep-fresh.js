/* Keep an open page moving, without rebuilding the site.

   WHY THIS EXISTS

   MJ, 28 Dec: "I want everything should update. Everything has to update and
   be updated 100%... I wish it could refresh every hour so people will come
   just because they're bored to just see new stuff." And the next day, after
   looking: "why did you make the glitch deals and all these stuff, the frozen
   stuff, or don't update?"

   He was right, and the audit was plain. Every part of this site reads live
   data WHEN A PAGE OPENS -- shelf cards, deal badges, coupon chips, glitch
   prices. Not one of them ever looks again. A tab left open at breakfast is
   still showing breakfast's prices at dinner, and the only thing that ever
   changed a card was closing it and opening it afresh.

   So this is the piece that was missing: the same live reads, on a timer.

   WHAT IT REFRESHES

   - prices, was-prices and stock, from live_prices_fresh
   - Amazon's deal badge and its end time
   - clip coupons, re-read from the coupon file
   - and it drops a deal badge whose end time has passed since the page opened

   WHAT IT DOES NOT DO

   It does not rebuild the page, move anything, or change the design. It
   writes the same attributes the build writes and lets ebf-card.js redraw,
   so an hour-old tab ends up showing exactly what a fresh one would.

   It also does not run while nobody is looking. A background tab is paused
   until it is next brought forward, because reading Amazon's data for a tab
   nobody is watching spends the budget twice over: ours, and the reader's. */
(function () {
  'use strict';

  var EVERY = 60 * 60 * 1000;     // an hour, as MJ asked
  var BATCH = 120;                // matches amazon-live.js
  var CEILING = 8;                // batches per pass; 960 cards is plenty

  var timer = null;
  var dueWhileHidden = false;

  function asinsOnPage() {
    var out = {}, list = [];
    var cards = document.querySelectorAll('[data-id]');
    for (var i = 0; i < cards.length; i++) {
      var raw = cards[i].getAttribute('data-id') || '';
      var asin = raw.indexOf('amz-') === 0 ? raw.slice(4) : raw;
      if (!/^[A-Z0-9]{10}$/.test(asin)) continue;
      if (!out[asin]) { out[asin] = []; list.push(asin); }
      out[asin].push(cards[i]);
    }
    return { byAsin: out, list: list };
  }

  /* An ended deal must stop being advertised the moment it ends, not at the
     next page load. The card's own dealBadge() already refuses to draw one
     whose end time has passed, so clearing the attribute is enough. */
  function dropEnded() {
    var cards = document.querySelectorAll('[data-deal-ends]');
    for (var i = 0; i < cards.length; i++) {
      var ends = cards[i].getAttribute('data-deal-ends');
      if (ends && Date.parse(ends) <= Date.now()) {
        cards[i].removeAttribute('data-deal-ends');
        cards[i].removeAttribute('data-deal-badge');
      }
    }
  }

  function refreshPrices() {
    if (!window.EBFAmazon || typeof window.EBFAmazon.rowsByIds !== 'function') {
      return Promise.resolve(0);
    }
    var found = asinsOnPage();
    if (!found.list.length) return Promise.resolve(0);

    var chunks = [];
    for (var i = 0; i < found.list.length && chunks.length < CEILING; i += BATCH) {
      chunks.push(found.list.slice(i, i + BATCH));
    }

    return Promise.all(chunks.map(function (c) {
      // One failed chunk must not cost the others.
      return window.EBFAmazon.rowsByIds(c).catch(function () { return []; });
    })).then(function (lists) {
      var touched = 0;
      lists.forEach(function (rows) {
        (rows || []).forEach(function (row) {
          var cards = found.byAsin[row.external_id];
          if (!cards) return;
          cards.forEach(function (card) {
            if (row.price != null) card.setAttribute('data-price', row.price);
            if (row.original_price != null) {
              card.setAttribute('data-was', row.original_price);
            }
            if (row.discount != null) card.setAttribute('data-off', row.discount);
            if (row.in_stock === false) {
              card.setAttribute('data-stock', 'out');
            } else {
              card.removeAttribute('data-stock');
            }
            // A deal that ended is cleared, not left to linger.
            if (row.deal_ends && Date.parse(row.deal_ends) > Date.now()) {
              card.setAttribute('data-deal-ends', row.deal_ends);
              if (row.deal_badge) card.setAttribute('data-deal-badge', row.deal_badge);
            } else {
              card.removeAttribute('data-deal-ends');
              card.removeAttribute('data-deal-badge');
            }
            touched++;
          });
        });
        stampChecked(lists);
      });
      return touched;
    }).catch(function () { return 0; });
  }

  /* The page is built with "Prices checked 28 December 2026" printed into
     it, which stops being true the moment the next sweep lands -- on 29 Dec
     the data was five minutes old and the line still said yesterday. The
     rows just read carry fetched_at, so the line can say what is true. */
  function stampChecked(lists) {
    var el = document.querySelector('.updated');
    if (!el) return;
    var newest = 0;
    lists.forEach(function (rows) {
      (rows || []).forEach(function (row) {
        var at = row.fetched_at ? Date.parse(row.fetched_at) : 0;
        if (at > newest) newest = at;
      });
    });
    if (!newest) return;
    var mins = Math.round((Date.now() - newest) / 60000);
    var when = mins < 2    ? 'just now'
             : mins < 60   ? mins + ' minutes ago'
             : mins < 120  ? 'an hour ago'
             : mins < 1440 ? Math.round(mins / 60) + ' hours ago'
             : new Date(newest).toLocaleDateString(undefined,
                 { day: 'numeric', month: 'long', year: 'numeric' });
    el.textContent = 'Prices checked ' + when;
  }

  /* The coupon file is small and changes every couple of hours, so it is
     re-read whole rather than diffed. ebf-card.js reads it from its own
     cache, so this busts that cache by asking for it afresh. */
  function refreshCoupons() {
    /* ebf-card.js owns the coupon file -- what counts as a coupon, and when
       one is too old to show. Asking it to re-read keeps that in one place;
       fetching the file here as well would be a second opinion, and the two
       would drift. */
    if (window.EBFCard && typeof window.EBFCard.reloadCoupons === 'function') {
      try { window.EBFCard.reloadCoupons(); } catch (e) {}
    }
    return Promise.resolve(0);
  }

  function pass() {
    if (document.hidden) { dueWhileHidden = true; return; }
    dueWhileHidden = false;
    dropEnded();
    Promise.all([refreshPrices(), refreshCoupons()]).then(function () {
      if (window.EBFCard && typeof window.EBFCard.upgrade === 'function') {
        try { window.EBFCard.upgrade(document); } catch (e) {}
      }
      // Best deal first, the same rule the page was built with, so an
      // refreshed shelf is ordered like a fresh one.
      if (window.EBFScore && typeof window.EBFScore.sortGrid === 'function') {
        var grids = document.querySelectorAll('#deals, .deals-grid');
        for (var i = 0; i < grids.length; i++) {
          try { window.EBFScore.sortGrid(grids[i]); } catch (e) {}
        }
      }
    });
  }

  function start() {
    if (timer) return;
    timer = setInterval(pass, EVERY);
    // A tab brought back after being away catches up at once rather than
    // waiting out the rest of its hour.
    document.addEventListener('visibilitychange', function () {
      if (!document.hidden && dueWhileHidden) pass();
    });
  }

  /* js/deal-timer.js calls this the moment a countdown runs out. The
     card's price is then as old as the last pass, which may be most of
     an hour, and a card whose deal just ended is exactly the one worth
     asking about straight away rather than at the top of the next
     hour. Cheap: one batch, for the cards on this page. */
  function recheck() {
    return refreshPrices().catch(function () { return 0; });
  }

  /* Tell the price engine which Amazon cards a shopper actually had on
     screen (MJ, 1 Jan: the deals people click must be the fresh ones). Only
     product numbers go up -- nothing about the visitor. The database puts any
     of these last checked over an hour ago at the front of Amazon's queue
     (public.ebf_seen, engine_due_ids). Cards are collected as they scroll
     into view and sent in one small batch, at most every ten minutes. */
  var SEEN_API = 'https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1/rpc/ebf_seen';
  var SEEN_KEY = 'sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j';  // public by design
  var seenWaiting = {}, seenSent = {}, seenObserver = null;

  function asinOf(el) {
    var raw = el.getAttribute('data-id') || '';
    var asin = raw.indexOf('amz-') === 0 ? raw.slice(4) : raw;
    return /^[A-Z0-9]{10}$/.test(asin) ? asin : '';
  }

  function watchCards() {
    if (!('IntersectionObserver' in window)) return;
    if (!seenObserver) {
      seenObserver = new IntersectionObserver(function (entries) {
        entries.forEach(function (e) {
          if (!e.isIntersecting) return;
          var a = asinOf(e.target);
          if (a && !seenSent[a]) seenWaiting[a] = true;
          seenObserver.unobserve(e.target);
        });
      }, { threshold: 0.5 });
    }
    var cards = document.querySelectorAll('[data-id]:not([data-seen-watch])');
    for (var i = 0; i < cards.length; i++) {
      if (!asinOf(cards[i])) continue;
      cards[i].setAttribute('data-seen-watch', '');
      seenObserver.observe(cards[i]);
    }
  }

  function sendSeen() {
    if (document.hidden) return;
    watchCards();                 // cards drawn since the last look
    var ids = Object.keys(seenWaiting).slice(0, 200);
    if (!ids.length) return;
    ids.forEach(function (a) { delete seenWaiting[a]; seenSent[a] = true; });
    try {
      fetch(SEEN_API, {
        method: 'POST', keepalive: true,
        headers: { apikey: SEEN_KEY, 'content-type': 'application/json' },
        body: JSON.stringify({ p_ids: ids })
      }).catch(function () {});
    } catch (e) {}
  }

  function startSeen() {
    watchCards();
    setTimeout(watchCards, 3000);           // live cards arrive after the page
    setTimeout(sendSeen, 8000);             // what the first screen showed
    setTimeout(sendSeen, 45000);            // and the first scroll
    setInterval(sendSeen, 10 * 60 * 1000);  // and what came into view since
  }

  window.EBFKeepFresh = { pass: pass, recheck: recheck, EVERY: EVERY };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
    document.addEventListener('DOMContentLoaded', startSeen);
  } else {
    start();
    startSeen();
  }
}());
