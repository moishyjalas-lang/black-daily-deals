/* EBF listing collector — run this on a retailer's own search page.
 *
 * WHAT IT IS
 * A bookmarklet. Open any eBay search, click the bookmark, pick a department,
 * and every listing on the page goes into our pick inbox. One click, up to a
 * few hundred listings. Nothing is published by doing this: the inbox is a
 * staging table and the picks are curated from it afterwards.
 *
 * WHY IT EXISTS
 * We have no eBay API -- the developer account was rejected -- so listings are
 * chosen from eBay's own search pages, which is the route EPN affiliates
 * without API credentials actually use. The first version of this downloaded a
 * text file and somebody had to find it in Downloads and read it back. This
 * posts straight in instead.
 *
 * THE TOKEN
 * Replace PASTE_TOKEN_HERE with the pick_inbox_token from Supabase Vault. It
 * is deliberately NOT written into this file: this repo is private, but a
 * token in a tracked file is a token that leaks the day the repo is not.
 * The token can do exactly one thing -- add candidate rows to the staging
 * table. It cannot read the inbox, publish anything, or touch the site.
 *
 * On first run the bookmarklet asks for it once and keeps it in localStorage
 * for ebay.com, so it is never pasted twice and never written down.
 *
 * TO MAKE THE BOOKMARK
 *   1. everything from "javascript:" to the end of the minified line
 *   2. new bookmark in Chrome, paste it as the URL, name it "EBF collect"
 *
 * COLLECTING SEVERAL SEARCHES AT ONCE
 * One click per search page is slow, and it was the reason the first pass
 * covered each department with a single broad query -- which is how the
 * appliances department ended up full of repair parts. From an eBay page
 * already open, a same-origin fetch can pull another search page and parse it
 * with DOMParser, so one run can cover a dozen searches without navigating:
 *
 *   const html = await (await fetch(searchUrl, {credentials:'include'})).text();
 *   const doc  = new DOMParser().parseFromString(html, 'text/html');
 *   // then the same extraction below, against `doc` instead of `document`
 *
 * Two things that matter if you do this. Space the fetches out (about a
 * second) -- this reads search pages a person could open themselves, and it
 * should look like it. And use narrow, specific queries: "ninja air fryer"
 * returns air fryers, while "air fryer blender coffee maker microwave"
 * returns parts and accessories for all of them.
 *
 * A note on what this is and is not: it reads the page that is already open
 * in front of you, the same listings a person would be looking at. It does
 * not crawl, follow pagination on its own, or run unattended.
 */

/* ---------------------------------------------------------------------------
 * CHECKING WHETHER A PUBLISHED LISTING IS STILL LIVE
 *
 * eBay listings end. Nothing on our side noticed, so a department page could
 * keep showing a card that leads to "this listing has ended" until that whole
 * department happened to be collected again. eBay blocks server-side
 * requests, so no workflow can ask. Only a browser can.
 *
 * HOW A DEAD LISTING IS RECOGNISED
 * Three machine signals, read off real pages rather than guessed at:
 *
 *                          a live item          a listing that is gone
 *   HTTP status            200                  404
 *   og:type                ebay-objects:item    ebay-objects:ecommerce
 *   JSON-LD availability   InStock              absent
 *
 * Prose was tried first and is useless here: eBay's own 404 page carries the
 * words "Buy It Now" in its recommendations, so searching for buyable-looking
 * text marks a dead listing alive. The meta tag and the JSON-LD are also
 * language-independent, which prose never is.
 *
 * ANYTHING UNREADABLE IS "UNKNOWN", AND UNKNOWN IS LEFT ALONE.
 * A false "ended" hides a product that is still for sale, which is worse than
 * leaving one dead card up for another day. So a network error, a 5xx, or a
 * page whose markers cannot be found all count as unknown and report nothing.
 * If eBay changes its markup, this check goes quiet instead of emptying the
 * departments.
 *
 * WHAT HAPPENS TO A DEAD ROW
 * The ids are POSTed back as { ended: [...] }. The row is kept -- it is the
 * record of what was collected and when it died -- and the export view hides
 * rows with ended_at set, so promote-picks stops choosing them without having
 * to know the rule. Collecting that listing again from a live search page
 * clears the mark, because appearing in live results is proof of life.
 *
 *   async function stillLive(id) {
 *     const res = await fetch('https://www.ebay.com/itm/' + id);
 *     if (res.status === 404) return 'ended';
 *     if (!res.ok) return 'unknown';
 *     const doc = new DOMParser().parseFromString(await res.text(), 'text/html');
 *     const og = doc.querySelector('meta[property="og:type"]');
 *     const ogv = og && og.getAttribute('content');
 *     if (ogv && ogv !== 'ebay-objects:item') return 'ended';
 *     let av = null;
 *     for (const s of doc.querySelectorAll('script[type="application/ld+json"]')) {
 *       const m = (s.textContent || '').match(/"availability"\s*:\s*"([^"]+)"/);
 *       if (m) { av = m[1].split('/').pop(); break; }
 *     }
 *     if (av && av !== 'InStock') return 'ended';
 *     if (ogv === 'ebay-objects:item' && av === 'InStock') return 'live';
 *     return 'unknown';
 *   }
 *
 * The published picks are public, so the list to check needs no key:
 *   fetch('https://www.blackfridaydealseveryday.com/data/ebay-picks.json')
 *
 * Check the department you just collected -- about 60 ids, under a minute at
 * one page every 650ms. Checking all of them in one run means thousands of
 * page loads, which is neither necessary nor polite.
 * ------------------------------------------------------------------------- */

