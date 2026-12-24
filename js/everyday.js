/* The everyday things people actually need, on the home page.
 *
 * MJ, 23 Dec: "there should be like a section over there ... where people
 * need everyday items like toilet paper paper towels like umbrellas these
 * type of styles and also like earpods gadgets phones and everyday items".
 *
 * READ FIRST, because the obvious version of this is a trap.
 *
 * Searching the catalogue for "toilet paper" returns toilet paper HOLDERS.
 * "aa batteries" returns a tire pressure gauge that happens to say it takes
 * AA batteries. "umbrella" returns canopy weights and plant umbrellas.
 * "laundry detergent" returns a detergent dispenser. A band built on a
 * plain substring match would fill the home page with exactly the junk MJ
 * has objected to from the start.
 *
 * So each category carries three things:
 *   phrases  -- what a shopper would actually type
 *   exclude  -- the words that prove they did NOT mean it
 *   and the phrase must appear in the FIRST 50 characters of the title,
 *   because a product title leads with the product's own name and mentions
 *   accessories later.
 *
 * A category with fewer than MIN_ITEMS real matches is NOT shown at all.
 * An empty shelf is worse than no shelf, and a shelf of near-misses is
 * worse than both. Measured 24 Dec: earbuds 25, trash bags 15, chargers 6,
 * and toilet paper, laundry and dish soap all ZERO -- the site genuinely
 * does not stock them yet. The band grows on its own as it does.
 *
 * WHY THIS IS LIVE AND NOT BUILT INTO THE PAGE: Amazon rows come from
 * live_prices_fresh through public.all_products. The Associates agreement
 * 2(h) allows caching their titles, prices and images for 24 hours and no
 * longer. Writing them into a page in the public repo is the breach that
 * had to be undone on 20 Dec, so the band is fetched when a shopper looks.
 */
