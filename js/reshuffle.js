/* The Daily Bests rail picks a new set every hour, with no rebuild.
 *
 * WHAT WAS WRONG
 *
 * scripts/build-daily-bests.py writes 24 cards into index.html between two
 * markers, one per stocked department, and rotates the picks on the DATE.
 * So the same 24 products sat on the homepage all day, and only moved when
 * a builder ran. keep-fresh.js kept their prices honest from about 14:00 on
 * 29 Dec, but a shopper who came back at tea time saw the same shelf they
 * saw at breakfast.
 *
 * WHAT THIS DOES
 *
 * The same selection, run in the browser, seeded on the HOUR instead of the
 * day. data/catalog.json holds 5,384 products of which 758 are 15%+ off with
 * a real image, across 14 departments, so there is a genuine pool to rotate
 * through rather than a shuffle of the same two dozen.
 *
 * It is the same rule the builder uses, deliberately:
 *   - one card per stocked department
 *   - never an Amazon product: we are not allowed to store their images or
 *     prices, which is why those cards hydrate separately
 *   - a department with a provable was-price shows its biggest genuine
 *     saving; one without shows a rotating pick with a price and NO badge,
 *     because a saving we cannot prove is not a saving
 *   - the same markup, class for class, so the design does not change
 *
 * WHAT IT WILL NOT DO
 *
 * It will not empty the rail. If the catalogue cannot be read, or the pick
 * comes back short, the cards already in the HTML stay exactly as they are.
 * A homepage with yesterday's genuine deals is worth more than an empty one.
 */
