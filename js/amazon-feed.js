/* Amazon as a first-class store, everywhere on the site.
 *
 * MJ, night of 20 Dec: "Amazon is not in our system ... it's not mixing it
 * with the other products that oh, it's a good deal, it's a better deal, and
 * it's not popping up everywhere even. Amazon's not fully in the entire
 * system." He was right. js/amazon-live.js puts Amazon on the 241 category
 * and shelf pages and nowhere else, so search, Biggest Deals Right Now and
 * every other list on the site have never seen a single Amazon row.
 *
 * WHY THIS IS A FEED AND NOT A BUILD STEP
 *
 * The obvious fix is to write Amazon into data/catalog.json and let the
 * normal build pick it up. That is a breach of the Associates Program
 * Operating Agreement, clause 2(h): titles, prices and image links may be
 * cached for 24 hours at most, images may not be stored at all, and this
 * repository is PUBLIC, which makes any commit permanent storage. It is the
 * same breach that had to be undone earlier on 20 Dec. What the agreement
 * does allow us to keep indefinitely is ASINs -- and our own shelf decisions
 * are our own data -- so data/amazon-asins.json holds the ASIN plus the
 * category and subcategory we filed it under, and everything Amazon owns is
 * read at the moment a shopper looks at the page and never written down.
 *
 * So this module is the one place that turns live rows into deal objects
 * shaped like the rest of the catalogue. A page merges them into whatever
 * list it already renders, and from that point Amazon is sorted, banded,
 * filtered and counted exactly like Geekbuying or Rakuten -- which is what
 * MJ asked for -- without a single Amazon field being committed.
 *
 * Every other store we add later should arrive through its own feed in the
 * same shape, so the lists stay store-agnostic.
 */
