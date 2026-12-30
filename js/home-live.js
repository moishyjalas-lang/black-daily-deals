/* The EBF Daily Bests, live.
 *
 * Until 30 Dec 2026 this section was baked into index.html by a nightly
 * build from the feed file. It held 24 deals, none from Amazon, ten of them
 * at 0% off -- a movie, flowers, a steakhouse gift card, a $1,350
 * installation service -- frozen from one morning to the next.
 *
 * Now the rail ships empty and is filled here, when the shopper opens the
 * page, from homepage_live in the database. That view is today's slate
 * (picked at midnight Eastern: everyday essentials and high-demand items,
 * a couple of each kind, nothing that was on the homepage yesterday) joined
 * to deals_live, so a card whose deal has ended, gone out of stock or lost
 * its discount since the morning is simply not there, and the next one in
 * line takes its place. The price engine rechecks these cards first.
 *
 * Backup, as MJ's rule asks: the last good set is kept in this browser, so
 * a network hiccup shows the most recent real deals instead of a blank, and
 * an alert goes nowhere because nothing broke on our side.
 */
(function () {
  'use strict';

  var rail = document.querySelector('[data-live="homepage"]');
  if (!rail) return;

  var cfg = window.EBF_SUPABASE || {};
  var BASE = (cfg.url || 'https://ncdmhmgkurfphdrjvhin.supabase.co') + '/rest/v1/homepage_live';
  var KEY = cfg.publishableKey || 'sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j';
  var CACHE = 'ebf_home_live_v1';
  var COLS = 'grp,kind,sort,live_rank,store,external_id,title,image_url,affiliate_url,' +
             'price,original_price,pct_off,fetched_at,deal_badge,deal_ends,coupon_label';

  var section = rail.closest('section');

  function stampDate() {
    var k = section && section.querySelector('[data-live-date]');
    if (!k) return;
    try {
      k.textContent = 'Updated ' + new Date().toLocaleDateString(undefined, {
        weekday: 'long', day: 'numeric', month: 'long', timeZone: 'America/New_York' });
    } catch (e) { /* keep "Updated today" */ }
  }

  /* Amazon clause 2(i): when content is refreshed less often than hourly,
     the time the price was read is shown. Ours is the oldest read on the
     rail, so the line never claims to be newer than any card under it. */
  function priceStamp(rows) {
    var oldest = null;
    rows.forEach(function (r) {
      if (r.store === 'Amazon' && r.fetched_at && (!oldest || r.fetched_at < oldest)) oldest = r.fetched_at;
    });
    var old = section && section.querySelector('.amz-stamp');
    if (old) old.remove();
    if (!oldest) return;
    var p = document.createElement('p');
    p.className = 'amz-stamp';
    var d = new Date(oldest);
    p.textContent = 'Amazon prices checked ' +
      d.toLocaleString(undefined, { hour: 'numeric', minute: '2-digit', day: 'numeric', month: 'long' }) +
      '. Prices and availability are accurate as of that time and may change.';
    rail.parentNode.insertBefore(p, rail.nextSibling);
  }

  function draw(rows) {
    if (!rows || !rows.length || !window.EBFCard || !window.EBFCard.live) return false;
    var frag = document.createDocumentFragment();
    rows.forEach(function (r) {
      var el = window.EBFCard.live(r);
      /* the department line the section's design carries above each name */
      var dept = document.createElement('div');
      dept.className = 'db-dept';
      dept.textContent = r.grp || '';
      var info = el.querySelector('.info');
      if (info) info.insertBefore(dept, info.firstChild);
      frag.appendChild(el);
    });
    rail.textContent = '';
    rail.appendChild(frag);
    if (window.EBFCard.paint) { try { window.EBFCard.paint(rail); } catch (e) {} }
    priceStamp(rows);
    if (section) section.hidden = false;
    return true;
  }

  function fromCache() {
    try {
      var c = JSON.parse(localStorage.getItem(CACHE) || 'null');
      /* never show yesterday's homepage as today's */
      if (c && c.day === new Date().toDateString() && c.rows) return c.rows;
    } catch (e) {}
    return null;
  }

  function save(rows) {
    try { localStorage.setItem(CACHE, JSON.stringify({ day: new Date().toDateString(), rows: rows })); } catch (e) {}
  }

  stampDate();
  var cached = fromCache();
  if (cached) draw(cached);

  var shown = !!cached;
  function pull() {
    return fetch(BASE + '?select=' + COLS + '&order=sort.asc,live_rank.asc&limit=80', {
      headers: { apikey: KEY, accept: 'application/json' }
    })
      .then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; })
      .then(function (rows) {
        if (rows && rows.length) {
          draw(rows);
          save(rows);
          shown = true;
        } else if (!shown && section) {
          /* nothing live and nothing kept: hide the section rather than show
             an empty rail or fill it with something that is not a deal */
          section.hidden = true;
        }
      });
  }
  pull();

  /* An open tab keeps up: every 20 minutes, while someone is looking, the
     slate is read again, so a card whose deal ended since the page opened
     leaves and the next one in line takes its place. A background tab is
     left alone and catches up the moment it is brought forward. */
  var EVERY = 20 * 60 * 1000, last = Date.now();
  setInterval(function () {
    if (document.hidden || Date.now() - last < EVERY) return;
    last = Date.now(); stampDate(); pull();
  }, 60 * 1000);
  document.addEventListener('visibilitychange', function () {
    if (!document.hidden && Date.now() - last >= EVERY) { last = Date.now(); stampDate(); pull(); }
  });
})();