(function () {
  'use strict';

  var FEED = '/data/catalog.json';
  var RAIL = '.db-rail';
  var EVERY = 60 * 60 * 1000;      // one hour, same as keep-fresh.js
  var MIN_CARDS = 6;               // fewer than this and we leave the rail be
  var ORIGIN = 'https://www.blackfridaydealseveryday.com';

  var timer = null;
  var catalog = null;              // fetched once, re-picked each hour

  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function money(n) {
    var v = Number(n);
    if (!isFinite(v)) return '';
    return '$' + v.toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  }

  /* The same slug the deal pages are written under, so the link lands on the
     product's own page rather than 404ing. */
  function slug(title) {
    return String(title || '').toLowerCase()
      .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 60)
      .replace(/-+$/, '');
  }

  /* EBF_CATALOG is { cats: [ { slug, name, ... } ] } -- a LIST, not a map
     keyed by slug. Reading it as a map returned zero departments, so pick()
     matched nothing and the rail silently never reshuffled. It failed safe
     (the baked cards stayed) which is exactly why it would have gone
     unnoticed: the homepage looked perfectly fine and simply never moved. */
  function deptNames() {
    var cat = window.EBF_CATALOG;
    var list = cat && (cat.cats || cat.categories || cat.departments);
    if (!Array.isArray(list)) return null;
    var out = {};
    list.forEach(function (d) {
      if (d && d.slug && d.name) out[d.slug] = d.name;
    });
    return Object.keys(out).length ? out : null;
  }

  /* A seed that changes on the hour and is the same for everyone inside it.
     Not Math.random: two people loading the page a second apart should see
     the same homepage, and the rail should move because the hour moved. */
  function hourSeed() {
    var d = new Date();
    return Number('' + d.getUTCFullYear()
                  + ('0' + (d.getUTCMonth() + 1)).slice(-2)
                  + ('0' + d.getUTCDate()).slice(-2)
                  + ('0' + d.getUTCHours()).slice(-2));
  }

  function card(r) {
    var off = r.discount ? '<span class="off">' + r.discount + '% off</span>' : '';
    var was = r.was
      ? '<span class="was"><span class="ebf-reg">REG.</span>'
        + '<span class="ebf-was-amt">' + money(r.was) + '</span></span>'
      : '';
    var verified = r.verified ? ' data-verified="' + esc(r.verified) + '"' : '';
    return '<a class="card" href="' + esc(r.url) + '"'
      + ' data-id="' + esc(r.id) + '"'
      + ' data-off="' + r.discount + '"'
      + ' data-price="' + r.price + '"'
      + ' data-store="' + esc(r.store) + '"' + verified + '>'
      + '<div class="shot">'
      + '<img src="' + esc(r.image) + '" alt="" loading="lazy" decoding="async" '
      + 'width="300" height="300" '
      + 'onerror="this.closest(\'.card\').style.display=\'none\'">'
      + off
      + '</div>'
      + '<div class="info">'
      + '<div class="db-dept">' + esc(r.deptName) + '</div>'
      + '<div class="name">' + esc(r.title) + '</div>'
      + '<div class="store">' + esc(r.store) + '</div>'
      + '</div>'
      + '<div class="price"><span class="now">' + money(r.price) + '</span>'
      + was + '</div>'
      + '</a>';
  }

  function pick(items, names, seed) {
    var best = {};     // department -> its biggest PROVEN saving
    var pool = {};     // department -> everything else, to rotate through

    items.forEach(function (p) {
      var dept = p && p.category;
      if (!dept || !names[dept]) return;
      // Amazon's images and prices are never stored by us.
      if (String(p.source || '').toLowerCase() === 'amazon') return;
      if (!p.image || !p.title || !p.id) return;
      if (p.availability && /out|unavailable/i.test(String(p.availability))) return;

      var price = Number(p.price || 0);
      var wasRaw = Number(p.original_price || 0);
      var disc = parseInt(p.discount || 0, 10) || 0;
      if (!(price > 0)) return;

      var proven = wasRaw > price && disc >= 15;
      var row = {
        dept: dept,
        deptName: names[dept],
        id: String(p.id),
        title: String(p.title),
        store: String(p.store || ''),
        price: price,
        was: proven ? wasRaw : null,
        discount: proven ? disc : 0,
        image: String(p.image),
        url: ORIGIN + '/deal/' + slug(p.title) + '-' + p.id,
        verified: String(p.last_verified || p.checked_at || '')
      };

      if (proven) {
        if (!best[dept] || disc > best[dept].discount) best[dept] = row;
      } else {
        (pool[dept] = pool[dept] || []).push(row);
      }
    });

    /* Where a department has several proven savings, rotate among the good
       ones instead of pinning the single biggest for ever -- otherwise
       "reshuffles hourly" would quietly mean "beauty never changes". */
    var provenAll = {};
    items.forEach(function (p) {
      var dept = p && p.category;
      if (!dept || !names[dept]) return;
      if (String(p.source || '').toLowerCase() === 'amazon') return;
      if (!p.image || !p.title || !p.id) return;
      var price = Number(p.price || 0);
      var wasRaw = Number(p.original_price || 0);
      var disc = parseInt(p.discount || 0, 10) || 0;
      if (!(price > 0) || !(wasRaw > price) || disc < 15) return;
      (provenAll[dept] = provenAll[dept] || []).push({
        dept: dept, deptName: names[dept], id: String(p.id),
        title: String(p.title), store: String(p.store || ''),
        price: price, was: wasRaw, discount: disc, image: String(p.image),
        url: ORIGIN + '/deal/' + slug(p.title) + '-' + p.id,
        verified: String(p.last_verified || p.checked_at || '')
      });
    });

    var rows = [];
    Object.keys(names).sort().forEach(function (dept) {
      var proven = provenAll[dept];
      if (proven && proven.length) {
        // best first, then rotate within the strongest handful
        proven.sort(function (a, b) { return b.discount - a.discount; });
        var top = proven.slice(0, Math.min(12, proven.length));
        rows.push(top[seed % top.length]);
        return;
      }
      var p2 = pool[dept];
      if (p2 && p2.length) rows.push(p2[seed % p2.length]);
    });
    return rows;
  }

  function reshuffle() {
    var rail = document.querySelector(RAIL);
    if (!rail || !catalog) return 0;
    var names = deptNames();
    if (!names) return 0;

    var rows = pick(catalog, names, hourSeed());
    if (rows.length < MIN_CARDS) return 0;   // leave what is there

    rail.innerHTML = rows.map(card).join('\n');
    // the new cards are plain markup until the card script upgrades them
    if (window.EBFCard && typeof window.EBFCard.upgrade === 'function') {
      try { window.EBFCard.upgrade(rail); } catch (e) { /* cards still render */ }
    }
    return rows.length;
  }

  function load() {
    return fetch(FEED, { cache: 'no-cache' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        catalog = Array.isArray(d) ? d : (d && (d.products || d.items)) || null;
        return catalog ? reshuffle() : 0;
      })
      .catch(function () { return 0; });
  }

  function start() {
    load();
    if (timer) clearInterval(timer);
    timer = setInterval(function () {
      // Nothing to redraw for a tab nobody is looking at; it catches up below.
      if (document.hidden) return;
      reshuffle();
    }, EVERY);
    document.addEventListener('visibilitychange', function () {
      if (!document.hidden) reshuffle();
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }

  window.EBFReshuffle = { now: reshuffle, reload: load };
})();