(function () {
  'use strict';

  var API = 'https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1/all_products';
  var KEY = 'sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j'; // read-only, public by design

  var MIN_DISCOUNT = 20;   // the band is for genuine savings, not filler
  var MIN_ITEMS    = 4;    // below this a category is hidden entirely
  var PER_CATEGORY = 8;
  var LEAD         = 50;   // the phrase must be in the title's first 50 chars

  var CATEGORIES = [
    { name: 'Earbuds & headphones',
      phrases: ['wireless earbuds', 'earbuds', 'headphones'],
      exclude: ['case', 'cover', 'holder', 'tips', 'clip', 'stand', 'adapter'] },
    { name: 'Trash bags',
      phrases: ['trash bags', 'garbage bags'],
      exclude: ['holder', 'can ', 'bin ', 'rack'] },
    { name: 'Phone chargers & cables',
      phrases: ['phone charger', 'charging cable', 'wall charger', 'usb c cable'],
      exclude: ['holder', 'stand', 'mount', 'organizer'] },
    { name: 'Batteries',
      phrases: ['aa batteries', 'aaa batteries', 'battery pack'],
      exclude: ['gauge', 'walkie', 'included', 'powered', 'operated', 'requires', 'jump starter'] },
    { name: 'Paper towels',
      phrases: ['paper towels'],
      exclude: ['holder', 'dispenser', 'rack'] },
    { name: 'Toilet paper',
      phrases: ['toilet paper'],
      exclude: ['holder', 'dispenser', 'stand', 'wipe', 'rack', 'storage'] },
    { name: 'Umbrellas',
      phrases: ['umbrella'],
      exclude: ['plant', 'canopy', 'weights', 'base', 'stand', 'hole', 'light', 'patio'] },
    { name: 'Laundry',
      phrases: ['laundry detergent', 'fabric softener', 'dryer sheets'],
      exclude: ['dispenser', 'container', 'basket', 'hamper'] }
  ];

  function get(url) {
    return fetch(url, { headers: { apikey: KEY, Authorization: 'Bearer ' + KEY } })
      .then(function (r) { return r.ok ? r.json() : []; })
      .catch(function () { return []; });
  }

  function wanted(row, cat) {
    var t = String(row.title || '').toLowerCase();
    if (!t) return false;
    var head = t.slice(0, LEAD);
    var i;
    for (i = 0; i < cat.exclude.length; i++) {
      if (t.indexOf(cat.exclude[i]) !== -1) return false;
    }
    for (i = 0; i < cat.phrases.length; i++) {
      if (head.indexOf(cat.phrases[i]) !== -1) return true;
    }
    return false;
  }

  function money(n) {
    var v = Number(n);
    return isFinite(v) ? '$' + v.toFixed(2) : '';
  }

  /* The site's own card markup, so this inherits every card rule already
     written -- the gold price, the gem pill, and the two-up phone layout.
     Building a second card shape here is how the blue price happened. */
  function card(row) {
    var a = document.createElement('a');
    a.className = 'card';
    a.href = row.url || '#';
    a.target = '_blank';
    a.rel = 'sponsored nofollow noopener';
    if (row.discount) a.setAttribute('data-off', row.discount);
    if (row.price) a.setAttribute('data-price', row.price);
    if (row.store) a.setAttribute('data-store', row.store);

    var shot = '';
    if (row.image) {
      shot = '<div class="shot"><img src="' + String(row.image).replace(/"/g, '&quot;') +
             '" alt="" loading="lazy" onerror="this.closest(\'.card\').style.display=\'none\'">' +
             (row.discount ? '<span class="off">' + row.discount + '% off</span>' : '') +
             '</div>';
    }
    var was = (row.original_price && Number(row.original_price) > Number(row.price))
      ? '<span class="was">' + money(row.original_price) + '</span>' : '';

    a.innerHTML = shot +
      '<div class="info">' +
        '<div class="name"></div>' +
        '<div class="store"></div>' +
      '</div>' +
      '<div class="price"><span class="now">' + money(row.price) + '</span>' + was + '</div>';
    /* textContent, never innerHTML, for anything that came from a feed */
    a.querySelector('.name').textContent = row.title || '';
    a.querySelector('.store').textContent = row.store || '';
    return a;
  }

  function loadCategory(cat) {
    var calls = cat.phrases.map(function (p) {
      return get(API + '?select=id,title,store,price,original_price,discount,image,url' +
                 '&title=ilike.*' + encodeURIComponent(p) + '*' +
                 '&discount=gte.' + MIN_DISCOUNT +
                 '&order=discount.desc&limit=60');
    });
    return Promise.all(calls).then(function (lists) {
      var seen = {}, out = [];
      lists.forEach(function (rows) {
        (rows || []).forEach(function (row) {
          var k = row.id || row.title;
          if (seen[k]) return;
          seen[k] = 1;
          if (wanted(row, cat)) out.push(row);
        });
      });
      out.sort(function (a, b) { return (b.discount || 0) - (a.discount || 0); });
      return { cat: cat, rows: out.slice(0, PER_CATEGORY) };
    });
  }

  function render(host, results) {
    var shown = 0;
    results.forEach(function (r) {
      if (!r.rows.length || r.rows.length < MIN_ITEMS) return;   // never a thin shelf
      shown++;
      var sec = document.createElement('section');
      sec.className = 'ebf-everyday-cat';
      var h = document.createElement('h3');
      h.className = 'ebf-everyday-head';
      h.textContent = r.cat.name;
      sec.appendChild(h);
      var grid = document.createElement('div');
      grid.className = 'deals-grid';
      r.rows.forEach(function (row) { grid.appendChild(card(row)); });
      sec.appendChild(grid);
      host.appendChild(sec);
    });
    if (!shown) {
      host.closest('.ebf-everyday') && host.closest('.ebf-everyday').remove();
      return;
    }
    host.closest('.ebf-everyday').hidden = false;
    /* Let the shared card script upgrade these exactly like any other
       card -- the store badge, the gem, the stale-price guard. The hook is
       EBFCard.upgrade (js/ebf-card.js exposes it at the bottom); calling a
       name that does not exist would have silently left these cards
       half-built, which is the class of bug that produced the blue price. */
    if (window.EBFCard && typeof window.EBFCard.upgrade === 'function') {
      try { window.EBFCard.upgrade(host); } catch (e) {}
    }
  }

  function start() {
    var host = document.getElementById('ebf-everyday-body');
    if (!host) return;
    Promise.all(CATEGORIES.map(loadCategory)).then(function (results) {
      render(host, results);
    }).catch(function () {
      var band = document.querySelector('.ebf-everyday');
      if (band) band.remove();      // never leave an empty heading behind
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }
})();
