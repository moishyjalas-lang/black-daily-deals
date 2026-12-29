/* Amazon deals, fetched live, never stored.
 *
 * The Associates Program Operating Agreement, clause 2(h), is the whole
 * reason this file exists instead of a build step:
 *
 *   "You will not store or cache Product Advertising Content consisting of
 *    an image, but you may store a link to [one] for up to 24 hours. You
 *    may store other Product Advertising Content ... for caching purposes
 *    for up to 24 hours ... you may store individual Amazon Standard
 *    Identification Numbers (ASINs) for an indefinite period."
 *
 * So the repository holds ASINs and our own shelf decisions, and nothing
 * else. Titles, prices and image links live in Supabase, refreshed by the
 * price engine inside the 24-hour window, and the page reads them at the
 * moment a shopper looks. Baking them into the HTML would put Amazon's
 * content in a public git repository permanently, which is the breach that
 * had to be undone on 20 Dec.
 *
 * The page reads live_prices_fresh and never live_prices. The view carries
 * `expires_at > now()`, so a row that has aged past its window simply
 * stops being served rather than quietly going stale on the page. The anon
 * role's access to the underlying table was revoked so that this cannot be
 * got around by accident.
 */
(function () {
  'use strict';

  var API = 'https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1/live_prices_fresh';
  var KEY = 'sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j';  // read-only, public by design
  var BATCH = 120;    // keeps each request URL well inside any gateway limit
  // MJ, 20 Dec: "why on the whole Amazon there's only 36 deals?" That was my
  // cap, set when there were 979 ASINs in one department. There are 6,263
  // across all 33 now, so the page shows what the department actually has.
  //
  // 29 Dec, and MJ on the per-shelf cap: "let's say computers today, there's
  // 1,000 deals. Why should we only take 40?" That cap came off, shelves grew
  // -- pets/dog now holds 607, christmas 565 -- and this number became the
  // LAST thing hiding deals: 1,721 of them across 17 shelves.
  //
  // So it is no longer a cap. It is the size of the FIRST page, and the rest
  // is one tap away.
  //
  // Why not just render all 607: every card is a DOM node with an image, and
  // a shopper on a phone would wait through hundreds of them before seeing
  // the first. The rows are sorted best-first, so the top 240 are the ones
  // worth showing at once; the rest appear instantly when asked for, because
  // they are already in memory by then.
  var PAGE = 240;

  var grid = document.getElementById('deals');
  if (!grid) return;
  var dept = document.body.getAttribute('data-dept');
  if (!dept) return;
  // A shelf page carries data-sub as well, so it shows only its own shelf
  // rather than the whole department's Amazon deals.
  var sub = document.body.getAttribute('data-sub') || null;

  function money(n) {
    return '$' + Number(n).toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  }

  /* THE 15% FLOOR -- the same rule scripts/offer_rules.py applies to every
     feed store, now applied to Amazon too.

     MJ, 22 Dec: "I want live deals not expired deals." The view behind this
     page already drops expired rows (status = 'ok' AND expires_at > now()),
     so nothing stale was reaching the page. What WAS reaching it was worse,
     because it looked fine: 2,772 Amazon items in stock at under 15% off,
     and 916 more with no was-price at all, rendered as deals on a deals
     site. A full price is not a deal, and a saving we cannot prove is the
     "fictitious former price" the FTC prohibits outright.

     The prices decide, never the merchant's own `discount` field. That field
     is a claim; price and original_price are the fact, and the fact is what
     the shopper sees on the card. Six feed rows passed the floor on a stated
     "15" while their prices worked out to 14.5%, which is why that order
     matters.

     A missing was-price returns null, not 0: silence and zero are different.
     Null means we cannot say what this once cost, so we cannot call it a
     saving, so it is not shown here. */
  var MIN_DISCOUNT = 15;

  function discountOf(row) {
    var p = Number(row.price), o = Number(row.original_price);
    if (!p || !o || o <= 0 || o <= p) return null;   // no provable was-price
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

  function isDeal(row) {
    if (row.in_stock !== true) return false;
    if (hasEnded(row)) return false;
    var d = discountOf(row);
    return d !== null && d >= MIN_DISCOUNT;
  }

  function card(row) {
    var p = Number(row.price), o = Number(row.original_price);
    var off = (p && o && o > p) ? Math.round((o - p) / o * 100) : -1;
    var a = document.createElement('a');
    a.className = 'card';
    a.setAttribute('data-off', String(off));
    // The side Filters rail reads these. Without them an Amazon-fed shelf --
    // Watering had 58 cards and no static ones at all -- offered no filters,
    // because every option is built from the cards actually on the page.
    if (p) a.setAttribute('data-price', p.toFixed(2));
    a.setAttribute('data-store', 'Amazon');
    a.setAttribute('data-amazon', '1');
    a.href = row.affiliate_url || ('https://www.amazon.com/dp/' + row.external_id);
    a.target = '_blank';
    a.rel = 'sponsored nofollow noopener';

    /* MJ's EBF card, same structure as EBF.dealCard so there is ONE
       look site-wide. Nothing sits on the product photo: the heart
       and the bell live on their own strip underneath, and the
       discount tag rides the store line. css/ebf-card.css styles
       both .deal-card and a.card from one place.

       data-id is what js/ebf-card.js reads to know which deal a
       heart belongs to, so it has to be on the card itself. */
    a.setAttribute('data-id', row.external_id || '');
    /* when this price was read, for the "checked X ago" line and for
       Amazon clause 2(i) */
    /* live_prices_fresh calls it fetched_at -- that is the moment the
       price was actually read from Amazon, which is exactly what
       clause 2(i) asks us to show. */
    if (row.fetched_at) a.setAttribute('data-verified', row.fetched_at);
    /* Job 3, 22 Dec: Amazon's own dealDetails. The badge is Amazon's
       wording, not ours, and the end time is when AMAZON says the deal
       stops -- which is a different thing from when our cache turns
       over. js/ebf-card.js turns these into the strip under the photo. */
    if (row.deal_badge) a.setAttribute('data-deal-badge', row.deal_badge);
    if (row.deal_ends) a.setAttribute('data-deal-ends', row.deal_ends);

    var gems = '<i class="ebf-gem tl"></i><i class="ebf-gem tr"></i>' +
               '<i class="ebf-gem bl"></i><i class="ebf-gem br"></i>';

    var shot = '';
    if (row.image_url) {
      shot = '<div class="shot"><img src="' + row.image_url + '" alt="" loading="lazy"' +
             ' onerror="this.closest(\'.card\').style.display=\'none\'"></div>';
    }

    var strip =
      '<div class="ebf-strip"><span class="ebf-sp"></span>' +
        '<button type="button" class="wish-btn" aria-label="Save this deal" title="Save this deal">' +
          '<img src="/assets/design/card/icon-heart.png" alt="" width="25" height="22" loading="lazy" decoding="async"></button>' +
        '<button type="button" class="ebf-alert" aria-label="Alert me when the price drops" title="Alert me when the price drops">' +
          '<img src="/assets/design/card/icon-bell.png" alt="" width="17" height="27" loading="lazy" decoding="async"></button>' +
      '</div>';

    a.innerHTML = shot + strip +
      '<div class="info">' +
        '<div class="name"></div>' +
        '<div class="store"><span class="ebf-store-name">Amazon</span>' +
          (off >= 0 ? '<span class="off">' + off + '% off</span>' : '') +
        '</div>' +
      '</div>' +
      '<div class="price"><span class="now">' + (p ? money(p) : '') + '</span>' +
        (off >= 0 ? '<span class="was">' + money(o) + '</span>' : '') +
      '</div>' + gems;
    // the title is set as text, never as markup: it is somebody else's string
    a.querySelector('.name').textContent = row.title || row.external_id;
    if (!shot) a.classList.add('noshot');
    return a;
  }

  function stamp(when) {
    /* Clause 2(i) asks for the time the price was read whenever content is
       refreshed less often than hourly. Ours has a 23-hour window, so the
       shopper is always told when we last looked. */
    var p = document.createElement('p');
    p.className = 'amz-stamp';
    var d = new Date(when);
    p.textContent = 'Amazon prices checked ' +
      d.toLocaleString(undefined, { hour: 'numeric', minute: '2-digit',
                                    day: 'numeric', month: 'long' }) +
      '. Prices and availability are accurate as of that time and may change.';
    return p;
  }

  function get(url) {
    return fetch(url, { headers: { apikey: KEY, accept: 'application/json' } })
      .then(function (r) { return r.ok ? r.json() : []; })
      .catch(function () { return []; });
  }

  fetch('/data/amazon-asins.json')
    .then(function (r) { return r.ok ? r.json() : null; })
    .then(function (doc) {
      if (!doc || !doc.asins) return;
      var mine = doc.asins.filter(function (x) {
        return x.category === dept && (!sub || x.subcategory === sub);
      });
      if (!mine.length) return;

      /* Every ASIN in the department gets asked about.
       *
       * It used to be `mine.slice(0, 600)`, and that quietly lost the best
       * deals: amazon-asins.json carries only asin/category/subcategory, so
       * the page cannot tell a 70%-off item from a 15%-off one until the
       * server answers. Cutting first therefore cut by FILE ORDER, and the
       * sort by discount below ran on whatever survived. A department's best
       * deal sat outside the first 600 whenever file order put it there --
       * 14,617 ASINs across 21 of 33 departments were never asked about at
       * all (electronics alone: 2,727 ASINs, 600 asked).
       *
       * The narrowing is the server's job, not a slice's: the query filters
       * in_stock and original_price, then isDeal() applies the percentage,
       * then the sort ranks what came back and MAX renders the top of it.
       * Those 240 are now genuinely the department's 240 best.
       *
       * The ceiling is a runaway guard, not a budget. It is sized off the
       * real catalogue so it does not bite: the largest department holds
       * 2,727 ASINs, which is 23 requests of BATCH. If a department ever
       * grows past it the console says so rather than silently trimming,
       * because silent trimming is the bug this comment exists to explain.
       */
      var REQUEST_CEILING = 40;
      var room = REQUEST_CEILING * BATCH;
      if (mine.length > room) {
        console.warn('[amazon-live] ' + dept + ' holds ' + mine.length +
          ' ASINs, above the ' + room + ' this page will ask about. ' +
          'Raise REQUEST_CEILING in js/amazon-live.js.');
      }
      var ids = mine.slice(0, room).map(function (x) { return x.asin; });

      var jobs = [];
      for (var i = 0; i < ids.length; i += BATCH) {
        jobs.push(get(API +
          '?select=external_id,title,price,original_price,in_stock,image_url,affiliate_url,fetched_at,deal_badge,deal_ends' +
          '&store=eq.Amazon&in_stock=is.true' +
          '&original_price=not.is.null' +
          '&external_id=in.(' + ids.slice(i, i + BATCH).join(',') + ')'));
      }
      return Promise.all(jobs).then(function (chunks) {
        // isDeal does the last word: PostgREST can filter on a column but not
        // on (original_price - price) / original_price, so the percentage is
        // settled here. in_stock is selected so the check can see it rather
        // than trusting that the query filter was not edited away later.
        var rows = [].concat.apply([], chunks).filter(isDeal);
        if (!rows.length) return;

        rows.sort(function (a, b) {
          var da = (a.original_price > a.price)
            ? (a.original_price - a.price) / a.original_price : 0;
          var db = (b.original_price > b.price)
            ? (b.original_price - b.price) / b.original_price : 0;
          return db - da;
        });

        /* Best-first still, but which of the equally good deals leads
           changes with the hour. Bands never cross, so nothing worse is
           ever promoted above something better. */
        if (window.EBFRotate) {
          rows = window.EBFRotate.byHour(rows, {
            discountOf: function (r) {
              return (r.original_price > r.price)
                ? Math.round((r.original_price - r.price) / r.original_price * 100)
                : null;
            }
          });
        }

        var newest = rows.reduce(function (t, r) {
          var v = Date.parse(r.fetched_at || '') || 0;
          return v > t ? v : t;
        }, 0);

        var frag = document.createDocumentFragment();
        rows.slice(0, PAGE).forEach(function (r) { frag.appendChild(card(r)); });
        grid.appendChild(frag);
        // What did not fit on the first page. Already fetched, waiting.
        var waiting = rows.slice(PAGE);

        /* MJ, 20 Dec: "I see Geekbuying, Geekbuying, Geekbuying. I don't see
           nothing from Amazon." He was right -- these arrive after the page
           is built, so they all landed in a block at the very bottom, under
           every store deal. Appending is not mixing. The whole grid is
           re-ordered by discount once they are in, so Amazon sits wherever
           its deal earns, next to everyone else. */
        /* Job 4, 22 Dec: this used to sort on data-off alone, and that is
           the ordering MJ called out -- a 70%-off $4 phone case above a
           35%-off $600 television. EBFScore ranks on percent off AND
           dollars saved, so the television wins its own shelf. The same
           function already ordered the static cards at DOMContentLoaded;
           this re-runs it now that Amazon's are in, so both kinds are
           ranked by one rule rather than appended under the rest. */
        if (window.EBFScore) {
          window.EBFScore.sortGrid(grid);
        } else {
          // deal-score.js missing: keep the old ordering rather than
          // leaving the shelf in fetch order, which is no order at all.
          var all = [].slice.call(grid.children).filter(function (el) {
            return el.classList && el.classList.contains('card');
          });
          all.sort(function (x, y) {
            return parseInt(y.getAttribute('data-off') || '-1', 10) -
                   parseInt(x.getAttribute('data-off') || '-1', 10);
          });
          var order = document.createDocumentFragment();
          all.forEach(function (el) { order.appendChild(el); });
          grid.appendChild(order);
        }

        /* "Show the rest" -- the deals past the first page.

           Added 29 Dec. The shelf cap came off that morning and shelves grew
           well past this page size: pets/dog 607, seasonal/christmas 565,
           health/back 409. 1,721 real deals across 17 shelves had nowhere to
           appear. MJ: "it shouldn't be a max... any good deal should be in
           there."

           It goes in AFTER the sort on purpose. The first page has to be the
           240 best deals on the shelf, not the first 240 that happened to
           come back, and the sort is what makes that true.

           No button when nothing is waiting, which is 412 of the 429
           shelves. */
        if (waiting.length) {
          var more = document.createElement('button');
          more.type = 'button';
          more.className = 'ebf-more';
          more.textContent = 'Show ' + waiting.length + ' more deal'
                           + (waiting.length === 1 ? '' : 's');
          more.style.cssText = 'display:block;margin:28px auto 8px;padding:'
            + '13px 30px;background:transparent;color:#f4d699;border:1px solid '
            + 'rgba(244,214,153,.42);border-radius:999px;font-size:15px;'
            + 'font-weight:600;cursor:pointer;';
          more.addEventListener('click', function () {
            more.disabled = true;
            more.textContent = 'Loading…';
            // Already in memory, so this is a render and not a fetch.
            var rest = document.createDocumentFragment();
            waiting.forEach(function (r) { rest.appendChild(card(r)); });
            grid.appendChild(rest);
            if (window.EBFScore) window.EBFScore.sortGrid(grid);
            more.remove();
          });
          grid.parentNode.insertBefore(more, grid.nextSibling);
        }
        if (newest) grid.parentNode.insertBefore(stamp(newest), grid.nextSibling);

        // The pin bar filtered the cards that were on the page when it ran.
        // Tell it to look again now that Amazon's have arrived, or the first
        // tap would hide every new card as if it had no discount.
        document.dispatchEvent(new CustomEvent('ebf:cards-added'));
      });
    });
})();