(function (root) {
  'use strict';

  var API = 'https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1/live_prices_fresh';
  var KEY = 'sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j';  // read-only, public by design
  var BATCH = 120;   // keeps each request URL inside any gateway limit

  // live_prices_fresh carries `expires_at > now()`, so a row that has aged
  // past its 24-hour window stops being served rather than going stale on the
  // page. Reading the underlying table directly would defeat that, so don't.
  function get(url) {
    return fetch(url, { headers: { apikey: KEY, accept: 'application/json' } })
      .then(function (r) { return r.ok ? r.json() : []; })
      .catch(function () { return []; });
  }

  var asinsPromise = null;
  function asins() {
    if (!asinsPromise) {
      asinsPromise = fetch('/data/amazon-asins.json')
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (doc) { return (doc && doc.asins) || []; })
        .catch(function () { return []; });
    }
    return asinsPromise;
  }

  function pct(price, was) {
    return (was && price && was > price)
      ? Math.round((was - price) / was * 100) : 0;
  }

  /* Shaped to match a data/deals.json row, so a caller can concat and sort
     without special-casing Amazon. `store` is the real store name on purpose:
     the whole point is that nothing downstream treats it differently. */
  function toDeal(row, where) {
    var price = Number(row.price) || 0;
    var was = Number(row.original_price) || 0;
    // Trust the stored figure first: it is what the row was ranked by, and
    // it survives a missing was-price.
    var off = Number(row.discount);
    if (!isFinite(off) || off <= 0) off = pct(price, was);
    return {
      id: 'amz-' + row.external_id,
      asin: row.external_id,
      title: row.title || '',
      store: 'Amazon',
      price: price,
      original_price: was > price ? was : 0,
      discount: off,
      image: row.image_url || '',
      /* data/deals.json rows name their link affiliate_url, and EBF.dealCard
         reads that name. This row only carried `url`, so on search.html every
         live Amazon card linked to the literal address "undefined" (found by
         the daily self-check, 1 Jan). Both names now, same value. */
      affiliate_url: row.affiliate_url ||
           ('https://www.amazon.com/dp/' + row.external_id),
      url: row.affiliate_url ||
           ('https://www.amazon.com/dp/' + row.external_id),
      category: (where && where.category) || '',
      subcategory: (where && where.subcategory) || '',
      deal_badge: row.deal_badge || '',
      deal_ends: row.deal_ends || '',
      deal_access: row.deal_access || '',
      live: true           // a caller can tell this was never stored
    };
  }

  // `discount` is the database's own column and is the figure the rows are
  // ORDERED by. Leaving it out of the select and recomputing from
  // original_price made every row come back as 0% -- most Amazon rows carry
  // no was-price -- so the best deals on the site sorted to the bottom and
  // Shop All Deals showed no Amazon at all on the first page.
  /* deal_badge, deal_ends and deal_access are job 3, 22 Dec: Amazon's own
     dealDetails block. Probe run 51165932205 established that it carries a
     badge, a start time and an end time -- and that there is NO
     percent-claimed field anywhere in this API, whatever MJ was told. */
  var COLS = 'external_id,title,price,original_price,discount,in_stock,image_url,' +
             'affiliate_url,fetched_at,deal_badge,deal_ends,deal_access';

  /* THE 15% FLOOR -- identical to js/amazon-live.js and to the rule
     scripts/offer_rules.py applies to every feed store. Three copies of one
     number is two too many, but these two files are plain scripts loaded
     straight into the page with no module system between them, so the rule
     is repeated rather than imported. If the floor ever moves, it moves in
     three places: here, amazon-live.js, and offer_rules.py.

     The prices decide, never the merchant's `discount` field -- that field
     is a claim, the prices are the fact. A missing was-price returns null,
     not 0, and null is not a deal: we cannot call a saving what we cannot
     show. */
  var MIN_DISCOUNT = 15;

  function discountOf(row) {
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

  function isDeal(row) {
    if (row.in_stock !== true) return false;
    if (hasEnded(row)) return false;
    var d = discountOf(row);
    return d !== null && d >= MIN_DISCOUNT;
  }

  /* opts: {category, subcategory, query, limit}.

     Two routes on purpose.

     With no category, the caller wants the best Amazon deals ANYWHERE --
     search, Biggest Deals Right Now. Asking for a slice of our ASIN list
     and sorting what comes back would rank only the first few hundred
     ASINs, which are alphabetical by department: the first draft of this
     file did exactly that and Amazon's best deal in it was 60% off while
     the real best on the site is far higher. live_prices_fresh keeps its
     own `discount` column, so one request ordered by it returns the
     genuinely biggest, which is what the lists are for.

     With a category, the filter is our own shelf decision and lives in the
     repo rather than the database, so the ASINs have to be named. */
  function load(opts) {
    opts = opts || {};
    var limit = opts.limit || 600;

    return asins().then(function (all) {
      var where = {};
      all.forEach(function (x) { where[x.asin] = x; });

      if (!opts.category && !opts.subcategory) {
        // A search page wants Amazon rows that MATCH THE WORDS, not the
        // best-discounted rows on the site: asking for the top 900 by
        // discount and hoping a laptop is among them added exactly zero
        // results to a search for "laptop". Matching on the title server-
        // side costs the same one request.
        /* Every word has to appear, not the exact phrase.
           `title=ilike.*laptop bag*` only matches titles carrying those two
           words adjacent and in that order: measured live, it returned 2 rows
           where 27 products contain both words. "kitchen knife" found 2 of 8,
           "dog bed" 36 of 84. A shopper typing two words was losing most of
           the matches, and typing a third usually found nothing at all.

           So each word becomes its own ilike and they are ANDed. The value is
           double-quoted, because a word may contain a comma or a bracket and
           either would otherwise end the group and change the query; inner
           quotes and backslashes are escaped for the same reason. A single
           word takes the same path and behaves exactly as before. */
        var term = (opts.query || '').trim();
        var words = term.split(/\s+/).filter(Boolean).slice(0, 6);
        var match = '';
        if (words.length) {
          var conds = words.map(function (w) {
            var pat = '*' + w.replace(/\*/g, '') + '*';
            return 'title.ilike.' + encodeURIComponent(
              '"' + pat.replace(/\\/g, '\\\\').replace(/"/g, '\\"') + '"');
          });
          match = '&and=(' + conds.join(',') + ')';
        }
        // nullslast matters more than it looks. Postgres sorts NULLs FIRST
        // on a descending sort, and most Amazon rows carry no discount at
        // all, so a plain discount.desc returned 300 rows of nothing and the
        // 91%-off deals never came back. The post job hid this because its
        // discount=gte filter drops NULLs on the way past.
        return get(API + '?select=' + COLS +
                   '&store=eq.Amazon&in_stock=is.true' + match +
                   '&discount=not.is.null' +
                   '&order=discount.desc.nullslast&limit=' + limit)
          .then(function (rows) {
            return rows
              // Keep only ASINs we actually carry, so every row has the
              // category and shelf the rest of the site filters on, and only
              // rows that clear the floor on their own prices. The
              // discount=not.is.null filter above keeps the SORT honest; it
              // does not vouch for the number, so isDeal still checks.
              .filter(function (r) { return r.title && where[r.external_id] && isDeal(r); })
              .map(function (r) { return toDeal(r, where[r.external_id]); });
          });
      }

      var mine = all.filter(function (x) {
        if (opts.category && x.category !== opts.category) return false;
        if (opts.subcategory && x.subcategory !== opts.subcategory) return false;
        return true;
      });
      if (!mine.length) return [];

      /* Ask about every ASIN on the shelf, not the first `limit` of them.
         The comment at the top of load() records this same mistake being
         found and fixed for the no-category route; the category route kept
         it. `limit` reads as "how many deals I want" to every caller --
         index.html asks for 300, the department pages for 900 -- but it was
         being spent as "how many ASINs to ask about", and the ASIN file
         carries no prices, so the spend was in file order. Electronics holds
         2,727 ASINs; at 900 the best deal was a coin toss.

         So: ask wide, then rank, then cut to `limit` once the prices are in
         hand (below). The ceiling is only a runaway guard -- see the matching
         note in js/amazon-live.js. */
      var REQUEST_CEILING = 40;
      var room = REQUEST_CEILING * BATCH;
      if (mine.length > room) {
        console.warn('[amazon-feed] ' + (opts.category || opts.subcategory) +
          ' holds ' + mine.length + ' ASINs, above the ' + room +
          ' this call will ask about. Raise REQUEST_CEILING in js/amazon-feed.js.');
      }
      var ids = mine.slice(0, room).map(function (x) { return x.asin; });

      var jobs = [];
      for (var i = 0; i < ids.length; i += BATCH) {
        jobs.push(get(API + '?select=' + COLS +
          '&store=eq.Amazon&in_stock=is.true' +
          '&original_price=not.is.null' +
          '&external_id=in.(' + ids.slice(i, i + BATCH).join(',') + ')'));
      }
      return Promise.all(jobs).then(function (chunks) {
        var rows = [].concat.apply([], chunks)
          .filter(function (r) { return r.title && isDeal(r); });
        /* Rank before cutting. The no-category route gets its order from
           PostgREST (`order=discount.desc.nullslast`); this route cannot,
           because the shelf filter lives in our repo and not in the database,
           so the ranking happens here on the prices that came back. Same
           arithmetic as isDeal uses, on the prices rather than the store's
           own `discount` field, for the reason given at the top of the file. */
        rows.sort(function (a, b) {
          var da = (a.original_price > a.price)
            ? (a.original_price - a.price) / a.original_price : 0;
          var db = (b.original_price > b.price)
            ? (b.original_price - b.price) / b.original_price : 0;
          return db - da;
        });
        return rows
          .slice(0, limit)
          .map(function (r) { return toDeal(r, where[r.external_id]); });
      });
    }).catch(function () { return []; });
  }

  /* Current prices for ids we already know about.
     Job 11, 22 Dec: the saved page has to say whether a deal the shopper
     put on their list has moved, or ended. It knows what the card said at
     save time; this is the other half of that comparison.

     live_prices_fresh only serves rows inside their window, so an ASIN
     that comes back missing is genuinely not showable -- which is exactly
     what "this deal has ended" means. Reading the underlying table would
     defeat that, so it is not read.

     Returns a plain object: ASIN -> {price, in_stock}. */
  function byIds(ids) {
    var want = (ids || []).filter(Boolean).slice(0, 600);
    if (!want.length) return Promise.resolve({});
    var jobs = [];
    for (var i = 0; i < want.length; i += BATCH) {
      jobs.push(get(API + '?select=external_id,price,in_stock&store=eq.Amazon' +
        '&external_id=in.(' + want.slice(i, i + BATCH).join(',') + ')'));
    }
    return Promise.all(jobs).then(function (sets) {
      var out = {};
      sets.forEach(function (rows) {
        (rows || []).forEach(function (r) {
          out[r.external_id] = { price: r.price, in_stock: r.in_stock };
        });
      });
      return out;
    });
  }

  /* Full rows for a NAMED set of ASINs.
     ------------------------------------------------------------------
     byIds above answers "what does this cost now" and selects two columns
     for it. The /coupons/ page needs whole cards for eight particular
     products, and load() could not give them: load() returns the best 600
     by discount, and a product with a clip coupon is not necessarily in
     that 600. Rendering the page before shipping it showed the section
     simply empty, with no error anywhere.

     A deal past Amazon's own end time is left out here, so every shelf
     built on this call drops it without needing its own copy of the rule.

     This asks for exactly the ASINs wanted, with the same COLS every other
     card is built from. Nothing is cached: the caller is a page that holds
     ASINs only, because Amazon's terms allow a 24-hour cache of titles and
     prices and a file in this repository is published and kept. */
  function rowsByIds(ids) {
    var want = (ids || []).filter(Boolean).slice(0, 600);
    if (!want.length) return Promise.resolve([]);
    var jobs = [];
    for (var i = 0; i < want.length; i += BATCH) {
      jobs.push(get(API + '?select=' + COLS + '&store=eq.Amazon' +
        '&external_id=in.(' + want.slice(i, i + BATCH).join(',') + ')'));
    }
    return Promise.all(jobs).then(function (sets) {
      var out = [];
      sets.forEach(function (rows) { (rows || []).forEach(function (r) { if (!hasEnded(r)) out.push(r); }); });
      return out;
    });
  }

  root.EBFAmazon = { load: load, toDeal: toDeal, byIds: byIds, rowsByIds: rowsByIds };
})(window);