(async function () {
  const ENDPOINT = 'https://ncdmhmgkurfphdrjvhin.supabase.co/functions/v1/pick-inbox';

  let token = localStorage.getItem('ebfPickToken');
  if (!token) {
    token = prompt('EBF pick-inbox token (asked once, then remembered):');
    if (!token) return;
    localStorage.setItem('ebfPickToken', token.trim());
    token = token.trim();
  }

  const category = (prompt(
    'Department for these listings?\n\n' +
    'tools, shoes, appliances, fashion, sports, baby, books, crafts, food,\n' +
    'jewelry-watches, mattresses, music, office-school, power, seasonal,\n' +
    'toys, travel, business-industrial, collectibles-art, everyday'
  ) || '').trim().toLowerCase();
  if (!category) return;

  const clean = (t) => (t || '')
    .replace(/^New Listing/, '')
    .replace(/Opens in a new window or tab/g, '')
    .replace(/\s+/g, ' ')
    .trim();

  const rows = [...document.querySelectorAll('li.s-item, li.s-card, .s-item__wrapper')];
  const seen = new Set();
  const out = [];

  for (const r of rows) {
    const txt = r.innerText || '';
    const a = r.querySelector('a[href*="/itm/"]');
    const img = r.querySelector('img');
    const id = a && (a.href.match(/\/itm\/(\d+)/) || [])[1];
    const imageId = img && ((img.src || img.getAttribute('data-src') || '')
      .match(/images\/g\/([^/]+)\//) || [])[1];
    const title = clean(
      r.querySelector('.s-item__title, .s-card__title, [role="heading"]')?.innerText
    );
    const prices = txt.match(/\$[\d,]+\.?\d*/g) || [];

    if (!(id && imageId && prices[0] && title)) continue;
    if (seen.has(id) || title.length < 12) continue;
    // "$15.77 to $29.45" is a range, not a price. A card showing one end of a
    // range as the price is the kind of thing that makes a shopper distrust
    // the whole site.
    if (/\bto\b *\$/.test(txt.slice(0, 400))) continue;

    seen.add(id);
    const n = (v) => parseFloat(String(v).replace(/[$,]/g, ''));
    out.push({
      source: 'ebay',
      category,
      item_id: id,
      title,
      price: prices[0],
      image_id: imageId,
      units_sold: parseInt((txt.match(/([\d,]+)\+? sold/) || [0, '0'])[1].replace(/,/g, ''), 10) || 0,
      // Only that eBay displayed a higher price beside this one. It is the
      // seller's claim, used to rank candidates and never printed as a saving.
      discount_shown: !!(prices[1] && n(prices[1]) > n(prices[0])),
    });
  }

  if (!out.length) {
    alert('No listings found on this page. Is it an eBay search results page?');
    return;
  }

  try {
    const res = await fetch(ENDPOINT, {
      method: 'POST',
      headers: { 'content-type': 'application/json', 'x-pick-token': token },
      body: JSON.stringify({ rows: out, from: location.href.slice(0, 400) }),
    });
    const body = await res.json().catch(() => ({}));
    if (res.status === 403) {
      localStorage.removeItem('ebfPickToken');
      alert('Token rejected. Cleared it — click the bookmark again to re-enter.');
      return;
    }
    alert(res.ok
      ? `${body.accepted} ${category} listings sent to the inbox.`
      : `Failed: ${res.status} ${body.error || ''}`);
  } catch (e) {
    alert('Could not reach the inbox: ' + e.message);
  }
})();
