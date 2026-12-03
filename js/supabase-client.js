/* Everyday Black Friday — lightweight Supabase data loader.
 *
 * Reads deals from the Supabase database using the PUBLIC publishable key
 * (safe in the browser; the database's Row Level Security only allows reading
 * deals, never writing). Uses the plain REST endpoint so there is no external
 * library to load.
 *
 * SAFETY: if Supabase is ever unreachable or returns nothing, this falls back
 * to the static data/deals.json file, so the site can never go blank.
 */
(function () {
  window.EBF = window.EBF || {};
  var cfg = window.EBF_SUPABASE || {};


  /* A deal only reaches the page if it is genuinely showable.
   *
   * Three things disqualify a row, and all three were true of the sample
   * data that shipped before:
   *   - the link goes to an Amazon SEARCH rather than the product itself
   *   - the photo is hotlinked from Amazon's CDN, which the Associates
   *     terms only permit through the Product Advertising API
   *   - the prices are missing or not real numbers
   *
   * This runs on whatever the database returns, so a bad row can never
   * reach a shopper even if one gets added by mistake later.
   */
  function showable(d) {
    if (!d || !d.affiliate_url || !d.title) return false;
    if (/amazon\.[a-z.]+\/s\?/i.test(d.affiliate_url)) return false;
    if (/m\.media-amazon\.com/i.test(d.image || '')) return false;
    if (!isFinite(Number(d.price)) || Number(d.price) <= 0) return false;
    if (!isFinite(Number(d.original_price)) || Number(d.original_price) <= 0) return false;
    return true;
  }

  function normalize(rows) {
    // PostgREST returns numeric columns as strings and timestamps as full ISO.
    // Coerce to the shapes the page render code expects (numbers + short date).
    return rows.map(function (d) {
      return Object.assign({}, d, {
        price: Number(d.price),
        original_price: Number(d.original_price),
        discount: Number(d.discount),
        price_checked: (d.price_checked || '').slice(0, 10)
      });
    });
  }

  async function fallback() {
    var r = await fetch('/data/deals.json');
    var j = await r.json();
    return Array.isArray(j) ? j.filter(showable) : [];
  }

  /* The real catalogue: every product the importer pulled from CJ.
   *
   * WHY THIS EXISTS, AND WHY IT IS NOT loadDeals()
   * loadDeals() reads the hand-maintained Supabase `deals` table, which the
   * admin page in hq.html edits. Every row in it today is an Amazon product
   * with a hand-typed price and a photo hotlinked from Amazon's CDN, so
   * showable() correctly rejects all of them -- and the homepage's two
   * headline sections rendered completely empty as a result. A blank
   * "Biggest Deals Right Now" was the first thing a visitor saw.
   *
   * Meanwhile data/products.json holds ~971 real products that refresh every
   * six hours, every link CJ-tracked and every photo on the merchant's own
   * CDN. That is what the public pages should show.
   *
   * loadDeals() is left exactly as it was so the admin page keeps working.
   */
  /* Products that stay on the site but never appear on the homepage.
   *
   * This is NOT a content block -- for that, see BLOCK and UNFIT in
   * scripts/import-cj.py, which drop a product from the site entirely.
   * These products are perfectly fine on their department page, where a
   * shopper arrives already looking for that kind of thing. The homepage is
   * different: it is the first thing an affiliate manager sees when they
   * screen us for their programme, and a brand name that merely *reads*
   * badly at a glance can cost an approval. Judged on how it scans, not on
   * what it is.
   *
   * FCUK is French Connection UK, an ordinary fragrance brand. MJ's call,
   * 26 Nov: keep selling it, keep it out of the shop window.
   */
  var FRONT_PAGE_HIDE = [/\bfcuk\b/i];

  window.EBF.frontPageSafe = function (rows) {
    if (!Array.isArray(rows)) return [];
    return rows.filter(function (d) {
      var hay = ((d && d.title) || '') + ' ' + ((d && d.brand) || '');
      return !FRONT_PAGE_HIDE.some(function (re) { return re.test(hay); });
    });
  };

  var _catalog = null;
  window.EBF.loadCatalog = async function () {
    if (_catalog) return _catalog;
    try {
      // data/catalog.json is the master list: every feed network's importer
      // output, merged by scripts/build-catalog.py. One fetch, and a network
      // added later shows up here with no change to this file. When this
      // merged two named files by hand, Rakuten went live and five of the
      // seven readers were updated -- the price alerts were not.
      var rows = null;
      try {
        var rc = await fetch('/data/catalog.json');
        if (rc.ok) {
          var crows = await rc.json();
          if (Array.isArray(crows) && crows.length) rows = crows;
        }
      } catch (e1) { /* fall through to products.json below */ }
      if (!rows) {
        // Fallback, so a checkout or deploy without catalog.json still shows
        // products rather than an empty site.
        var r = await fetch('/data/products.json');
        if (!r.ok) throw new Error('products ' + r.status);
        rows = await r.json();
        if (!Array.isArray(rows)) throw new Error('bad shape');
      }
      // The same guard the deals table gets. A product that somehow arrived
      // with an Amazon photo or an Amazon search link must never reach a
      // shopper, whichever file it came from.
      _catalog = rows.filter(function (d) {
        if (!d || !d.affiliate_url || !d.title) return false;
        if (/amazon\.[a-z.]+\/s\?/i.test(d.affiliate_url)) return false;
        if (/m\.media-amazon\.com/i.test(d.image || '')) return false;
        return isFinite(Number(d.price)) && Number(d.price) > 0;
      });
      return _catalog;
    } catch (e) {
      return [];
    }
  };

  /* The homepage's view of the catalogue: everything loadCatalog returns,
   * minus anything that should not be in the shop window. */
  window.EBF.loadFrontCatalog = async function () {
    return window.EBF.frontPageSafe(await window.EBF.loadCatalog());
  };

  /* Only the products carrying a genuine was-price from the merchant.
   * Anything that claims a saving on the page has to come through here, so a
   * discount figure can never be invented from a product that has none. */
  window.EBF.loadMarkdowns = async function () {
    var all = await window.EBF.loadFrontCatalog();
    return all.filter(function (d) {
      var o = Number(d.original_price), p = Number(d.price);
      return isFinite(o) && o > p && (o - p) >= 1 &&
             Math.round((1 - p / o) * 100) >= 5;
    });
  };

  // Returns a Promise<Array<deal>> in the same shape as data/deals.json.
  window.EBF.loadDeals = async function () {
    try {
      if (!cfg.url || !cfg.publishableKey) throw new Error('no config');
      var url = cfg.url + '/rest/v1/deals?select=*&order=discount.desc';
      var r = await fetch(url, {
        headers: { apikey: cfg.publishableKey, Authorization: 'Bearer ' + cfg.publishableKey }
      });
      if (!r.ok) throw new Error('supabase ' + r.status);
      var rows = await r.json();
      if (!Array.isArray(rows)) throw new Error('bad shape');
      rows = rows.filter(showable);
      if (rows.length === 0) return [];
      return normalize(rows);
    } catch (e) {
      try { return await fallback(); } catch (e2) { return []; }
    }
  };
})();
