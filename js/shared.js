/* ============================================================
   Everyday Black Friday — Shared App Logic
   All pages load this file. It handles:
   - Google OAuth sign-in / sign-out
   - User state & UI updates
   - Pro membership check
   - Alert creation with free/pro gating
   - Wishlist toggle
   - Toast notifications
   - Site-wide announcement banner (from data/announcements.json)
   ============================================================ */

window.EBF = window.EBF || {};
Object.assign(window.EBF, {
  STRIPE_LINK: 'https://buy.stripe.com/7sY6oJ9dY4tBdqRckZfbq01',

  /* The site's product catalogue, in one call.
   *
   * data/catalog.json is the master list that scripts/build-catalog.py builds
   * from every feed network's importer output. Read it rather than naming the
   * individual files: when each reader merged its own list, adding Rakuten
   * meant editing seven places, five were edited, and the price alerts went
   * blind to 340 products.
   *
   * Falls back to data/products.json so a missing master list degrades to the
   * CJ catalogue instead of an empty page. Never rejects. */
  fetchCatalog: function () {
    /* Says so when it fails, instead of returning [] and letting the page
       render as if the shop were empty.

       On 8 Dec the categories page showed two chips in one department and
       none anywhere else. It looked like a data bug and it was not: on that
       machine /data/catalog.json came back as 2.5 KB of HTML with status
       200, while the same URL served 4.3 MB of real JSON from everywhere
       else. Something on the client -- a filter or an extension -- was
       replacing the large files. Nothing in the old code could tell the
       difference between that and an empty catalogue, which is why it cost
       an hour to find. A warning in the console would have cost a minute. */
    function read(url) {
      return fetch(url)
        .then(function (r) {
          var type = r.headers.get('content-type') || '';
          if (!r.ok) throw new Error(url + ' -> HTTP ' + r.status);
          if (type.indexOf('json') === -1) {
            throw new Error(url + ' served ' + (type || 'no content-type') +
              ' instead of JSON. Something between this browser and the site' +
              ' is replacing the file -- check a filter or an extension.');
          }
          return r.json();
        });
    }
    // Every page that renders a card loads the catalogue first, so this is
    // the one hook that reaches all of them without editing each page.
    EBF.loadPriceBadges();
    return read('/data/catalog.json')
      .catch(function (err) {
        if (window.console) console.warn('[EBF] catalog:', err.message);
        return read('/data/products.json');
      })
      .catch(function (err) {
        if (window.console) console.warn('[EBF] catalog fallback:', err.message);
        EBF.catalogFailed = true;
        return [];
      });
  },
  catalogFailed: false,
  FREE_ALERT_LIMIT: 1,
  PRO_ALERT_LIMIT: 999,
  AFFILIATE_TAG: 'everydaybl079-20',

  /* ---- Storage helpers ---- */
  getUser() { try { return JSON.parse(localStorage.getItem('bdd_user') || 'null'); } catch { return null; } },
  setUser(u) { localStorage.setItem('bdd_user', JSON.stringify(u)); },
  clearUser() { localStorage.removeItem('bdd_user'); localStorage.removeItem('skipped_signin'); },
  isPro() {
    const u = this.getUser();
    return u && u.pro === true;
  },
  getAlerts() { try { return JSON.parse(localStorage.getItem('bdd_alerts') || '[]'); } catch { return []; } },
  setAlerts(a) { localStorage.setItem('bdd_alerts', JSON.stringify(a)); },
  /* ---- The wish list ----------------------------------------------
     What was broken, found 22 Dec and fixed here:

     The heart saved a bare id string -- ["abc123"]. profile.html read
     the same key expecting objects (item.title, item.price, item.id),
     so every saved deal rendered as "Saved Deal" with no title and no
     price, and the remove button called removeWishlistItem(undefined),
     which filtered on i.id over an array of strings and so removed
     nothing, ever. Saving a deal went nowhere a shopper could see.

     Items are objects now. getWishlist() migrates an old string array
     on read so nobody loses what they had saved; the ids survive and
     the details fill in next time that deal is on screen. */
  getWishlist() {
    var raw;
    try { raw = JSON.parse(localStorage.getItem('bdd_wishlist') || '[]'); }
    catch (e) { return []; }
    if (!Array.isArray(raw)) return [];
    var changed = false;
    var out = raw.map(function (it) {
      if (typeof it === 'string') { changed = true; return { id: it }; }
      return (it && typeof it === 'object' && it.id) ? it : null;
    }).filter(Boolean);
    if (changed) { try { localStorage.setItem('bdd_wishlist', JSON.stringify(out)); } catch (e) {} }
    return out;
  },
  setWishlist(w) {
    try { localStorage.setItem('bdd_wishlist', JSON.stringify(w)); } catch (e) {}
  },
  getWishlistIds() { return this.getWishlist().map(function (i) { return i.id; }); },

  /* Read the deal off the card the heart lives on, so the saved list
     can show a real card later instead of the words "Saved Deal".
     Works for both card shapes on this site: .deal-card and a.card. */
  dealFromCard(btn) {
    var c = btn && btn.closest && (btn.closest('.deal-card') || btn.closest('a.card'));
    if (!c) return {};
    var pick = function (sel) { var n = c.querySelector(sel); return n ? n.textContent.trim() : ''; };
    var img = c.querySelector('img[src]');
    var link = c.matches('a[href]') ? c : c.querySelector('a[href]');
    return {
      title: pick('.card-title') || pick('.name'),
      store: pick('.ebf-store-name') || pick('.card-store') || pick('.store'),
      price: pick('.price-now') || pick('.price .now'),
      image: img ? img.getAttribute('src') : '',
      url:   link ? link.getAttribute('href') : ''
    };
  },

  /* ---- Watchers (price alerts) ------------------------------------
     These are the one thing Everyday Plus actually sells, so they have to
     outlive the browser they were created in.

     Until 26 Nov they did not. getAlerts()/setAlerts() below write to
     localStorage and nothing else, so a watcher died when someone cleared
     their browser or opened the site on their phone, and no server ever
     knew it existed -- which is also why no alert could be sent.

     The watchers table has been there the whole time. These four methods
     are the wire that was missing.

     localStorage stays, for two reasons: it still serves a signed-out
     visitor, and it is what the page renders from, so the UI never waits on
     the network. The server copy is the one that counts.
  ------------------------------------------------------------------- */

  // One place for an authenticated REST call, so the 401-then-refresh dance
  // is not copied into four methods.
  async _sbRest(path, opts, retry) {
    const url = this._sbUrl(), key = this._sbKey(), sess = this.getSession();
    if (!url || !key || !sess || !sess.access_token) return null;
    const o = Object.assign({}, opts || {});
    o.headers = Object.assign({
      apikey: key,
      Authorization: 'Bearer ' + sess.access_token,
      'Content-Type': 'application/json'
    }, o.headers || {});
    try {
      const r = await fetch(url + '/rest/v1/' + path, o);
      /* Same fix as loadSbUser: PostgREST rejects an expired JWT with 401
         or 403 depending on the failure, and only 401 was retried. */
      if ((r.status === 401 || r.status === 403) && !retry && sess.refresh_token) {
        if (await this.refreshSb()) return this._sbRest(path, opts, true);
        return null;
      }
      if (!r.ok) return null;
      const txt = await r.text();
      return txt ? JSON.parse(txt) : [];
    } catch (e) { return null; }
  },

  // Server watchers for the signed-in user, newest first. Returns null -- not
  // [] -- when there is no usable session, so the caller can tell "signed out"
  // apart from "signed in with no watchers".
  async listWatchers() {
    const u = this.getUser();
    if (!u || !u.id) return null;
    return await this._sbRest(
      'watchers?select=*&user_id=eq.' + u.id + '&order=created_at.desc', { method: 'GET' });
  },

  async addWatcher(w) {
    const u = this.getUser();
    if (!u || !u.id) return null;
    const row = {
      user_id: u.id,
      keyword: String(w.keyword || '').trim(),
      category: w.category || null,
      subcategory: w.subcategory || null,
      frequency: ['instant', 'daily', 'weekly'].indexOf(w.frequency) > -1 ? w.frequency : 'instant',
      active: true
    };
    if (w.max_price != null && w.max_price !== '' && isFinite(Number(w.max_price))) {
      row.max_price = Number(w.max_price);
    }
    // Prefer=return a row back so the caller gets the real database id.
    return await this._sbRest('watchers', {
      method: 'POST',
      headers: { Prefer: 'return=representation' },
      body: JSON.stringify(row)
    });
  },

  async removeWatcher(id) {
    const u = this.getUser();
    if (!u || !u.id || id == null) return null;
    return await this._sbRest(
      'watchers?id=eq.' + encodeURIComponent(id) + '&user_id=eq.' + u.id, { method: 'DELETE' });
  },

  /* Carry anything stranded in this browser up to the account, once.
     Someone who set a watcher before today still has it only in localStorage;
     the first time they are signed in it should become real rather than
     quietly disappear. A unique index on (user_id, lower(keyword)) means a
     repeat is rejected by the database, so running this twice is harmless. */
  async syncWatchersUp() {
    const u = this.getUser();
    if (!u || !u.id) return 0;
    const local = this.getAlerts();
    if (!local.length) return 0;
    const server = await this.listWatchers();
    if (server === null) return 0;
    const have = {};
    server.forEach(function (s) { have[String(s.keyword || '').toLowerCase()] = true; });
    let moved = 0;
    for (const a of local) {
      const k = String(a.keyword || '').trim();
      if (!k || have[k.toLowerCase()]) continue;
      const res = await this.addWatcher({
        keyword: k, category: a.category, subcategory: a.subcategory, frequency: a.frequency
      });
      if (res) moved++;
    }
    return moved;
  },

  /* ---- Browser push --------------------------------------------
     Free, standards-based Web Push. No third-party service, nothing to
     pay for, and no data leaves us except the endpoint the browser hands
     out, which is useless to anyone without our private VAPID key.

     Support, as of Nov 2026: Chrome, Edge and Firefox on any platform;
     Safari on macOS; and Safari on iPhone ONLY for a site the user has
     added to their Home Screen. That last one is why the install prompt
     matters -- on an iPhone it is the difference between alerts working
     and not existing.

     The public key below is public by design: it ships in every browser
     that subscribes. The matching private key lives only in a Supabase
     secret and must never enter this repository.
  ----------------------------------------------------------------- */
  VAPID_PUBLIC_KEY: 'BJlmOCBeBRPHQ7ta46G-Ep4sq8bA8kTxpAo6iuOK5lB7vXY2zzfkDRn-lE9XXbRmeQ7cwK5UhIxn0m7M6JBQS8w',

  pushSupported() {
    return typeof window !== 'undefined' &&
           'serviceWorker' in navigator &&
           'PushManager' in window &&
           'Notification' in window;
  },

  /* What the UI should show, without asking the user anything:
     unsupported | denied | granted | default  */
  pushState() {
    if (!this.pushSupported()) return 'unsupported';
    return Notification.permission;   // 'granted' | 'denied' | 'default'
  },

  _urlB64ToU8(b64) {
    const pad = '='.repeat((4 - (b64.length % 4)) % 4);
    const raw = atob((b64 + pad).replace(/-/g, '+').replace(/_/g, '/'));
    const out = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  },

  async savePushSubscription(sub) {
    const u = this.getUser();
    if (!u || !u.id || !sub) return null;
    const j = typeof sub.toJSON === 'function' ? sub.toJSON() : sub;
    if (!j.endpoint || !j.keys || !j.keys.p256dh || !j.keys.auth) return null;
    // on_conflict on endpoint: the same browser re-subscribing updates its
    // row instead of filling the table with duplicates.
    return await this._sbRest('push_subscriptions?on_conflict=endpoint', {
      method: 'POST',
      headers: { Prefer: 'resolution=merge-duplicates,return=representation' },
      body: JSON.stringify({
        user_id: u.id,
        endpoint: j.endpoint,
        p256dh: j.keys.p256dh,
        auth: j.keys.auth,
        user_agent: (navigator.userAgent || '').slice(0, 300),
        fail_count: 0
      })
    });
  },

  /* Ask, subscribe, store. Returns a plain string the caller can show:
     'granted' | 'denied' | 'unsupported' | 'no-session' | 'error'      */
  async enablePush() {
    if (!this.pushSupported()) return 'unsupported';
    const u = this.getUser();
    if (!u || !u.id) return 'no-session';
    try {
      const perm = await Notification.requestPermission();
      if (perm !== 'granted') return perm;            // 'denied' or 'default'
      const reg = await navigator.serviceWorker.ready;
      let sub = await reg.pushManager.getSubscription();
      if (!sub) {
        sub = await reg.pushManager.subscribe({
          userVisibleOnly: true,                       // required by Chrome
          applicationServerKey: this._urlB64ToU8(this.VAPID_PUBLIC_KEY)
        });
      }
      const saved = await this.savePushSubscription(sub);
      return saved ? 'granted' : 'error';
    } catch (e) { return 'error'; }
  },

  /* The service worker tells us when the browser rotated a subscription
     behind our back. Listen once, from any page. */
  watchPushResubscribe() {
    if (!('serviceWorker' in navigator) || this._pushListenerOn) return;
    this._pushListenerOn = true;
    navigator.serviceWorker.addEventListener('message', (ev) => {
      const d = ev.data || {};
      if (d.type === 'ebf-push-resubscribed' && d.sub) {
        this.savePushSubscription(d.sub).catch(() => {});
      }
    });
  },

  /* ---- Alert limit check ---- */
  canCreateAlert() {
    if (this.isPro()) return true;
    return this.getAlerts().length < this.FREE_ALERT_LIMIT;
  },

  /* ---- Toast ---- */
  showToast(msg, type = 'info') {
    let tc = document.getElementById('ebf-toast-container');
    if (!tc) {
      tc = document.createElement('div');
      tc.id = 'ebf-toast-container';
      tc.style.cssText = 'position:fixed;bottom:24px;right:24px;z-index:99999;display:flex;flex-direction:column;gap:10px;';
      document.body.appendChild(tc);
    }
    const t = document.createElement('div');
    // Only an error gets its own colour. Everything else is gold.
    const accent = type === 'error' ? '#d1512f' : '#e6b65a';
    t.style.cssText =
      'position:relative;background:#241f1b;color:#e8e0d2;' +
      'border:1px solid rgba(213,160,71,.32);border-left:3px solid ' + accent + ';' +
      'padding:12px 18px;border-radius:11px;font-size:13.5px;font-weight:600;' +
      'line-height:1.45;font-family:"DM Sans",system-ui,-apple-system,sans-serif;' +
      'box-shadow:0 18px 42px rgba(0,0,0,.5),inset 0 1px rgba(255,255,255,.04);' +
      'max-width:320px;animation:ebfSlideIn .25s ease;';
    t.textContent = msg;
    tc.appendChild(t);
    setTimeout(() => { t.style.opacity = '0'; t.style.transition = 'opacity .3s'; setTimeout(() => t.remove(), 300); }, 3500);
  },

  /* ---- Wishlist toggle ---- */
  toggleWishlist(btn, dealId) {
    const list = this.getWishlist();
    const idx = list.findIndex(function (i) { return i.id === dealId; });
    if (idx === -1) {
      const d = this.dealFromCard(btn);
      d.id = dealId;
      d.saved_at = new Date().toISOString();
      list.push(d);
      btn.classList.add('active');
      btn.setAttribute('aria-label', 'Remove from wishlist');
      btn.setAttribute('title', 'Saved');
      this.showToast('Saved. It is on your list.', 'success');
    } else {
      list.splice(idx, 1);
      btn.classList.remove('active');
      btn.setAttribute('aria-label', 'Add to wishlist');
      btn.setAttribute('title', 'Save this deal');
      this.showToast('Removed from your list');
    }
    this.setWishlist(list);
    /* every other copy of this heart on the page follows */
    const all = document.querySelectorAll('.wish-btn');
    const on = idx === -1;
    for (let i = 0; i < all.length; i++) {
      const oc = all[i].getAttribute('onclick') || '';
      if (oc.indexOf("'" + dealId + "'") !== -1) all[i].classList.toggle('active', on);
    }
  },

  /* ---- The bell: one free price alert, then the $8 offer ----
     MJ, 22 Dec: "everyone has like a free one that he could use, and
     after that he can't use anymore. When he clicks it, it pops up,
     pay the $8 now."

     The free one is counted per browser. A signed-in member on the
     plan has no limit. This only records the intent locally -- the
     server side of per-product price watching does not exist yet
     (watchers is keyword-based and needs a user_id), so nothing is
     promised to the shopper that cannot be delivered. */
  getAlerts() { try { return JSON.parse(localStorage.getItem('bdd_alerts') || '[]'); } catch { return []; } },
  setAlerts(a) { try { localStorage.setItem('bdd_alerts', JSON.stringify(a)); } catch (e) {} },
  isMember() {
    try { return JSON.parse(localStorage.getItem('bdd_plan') || 'null') ? true : false; }
    catch (e) { return false; }
  },
  togglePriceAlert(btn, dealId) {
    const list = this.getAlerts();
    const idx = list.indexOf(dealId);
    if (idx !== -1) {
      list.splice(idx, 1);
      this.setAlerts(list);
      btn.classList.remove('active');
      btn.setAttribute('title', 'Alert me when the price drops');
      this.showToast('Price alert off');
      return;
    }
    if (list.length >= 1 && !this.isMember()) { this.showAlertUpsell(dealId); return; }
    list.push(dealId);
    this.setAlerts(list);
    btn.classList.add('active');
    btn.setAttribute('title', 'Watching the price');
    this.showToast('Watching. We will tell you when it drops.', 'success');
  },

  /* ---- The $8 offer, shown on the second price alert ----
     MJ picked the words on the 22 Dec call:
       headline  "Eight bucks in. Way more back."
       under it  "Spend eight, keep the difference."
     and the fourth gold -- the bar gradient, not the flat golds --
     for the lettering.

     NOTE: he is making that line as an image in his own lettering.
     Until it lands this draws it as type. When the image arrives it
     drops into .ebf-up-art and the two <p>s below it come out.

     No number is promised anywhere in here. "You'll save $8 a day"
     was rejected on the call for exactly that reason: it is a claim
     we cannot back, and claims we cannot back are how a deals site
     gets into trouble. */
  showAlertUpsell(dealId) {
    if (document.getElementById('ebf-upsell')) return;
    const w = document.createElement('div');
    w.id = 'ebf-upsell';
    w.innerHTML =
      '<div class="ebf-up-back"></div>' +
      '<div class="ebf-up-box" role="dialog" aria-modal="true" aria-labelledby="ebf-up-h">' +
        '<button class="ebf-up-x" aria-label="Close">&times;</button>' +
        '<img class="ebf-up-bell" src="/assets/design/card/icon-bell.png" alt="">' +
        '<div class="ebf-up-art">' +
          '<p id="ebf-up-h" class="ebf-up-1">Eight bucks in. Way more back.</p>' +
          '<p class="ebf-up-2">Spend eight, keep the difference.</p>' +
        '</div>' +
        '<p class="ebf-up-body">You have used your free price alert. Everyday Plus watches ' +
          'as many prices as you like, and tells you the moment one drops.</p>' +
        '<a class="ebf-up-go" href="/membership.html">Get Everyday Plus &mdash; $8</a>' +
        '<button class="ebf-up-no">Not now</button>' +
      '</div>';
    document.body.appendChild(w);
    const shut = function () { w.remove(); document.removeEventListener('keydown', esc); };
    const esc = function (e) { if (e.key === 'Escape') shut(); };
    w.querySelector('.ebf-up-x').onclick = shut;
    w.querySelector('.ebf-up-no').onclick = shut;
    w.querySelector('.ebf-up-back').onclick = shut;
    document.addEventListener('keydown', esc);
    w.querySelector('.ebf-up-go').focus();
  },

  /* ---- Copy a coupon code ----
     The chip is only ever in the markup when a code really exists,
     so there is no empty state to handle here. */
  copyCoupon(btn, code) {
    const done = () => {
      this.showToast('Coupon copied: ' + code, 'success');
      btn.classList.add('copied');
      setTimeout(function () { btn.classList.remove('copied'); }, 1800);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(code).then(done, function () {
        EBF.showToast('Coupon code: ' + code);
      });
    } else {
      const t = document.createElement('textarea');
      t.value = code; t.style.position = 'fixed'; t.style.opacity = '0';
      document.body.appendChild(t); t.select();
      try { document.execCommand('copy'); done(); }
      catch (e) { this.showToast('Coupon code: ' + code); }
      document.body.removeChild(t);
    }
  },

  /* ---- Stars renderer ---- */
  renderStars(rating) {
    const full = Math.floor(rating);
    const half = rating % 1 >= 0.5;
    let s = '';
    for (let i = 0; i < 5; i++) {
      if (i < full) s += '<span class="star full">★</span>';
      else if (i === full && half) s += '<span class="star half">★</span>';
      else s += '<span class="star empty">☆</span>';
    }
    return s;
  },

  /* ---- Format price ---- */
  fmt(n) { return '$' + n.toFixed(2); },

  /* ---- Deal card HTML ---- */
  /* Product photos deliberately do NOT carry referrerpolicy="no-referrer".
     Several of these stores block image requests that arrive with no
     referrer - standard anti-hotlinking - so every pet product on the site
     showed a card with no picture. Proved it in a real browser: the same
     file fails with no-referrer and loads instantly with a normal one.
     Sending the referrer is right here anyway: these are affiliate
     partners and they want to see the traffic coming from us.

     A product photo that will not load used to be deleted on the spot,
     which left a white card with a price and no picture - worse than no
     card at all. Hide the whole card instead. */
  imageFailed(img) {
    const card = img.closest('.deal-card');
    if (card) card.style.display = 'none'; else img.remove();
  },

  /* ---- Amazon partner card ----
     Products from accepted Creator Connections campaigns. They deliberately
     carry no photo and no price: the Associates IP Licence (clause h) forbids
     storing or caching an Amazon product image, and a price may only be shown
     when Amazon serves it or it comes from the Creators API. Creators API
     needs 10 qualifying sales in a rolling 30 days, which we do not have.

     So the image slot holds the brand name set in our own type instead of an
     empty box. Every one of these is a paid brand placement, so the Sponsored
     label is not optional here - it is the disclosure the campaign requires. */
  amazonCard(d) {
    const inWish = this.getWishlist().includes(d.id);
    const dept = (window.EBF_CATALOG && window.EBF_CATALOG.bySlug && (window.EBF_CATALOG.bySlug(d.category) || {}).name) || d.subcategory || '';
    const watching = this.getAlerts().indexOf(d.id) !== -1;
    return `<div class="deal-card ccx-card" data-id="${d.id}" data-verified="${d.last_verified || ''}">
  <i class="ebf-gem tl"></i><i class="ebf-gem tr"></i><i class="ebf-gem bl"></i><i class="ebf-gem br"></i>
  <a href="${d.affiliate_url}" target="_blank" rel="sponsored nofollow noopener" class="card-img-wrap ccx-tile">
    <span class="ccx-brand">${d.brand}</span>
    ${dept ? `<span class="ccx-dept">${dept}</span>` : ''}
  </a>
  <div class="ebf-strip">
    <span class="ebf-sp"></span>
    <button class="wish-btn${inWish ? ' active' : ''}" onclick="EBF.toggleWishlist(this,'${d.id}')" aria-label="${inWish ? 'Remove from your list' : 'Save this deal'}" title="${inWish ? 'Saved' : 'Save this deal'}">
      <img src="/assets/design/card/icon-heart.png" alt="" width="25" height="22" loading="lazy" decoding="async">
    </button>
    <button class="ebf-alert${watching ? ' active' : ''}" onclick="EBF.togglePriceAlert(this,'${d.id}')" aria-label="${watching ? 'Stop watching the price' : 'Alert me when the price drops'}" title="${watching ? 'Watching the price' : 'Alert me when the price drops'}">
      <img src="/assets/design/card/icon-bell.png" alt="" width="17" height="27" loading="lazy" decoding="async">
    </button>
  </div>
  <div class="card-body">
    <h3 class="card-title"><a href="${d.affiliate_url}" target="_blank" rel="sponsored nofollow noopener">${d.title}</a></h3>
    <div class="card-store"><span class="ebf-store-name">${d.store}</span><span class="spon-tag" title="A brand pays us extra commission on this product">Sponsored</span></div>
    <div class="ccx-note">Price shown on Amazon</div>
  </div>
  <a href="${d.affiliate_url}" target="_blank" rel="sponsored nofollow noopener" class="card-price ccx-price">See it on Amazon &rarr;</a>
</div>`;
  },

  /* Our own price badge. Loaded once, used by every card.
     This is a measurement, not a merchant's claim: we recorded the price
     every day and today's is the lowest we have seen. It is also the only
     thing on a card a competitor cannot copy without first running a price
     log for as long as we have. Rules in scripts/build-price-badges.py. */
  _badges: null,
  /* The style ships with the badge. Card CSS on this site is inlined per
     page -- search.html, index.html and every deal page carry their own
     copy -- so adding a rule to one stylesheet would style the badge on
     some pages and not others. One rule, injected once, covers every page
     that can render a card. */
  _badgeCss() {
    if (document.getElementById('ebf-ours-css')) return;
    var st = document.createElement('style');
    st.id = 'ebf-ours-css';
    st.textContent =
      '.price-ours{display:inline-block;margin-top:6px;font-size:11.5px;' +
      'font-weight:700;letter-spacing:.2px;color:#f4d18b;' +
      'background:rgba(199,139,54,.14);border:1px solid rgba(244,209,139,.34);' +
      'border-radius:999px;padding:3px 9px;line-height:1.3;cursor:help}';
    document.head.appendChild(st);
  },
  loadPriceBadges() {
    if (EBF._badges) return Promise.resolve(EBF._badges);
    return fetch('/data/price-badges.json')
      .then(function (r) {
        if (!r.ok || (r.headers.get('content-type') || '').indexOf('json') === -1) {
          throw new Error('price badges unavailable');
        }
        return r.json();
      })
      .then(function (j) {
        EBF._badges = j.badges || {};
        if (Object.keys(EBF._badges).length) EBF._badgeCss();
        return EBF._badges;
      })
      .catch(function () { EBF._badges = {}; return EBF._badges; });
  },

  dealCard(d) {
    if (d && d.source === 'amazon') return this.amazonCard(d);
    const inWish = this.getWishlist().includes(d.id);
    /* deal level from the store's shown was/now prices (js/catalog.js) */
    const lv = (window.EBF_CATALOG && window.EBF_CATALOG.level(d)) || { key: d.discount ? 'big' : 'regular' };
    const hasWas = d.original_price && d.original_price > d.price;
    /* How much money this saves, in dollars.
       The percentage alone undersells the good deals: a $230 saving at 35% off
       is a better reason to click than a $3 saving at 60% off. Until now the
       figure only appeared on 50%-and-over cards, so most real savings on the
       site were invisible.
       Floor: at least $1 off AND at least 5% off. Both are needed -- a one-cent
       saving looks cheap, and $2 off a $500 item is noise. Every figure here is
       the store's own was-price minus its own now-price. Nothing is estimated. */
    const saving = hasWas ? (d.original_price - d.price) : 0;
    const pctOff = hasWas ? Math.round((1 - d.price / d.original_price) * 100) : 0;
    const showSave = hasWas && saving >= 1 && pctOff >= 5;
    const ours = (EBF._badges || {})[d.id];
    const badge = lv.key === 'regular' || !d.discount ? ''
      : lv.key === 'bf' ? `<span class="badge-off badge-door"><b>Steal</b>${d.discount}% OFF</span>`
      : `<span class="badge-off">${d.discount}% OFF</span>`;
    const tag = lv.key === 'big' ? '<span class="lvl-tag">Hot Deal</span>' : lv.key === 'light' ? '<span class="lvl-tag soft">Price Drop</span>' : '';
    /* MJ's EBF card. One structure, one look, site-wide -- the old card
       is not kept beside it. css/ebf-card.css carries the frame; every
       picture in here is his own artwork from assets/design/card/.

       Layout is his option C, picked 22 Dec: NOTHING sits on the product
       photo. "the stuff have to be there, but they can't block anything."
       The coupon chip, the heart and the bell get their own strip under
       the picture, and the discount tag rides the store line out to the
       corner.

       The heart and bell are outside the photo anchor now: a <button>
       nested inside an <a> was invalid markup and meant every tap on the
       heart also followed the affiliate link. */
    const gems = '<i class="ebf-gem tl"></i><i class="ebf-gem tr"></i><i class="ebf-gem bl"></i><i class="ebf-gem br"></i>';
    /* The coupon chip is in the markup ONLY when a coupon really exists.
       It never renders greyed out. 262 products in the catalogue carry one. */
    const coupon = d.coupon_code
      ? `<button type="button" class="ebf-coupon" data-coupon="${String(d.coupon_code).replace(/"/g, '&quot;')}" title="Copy this coupon code"><img src="/assets/design/card/coupon-pill.png" alt="Coupon" width="100" height="30" loading="lazy" decoding="async"></button>`
      : '';
    const watching = this.getAlerts().indexOf(d.id) !== -1;
    return `<div class="deal-card lvl-${lv.key}" data-id="${d.id}" data-verified="${d.last_verified || ''}">
  ${gems}
  <a href="${d.affiliate_url}" target="_blank" rel="sponsored nofollow noopener" class="card-img-wrap">
    ${d.image ? `<img src="${d.image}" alt="${d.title}" loading="lazy" onerror="EBF.imageFailed(this)">` : ''}
  </a>
  <div class="ebf-strip">
    ${coupon}<span class="ebf-sp"></span>
    <button class="wish-btn${inWish ? ' active' : ''}" onclick="EBF.toggleWishlist(this,'${d.id}')" aria-label="${inWish ? 'Remove from your list' : 'Save this deal'}" title="${inWish ? 'Saved' : 'Save this deal'}">
      <img src="/assets/design/card/icon-heart.png" alt="" width="25" height="22" loading="lazy" decoding="async">
    </button>
    <button class="ebf-alert${watching ? ' active' : ''}" onclick="EBF.togglePriceAlert(this,'${d.id}')" aria-label="${watching ? 'Stop watching the price' : 'Alert me when the price drops'}" title="${watching ? 'Watching the price' : 'Alert me when the price drops'}">
      <img src="/assets/design/card/icon-bell.png" alt="" width="17" height="27" loading="lazy" decoding="async">
    </button>
  </div>
  <div class="card-body">
    <h3 class="card-title"><a href="${d.affiliate_url}" target="_blank" rel="sponsored nofollow noopener">${d.title}</a></h3>
    <div class="card-store"><span class="ebf-store-name">${d.store}</span>${d.sponsored ? '<span class="spon-tag" title="A brand pays us extra commission on this product">Sponsored</span>' : ''}${tag}${badge}</div>
    ${d.rating ? `<div class="card-rating">${this.renderStars(d.rating)} <span class="rating-num">${d.rating}</span>${d.reviews ? ` <span class="rating-count">(${d.reviews.toLocaleString()})</span>` : ''}</div>` : ''}
    ${ours ? `<div class="price-ours" title="Our own record, not the store's claim. We have checked this price every day since ${ours.since}.">${ours.text}</div>` : ''}
  </div>
  <a href="${d.affiliate_url}" target="_blank" rel="sponsored nofollow noopener" class="card-price">
    <span class="price-now">${d.price_from ? '<small>From </small>' : ''}${this.fmt(d.price)}</span>
    ${hasWas ? `<span class="price-was">${this.fmt(d.original_price)}</span>` : ''}
    ${showSave ? `<span class="price-save${lv.key === 'bf' ? ' loud' : ''}">Save ${this.fmt(saving)}</span>` : ''}
  </a>
</div>`;
  },

  /* ---- Supabase auth helpers ---- */
  _sbUrl() { return (window.EBF_SUPABASE || {}).url || ''; },
  _sbKey() { return (window.EBF_SUPABASE || {}).publishableKey || ''; },
  getSession() { try { return JSON.parse(localStorage.getItem('ebf_sb_session') || 'null'); } catch { return null; } },
  setSession(s) { if (s) localStorage.setItem('ebf_sb_session', JSON.stringify(s)); else localStorage.removeItem('ebf_sb_session'); },

  /* ---- Sign in with Google ----

     THIS WAS THE BUG MJ KEPT SEEING.

     It was one line: send the browser to
     <project-ref>.supabase.co/auth/v1/authorize?provider=google. Google then
     names the place it is sending you back to, and that place was Supabase,
     so his visitors were asked to "continue to ncdmhmgkurfphdrjvhin.supabase
     .co" -- a random string, at the exact moment a stranger is deciding
     whether to trust the sign-in.

     Setting App name in Google Cloud does NOT fix it. Google shows an app
     name only after brand verification, and nobody can verify supabase.co
     because nobody here owns it (Supabase issue #33387, still open). The only
     two ways out are Supabase's paid custom-domain add-on, or Google Identity
     Services, which hands a signed ID token straight to this page and never
     redirects anywhere. GSI is free, so GSI it is.

     The real button went onto the gold pills on 28 Dec, but as an overlay --
     and an overlay only covers buttons somebody remembered to cover. hq.html
     loads neither one-tap.js nor signin-extras.js, and the button built at
     runtime further down this file is where no overlay reaches. Both still
     went to supabase.co. So the fix belongs HERE, at the one function all of
     them call, and the redirect is deleted rather than hidden.

     No silent fallback. If Google's script cannot load, this says so. The old
     line would have "worked" and shown the random name again, which is the
     whole thing being fixed. */
  signIn() {
    this.googleSignIn();
  },

  _oneTapLoad: null,

  /* one-tap.js owns the client id, the nonce and the token exchange. Pages
     that already load it reuse it; the rest fetch it on demand, so no page has
     to remember. The ?v= is rewritten by scripts/stamp-assets.py like any
     other reference to this file. */
  _ensureOneTap() {
    if (window.EBFOneTap) return Promise.resolve(true);
    if (this._oneTapLoad) return this._oneTapLoad;
    this._oneTapLoad = new Promise((resolve, reject) => {
      const done = () => window.EBFOneTap ? resolve(true)
        : reject(new Error('one-tap.js loaded but did not register'));
      const already = document.querySelector('script[data-ebf-one-tap]');
      if (already) {
        already.addEventListener('load', done);
        already.addEventListener('error', () => reject(new Error('blocked')));
        return;
      }
      const el = document.createElement('script');
      el.src = '/js/one-tap.js?v=aa1f2641';
      el.setAttribute('data-ebf-one-tap', '1');
      el.onload = done;
      el.onerror = () => reject(new Error('blocked'));
      document.head.appendChild(el);
    });
    return this._oneTapLoad;
  },

  /* Google's own button, in a small panel.

     Why a panel and not the One Tap card: google.accounts.id.prompt() is
     suppressible, and Google answered isDisplayed:false / momentType:"skipped"
     when it was tried as a button on 28 Dec. A pressed button that does
     nothing is worse than one more click. renderButton always draws. */
  async googleSignIn() {
    if (document.getElementById('ebf-gsi-panel')) return;
    const blocked = 'Google sign-in could not load. If you use an internet '
      + 'filter, accounts.google.com has to be allowed.';
    try {
      await this._ensureOneTap();
    } catch (e) {
      this.showToast(blocked, 'error');
      return;
    }

    const wrap = document.createElement('div');
    wrap.id = 'ebf-gsi-panel';
    wrap.setAttribute('role', 'dialog');
    wrap.setAttribute('aria-modal', 'true');
    wrap.setAttribute('aria-label', 'Sign in to Everyday Black Friday');
    wrap.style.cssText = 'position:fixed;inset:0;z-index:99999;display:flex;'
      + 'align-items:center;justify-content:center;background:rgba(8,6,3,.72);'
      + 'backdrop-filter:blur(6px);padding:20px;';
    wrap.innerHTML = '<div style="background:#14110c;border:1px solid '
      + 'rgba(244,214,153,.28);border-radius:18px;padding:26px 24px;'
      + 'max-width:340px;width:100%;text-align:center;'
      + 'box-shadow:0 24px 60px rgba(0,0,0,.6);">'
      + '<div style="color:#f4d699;font-size:17px;font-weight:700;'
      + 'margin-bottom:6px;">Sign in</div>'
      + '<div style="color:#cfc6b4;font-size:13px;line-height:1.5;'
      + 'margin-bottom:18px;">to Everyday Black Friday</div>'
      + '<div id="ebf-gsi-slot" style="display:flex;justify-content:center;'
      + 'min-height:44px;"></div>'
      + '<button type="button" id="ebf-gsi-close" style="margin-top:16px;'
      + 'background:none;border:none;color:#9a8f7a;font-size:13px;'
      + 'cursor:pointer;padding:6px 10px;">Not now</button>'
      + '</div>';

    const onKey = (ev) => { if (ev.key === 'Escape') shut(); };
    function shut() {
      document.removeEventListener('keydown', onKey);
      wrap.remove();
    }
    document.addEventListener('keydown', onKey);
    wrap.addEventListener('click', (ev) => { if (ev.target === wrap) shut(); });
    document.body.appendChild(wrap);
    wrap.querySelector('#ebf-gsi-close').addEventListener('click', shut);

    try {
      await window.EBFOneTap.renderButton(
        wrap.querySelector('#ebf-gsi-slot'), { width: 280 });
    } catch (e) {
      shut();
      this.showToast(blocked, 'error');
    }
  },

  /* After Supabase redirects back, capture the tokens from the URL hash */
  async handleAuthRedirect() {
    const hash = window.location.hash || '';
    if (hash.indexOf('access_token') === -1) return false;
    const p = new URLSearchParams(hash.replace(/^#/, ''));
    const access_token = p.get('access_token');
    if (!access_token) return false;
    this.setSession({ access_token, refresh_token: p.get('refresh_token') || '', at: Date.now() });
    history.replaceState(null, '', window.location.pathname + window.location.search);
    const user = await this.loadSbUser();
    if (user) {
      this.showToast('Welcome, ' + (user.name || 'there').split(' ')[0] + '!', 'success');
      if (user.is_admin) this.ownerChoice(user);
    }
    const m = document.getElementById('signInModal'); if (m) m.style.display = 'none';
    return true;
  },

  /* Owner landing choice.
     Google sign-in drops you back on whatever page you were on, which meant an
     owner signing in had no way through to HQ without typing the URL. This asks,
     once, right after a fresh sign-in, and only for accounts whose profile row
     has is_admin. Everyone else never sees it and lands on the site as before.
     Styles are inline on purpose: nothing here can reach the rest of the site. */
  ownerChoice(user) {
    if (document.getElementById('ebfOwnerChoice')) return;
    const first = (user.name || 'Owner').split(' ')[0];
    const wrap = document.createElement('div');
    wrap.id = 'ebfOwnerChoice';
    wrap.setAttribute('role', 'dialog');
    wrap.setAttribute('aria-modal', 'true');
    wrap.setAttribute('aria-label', 'Where would you like to go?');
    wrap.style.cssText = 'position:fixed;inset:0;z-index:9999;display:flex;align-items:center;' +
      'justify-content:center;background:rgba(8,7,6,0.72);backdrop-filter:blur(3px);padding:20px;';
    wrap.innerHTML =
      '<div style="max-width:420px;width:100%;background:linear-gradient(180deg,#15110b,#0f0c08);' +
        'border:1px solid rgba(216,169,79,0.45);border-radius:18px;padding:28px 26px;' +
        'box-shadow:0 18px 60px rgba(0,0,0,0.6);text-align:center;">' +
        '<div style="color:#e8b352;letter-spacing:0.18em;text-transform:uppercase;font-size:11px;' +
          'font-weight:700;margin-bottom:10px;">Signed in as owner</div>' +
        '<div style="color:#f3e6cf;font-size:21px;font-weight:600;margin-bottom:6px;">Welcome back, ' +
          '<span data-name></span>.</div>' +
        '<div style="color:#9c8d77;font-size:14px;line-height:1.6;margin-bottom:22px;">' +
          'Where do you want to go?</div>' +
        '<button type="button" data-go="hq" style="display:block;width:100%;padding:14px 20px;' +
          'margin-bottom:10px;border:none;border-radius:999px;cursor:pointer;font-size:15px;' +
          'font-weight:700;color:#17120b;background:linear-gradient(110deg,#c78b36,#f7d891 48%,#d39a42);">' +
          'Owner HQ</button>' +
        '<button type="button" data-go="site" style="display:block;width:100%;padding:13px 20px;' +
          'border:1px solid rgba(216,169,79,0.4);border-radius:999px;cursor:pointer;font-size:15px;' +
          'font-weight:600;color:#e7ddce;background:transparent;">Continue to the site</button>' +
      '</div>';
    const close = () => { try { wrap.remove(); } catch (e) {} };
    wrap.addEventListener('click', (ev) => {
      const btn = ev.target.closest('button[data-go]');
      if (btn) { if (btn.dataset.go === 'hq') window.location.href = 'hq.html'; else close(); return; }
      if (ev.target === wrap) close();
    });
    document.addEventListener('keydown', function esc(ev) {
      if (ev.key === 'Escape') { close(); document.removeEventListener('keydown', esc); }
    });
    // The name goes in as text, never as markup, so nothing in it can be parsed.
    const slot = wrap.querySelector('[data-name]'); if (slot) slot.textContent = first;
    document.body.appendChild(wrap);
    const b = wrap.querySelector('button[data-go="hq"]'); if (b) b.focus();
  },

  /* Load the signed-in user (+ their profile row) and cache it */
  async loadSbUser() {
    const url = this._sbUrl(), key = this._sbKey(), sess = this.getSession();
    if (!url || !key || !sess || !sess.access_token) return null;
    try {
      let r = await fetch(url + '/auth/v1/user', { headers: { apikey: key, Authorization: 'Bearer ' + sess.access_token } });
      /* 403, not just 401. GoTrue answers an expired or invalid JWT with
         either one, and this only ever checked 401 -- so a stale token on
         the 403 path never triggered the refresh that is sitting right
         here. The session died quietly, the header kept showing the name
         out of localStorage, and every signed-in action failed with no
         message. That is the "everything is broken" MJ reported on the
         Gift Planner. Observed live: /auth/v1/user -> 403. */
      if ((r.status === 401 || r.status === 403) && sess.refresh_token) {
        if (await this.refreshSb()) return this.loadSbUser();
        this.setSession(null); this.clearUser(); this.updateAuthUI(null); return null;
      }
      if (!r.ok) return null;
      const au = await r.json();
      const meta = au.user_metadata || {};
      let pro = false, is_admin = false;
      // profileState tells the caller WHY is_admin is false: 'ok' means we read
      // the row and it really says false; anything else means we never managed
      // to check, which is a different problem and deserves a different message.
      let profileState = 'unchecked';
      try {
        const pr = await fetch(url + '/rest/v1/profiles?select=is_pro,is_admin&id=eq.' + au.id, { headers: { apikey: key, Authorization: 'Bearer ' + sess.access_token } });
        if (pr.ok) {
          const rows = await pr.json();
          if (rows && rows[0]) { pro = !!rows[0].is_pro; is_admin = !!rows[0].is_admin; profileState = 'ok'; }
          else { profileState = 'no-row'; }
        } else { profileState = 'http-' + pr.status; }
      } catch (e) { profileState = 'error'; }
      const user = { id: au.id, email: au.email, name: meta.full_name || meta.name || au.email, avatar: meta.avatar_url || meta.picture || '', pro, is_admin, profileState };
      this.setUser(user);
      this.updateAuthUI(user);
      return user;
    } catch (e) { return null; }
  },

  async refreshSb() {
    const url = this._sbUrl(), key = this._sbKey(), sess = this.getSession();
    if (!url || !key || !sess || !sess.refresh_token) return false;
    try {
      const r = await fetch(url + '/auth/v1/token?grant_type=refresh_token', { method: 'POST', headers: { apikey: key, 'Content-Type': 'application/json' }, body: JSON.stringify({ refresh_token: sess.refresh_token }) });
      if (!r.ok) { this.setSession(null); return false; }
      const d = await r.json();
      this.setSession({ access_token: d.access_token, refresh_token: d.refresh_token || sess.refresh_token, at: Date.now() });
      return true;
    } catch (e) { this.setSession(null); return false; }
  },

  async signOut() {
    const url = this._sbUrl(), key = this._sbKey(), sess = this.getSession();
    try { if (url && key && sess && sess.access_token) await fetch(url + '/auth/v1/logout', { method: 'POST', headers: { apikey: key, Authorization: 'Bearer ' + sess.access_token } }); } catch (e) { /* ignore */ }
    this.setSession(null);
    this.clearUser();
    this.updateAuthUI(null);
    this.showToast('Signed out');
    if (window.location.pathname.includes('profile')) window.location.href = 'index.html';
  },

  updateAuthUI(user) {
    // update all sign-in buttons / nav areas
    document.querySelectorAll('[data-auth-btn]').forEach(btn => {
      if (user) {
        btn.innerHTML = user.avatar
          ? `<img src="${user.avatar}" class="nav-avatar" alt="${user.name}"><span class="nav-uname">${user.name.split(' ')[0]}</span>`
          : `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg><span class="nav-uname">${user.name.split(' ')[0]}</span>`;
        btn.onclick = () => window.location.href = 'profile.html';
        btn.classList.add('signed-in');
      } else {
        btn.innerHTML = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg> Sign In';
        btn.onclick = () => EBF.openSignInModal();
        btn.classList.remove('signed-in');
      }
    });
    // update pro badges
    document.querySelectorAll('[data-pro-badge]').forEach(el => {
      el.style.display = (user && user.pro) ? 'inline-flex' : 'none';
    });
  },

  /* ---- Email sign-in: a link, never a password ----

     MJ settled this on 27 Dec -- there are no passwords on this site. A shopper
     types an email, Supabase sends a link, and nothing is kept here that is
     worth stealing. Nobody has to invent or remember anything.

     What stood here was the password grant: signInEmail, signUpEmail, a
     signin/signup toggle and a #ebfPass field. It is DELETED rather than left
     dormant, and that is the point. A password box that still works is a second
     way in, and the decision was that there should not be a second way in. Code
     left "just in case" is how a retired route quietly comes back.

     js/signin.js does this same thing inside the panel. This copy exists only
     for the case where that script never arrives, so it stays to one call. */
  async sendSignInLink() {
    const email = ((document.getElementById('ebfEmail') || {}).value || '').trim();
    const err = document.getElementById('ebfAuthErr');
    const btn = document.getElementById('ebfEmailBtn');
    if (err) { err.style.color = '#ff6b6b'; err.textContent = ''; }
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
      if (err) err.textContent = 'That email address does not look right.';
      return false;
    }
    if (btn) { btn.disabled = true; btn.dataset.txt = btn.textContent; btn.textContent = 'Sending\u2026'; btn.style.opacity = '.6'; }
    try {
      const r = await fetch(this._sbUrl() + '/auth/v1/otp', {
        method: 'POST',
        headers: { apikey: this._sbKey(), 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: email, create_user: true,
                               options: { email_redirect_to: window.location.href } })
      });
      if (!r.ok) throw new Error('otp ' + r.status);
      if (err) { err.style.color = '#7CFC9A'; err.textContent = 'Check your email \u2014 the link is on its way.'; }
      return true;
    } catch (e) {
      if (err) err.textContent = 'Could not send the link. Please try again.';
      return false;
    } finally {
      if (btn) { btn.disabled = false; if (btn.dataset.txt) btn.textContent = btn.dataset.txt; btn.style.opacity = '1'; }
    }
  },

  /* Inject the email form into a page's own inline sign-in modal (so every page gets it) */
  _injectEmailForm(modal) {
    if (!modal || modal.querySelector('#ebfEmail')) return;
    const box = modal.querySelector('.modal-box') || modal.firstElementChild;
    if (!box) return;
    const skip = box.querySelector('.modal-skip');
    const inStyle = 'width:100%;box-sizing:border-box;background:#111;border:1px solid #333;border-radius:10px;padding:12px 14px;color:#fff;font-size:15px;margin-bottom:10px;outline:none;';
    const wrap = document.createElement('div');
    wrap.style.cssText = 'margin-top:4px;';
    wrap.innerHTML =
      '<input id="ebfEmail" type="email" placeholder="Email" autocomplete="email" onkeydown="if(event.key===\'Enter\')EBF.sendSignInLink()" style="' + inStyle + '">' +
      '<div id="ebfAuthErr" style="color:#ff6b6b;font-size:13px;min-height:16px;margin-bottom:8px;text-align:left;"></div>' +
      '<button id="ebfEmailBtn" onclick="EBF.sendSignInLink()" style="background:linear-gradient(180deg,#f4d699,#e6b65a);color:#2a2012;border:none;padding:13px 20px;border-radius:50px;font-size:15px;font-weight:700;cursor:pointer;width:100%;">Email me a sign-in link</button>' +
      '<p style="color:#777;font-size:12px;margin:14px 0 4px;line-height:1.5;">No password needed \u2014 we email you a link. New here or returning, it is the same link.</p>';
    if (skip) box.insertBefore(wrap, skip); else box.appendChild(wrap);
  },

  /* The sign-in pop-up.

     Was: a box with Google and an email/PASSWORD pair. MJ settled on 27 Dec
     that there are no passwords on this site -- a link is emailed instead, so
     there is nothing stored here worth stealing -- and that the way in is his
     fourteen "Continue with" buttons. Both live in js/signin.js, so this hands
     over to it rather than keeping a second, worse copy in a second place.

     js/signin.js is fetched only when somebody actually needs to sign in. It
     has no business being downloaded by all 12,774 pages for a box most
     visitors never open.

     The old box below is kept as the fallback for the one case that matters:
     the script not arriving. A shopper who cannot sign in at all is worse than
     one who sees the plainer box. */
  openSignInModal(opts) {
    opts = opts || {};
    const show = () => {
      if (window.EBFAuth && EBFAuth.ask) {
        EBFAuth.ask(Object.assign({ force: true }, opts));
        return true;
      }
      return false;
    };
    if (show()) return;

    if (!this._signinLoading) {
      this._signinLoading = new Promise((done) => {
        const s = document.createElement('script');
        s.src = '/js/signin.js';
        s.onload = () => done(true);
        s.onerror = () => done(false);
        document.head.appendChild(s);
      });
    }
    this._signinLoading.then((ok) => {
      if (!(ok && show())) this._legacySignInModal();
    });
  },

  _legacySignInModal() {
    const m = document.getElementById('signInModal');
    if (m) { this._injectEmailForm(m); m.style.display = 'flex'; return; }
    // create modal on the fly if page doesn't have one
    const html = `<div id="signInModal" style="position:fixed;inset:0;background:rgba(0,0,0,.85);z-index:9999;display:flex;align-items:center;justify-content:center;">
      <div style="background:#181818;border:1px solid #333;border-radius:16px;padding:40px;max-width:400px;width:90%;text-align:center;position:relative;">
        <button onclick="document.getElementById('signInModal').style.display='none'" style="position:absolute;top:16px;right:16px;background:none;border:none;color:#888;font-size:20px;cursor:pointer;">✕</button>
        <h2 style="color:#fff;margin:0 0 8px;">Sign in to Everyday Black Friday</h2>
        <p style="color:#888;font-size:14px;margin:0 0 24px;">Save deals, set alerts, and more</p>
        <button onclick="EBF.signIn()" style="background:linear-gradient(180deg,#f4d699,#e6b65a);color:#2a2012;border:none;padding:14px 32px;border-radius:50px;font-size:16px;font-weight:700;cursor:pointer;width:100%;display:flex;align-items:center;justify-content:center;gap:10px;">
          <svg width="20" height="20" viewBox="0 0 24 24"><path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"/><path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"/><path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"/><path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"/></svg>
          Continue with Google
        </button>
        <div style="display:flex;align-items:center;gap:12px;margin:18px 0;color:#555;font-size:12px;"><span style="flex:1;height:1px;background:#333;"></span>or<span style="flex:1;height:1px;background:#333;"></span></div>
        <input id="ebfEmail" type="email" placeholder="Email" autocomplete="email" onkeydown="if(event.key==='Enter')EBF.sendSignInLink()" style="width:100%;box-sizing:border-box;background:#111;border:1px solid #333;border-radius:10px;padding:12px 14px;color:#fff;font-size:15px;margin-bottom:10px;outline:none;">
        <div id="ebfAuthErr" style="color:#ff6b6b;font-size:13px;min-height:16px;margin-bottom:8px;text-align:left;"></div>
        <button id="ebfEmailBtn" onclick="EBF.sendSignInLink()" style="background:linear-gradient(180deg,#f4d699,#e6b65a);color:#2a2012;border:none;padding:13px 20px;border-radius:50px;font-size:15px;font-weight:700;cursor:pointer;width:100%;">Email me a sign-in link</button>
        <p style="color:#777;font-size:12px;margin:14px 0 0;line-height:1.5;">No password needed &mdash; we email you a link. New here or returning, it is the same link.</p>
      </div>
    </div>`;
    document.body.insertAdjacentHTML('beforeend', html);
  },

  /* ---- Alert creation with gating ---- */
  createAlert(opts) {
    const user = this.getUser();
    if (!user) {
      this.openSignInModal();
      this.showToast('Sign in to create alerts', 'info');
      return false;
    }
    if (!this.canCreateAlert()) {
      // show upgrade prompt
      const confirmed = confirm(
        'You\'ve used your 1 free alert.\n\nUpgrade to Pro for $8/month to get unlimited alerts.\n\nClick OK to upgrade now.'
      );
      if (confirmed) window.location.href = 'membership.html';
      return false;
    }
    const alerts = this.getAlerts();
    const newAlert = {
      id: 'a' + Date.now(),
      category: opts.category || '',
      keyword: opts.keyword || '',
      max_price: opts.max_price || null,
      min_discount: opts.min_discount || 0,
      email: user.email,
      created: new Date().toISOString()
    };
    alerts.push(newAlert);
    this.setAlerts(alerts);
    this.showToast('Alert created! We\'ll email you when deals match.', 'success');
    return newAlert;
  },

  /* ---- Announcement banner ---- */
  async loadAnnouncement() {
    try {
      const r = await fetch('/data/announcements.json?t=' + Date.now());
      const ann = await r.json();
      if (!ann.active) return;
      // check dismissed
      const dismissed = JSON.parse(localStorage.getItem('ebf_dismissed_ann') || '[]');
      if (dismissed.includes(ann.id)) return;
      // check expiry
      if (ann.expires && new Date(ann.expires) < new Date()) return;
      this.showAnnouncementBanner(ann);
    } catch (e) { /* silent fail */ }
  },

  showAnnouncementBanner(ann) {
    const colors = { info: '#1a3a5c', success: '#14532d', warning: '#78350f', promo: '#3b1f00' };
    const bg = colors[ann.type] || colors.info;
    const border = ann.type === 'promo' ? '#e6b65a' : '#444';
    const html = `<div id="ebf-ann-banner" style="background:${bg};border-bottom:1px solid ${border};padding:12px 20px;text-align:center;position:relative;z-index:9000;">
      <span style="color:#fff;font-size:14px;font-weight:600;">${ann.title ? `<strong>${ann.title}:</strong> ` : ''}${ann.message}</span>
      ${ann.cta_text && ann.cta_url ? `<a href="${ann.cta_url}" style="color:#f4d18b;font-weight:700;margin-left:12px;text-decoration:none;">${ann.cta_text} →</a>` : ''}
      ${ann.dismissible ? `<button onclick="EBF.dismissAnnouncement('${ann.id}')" style="position:absolute;right:16px;top:50%;transform:translateY(-50%);background:none;border:none;color:#888;font-size:18px;cursor:pointer;line-height:1;">✕</button>` : ''}
    </div>`;
    const nav = document.querySelector('nav, header');
    if (nav) nav.insertAdjacentHTML('beforebegin', html);
    else document.body.insertAdjacentHTML('afterbegin', html);
  },

  dismissAnnouncement(id) {
    const dismissed = JSON.parse(localStorage.getItem('ebf_dismissed_ann') || '[]');
    if (!dismissed.includes(id)) dismissed.push(id);
    localStorage.setItem('ebf_dismissed_ann', JSON.stringify(dismissed));
    const b = document.getElementById('ebf-ann-banner');
    if (b) b.remove();
  },

  /* ---- Init (called on every page) ---- */
  /* ── Our proud partners ──────────────────────────────────────────
     A row of the stores we are actually approved with, at the bottom
     of every page. Each box opens every deal we carry from that store.
     The names are read from the live product file, so a store appears
     here only once it really has products on the site - nothing is
     hand-listed and nothing can go stale.                            */
  /* Follow button for a channel that exists as a plan but isn't connected yet.
   *
   * X is public, so it belongs here. Telegram deliberately does NOT: it is a
   * members' channel sold with Everyday Pro, so advertising it as a public
   * follow button would promise the wrong thing. It lives on the $16 card.
   *
   * NOTE ON THE X MARK: this deliberately does NOT draw X's logo. Reproducing
   * a company's wordmark isn't something to do from memory. The button is set
   * in the site's own type instead. Drop the official asset in
   * assets/x-logo.svg and it will be used automatically.
   *
   * The account is live now, so this is a real link rather than the
   * "goes live next week" placeholder it used to be.
   */
  /* Real logo files only, keyed by the store name as it appears in the
     product data. Empty entries fall back to the store's name set in our
     own type, which is correct and legal; a drawn or recreated logo is
     neither. eBay and Amazon stay out of here whatever we hold: EPN's
     rules forbid cropping or altering their file, and Amazon's operating
     agreement restricts the mark. See
     claude/partners-chain-what-it-needs-9-dec.md. */
  PARTNER_LOGOS: {
    /* Read off Rakuten's My Advertisers page on 10 Dec, for the four
       merchants we are APPROVED with there. These are the network's own
       logo files, served by the network to its publishers, unmodified and
       uncropped -- which is the only form eBay's rules would allow either,
       and the form every network expects. Linked rather than copied, so a
       logo stays current and stops serving if a partnership ends. */
    'Anker SOLIX':      'https://merchant.linksynergy.com/fs/logo/lg_53552',
    'FragranceNet.com': 'https://merchant.linksynergy.com/fs/logo/lg_216.gif',
    'Verb Products':    'https://merchant.linksynergy.com/fs/logo/lg_49434',
    'Waterdrop':        'https://merchant.linksynergy.com/fs/logo/lg_53950',
    /* CJ merchants have no network logo endpoint we can reach without a CJ
       sign-in, so these come from the merchant's own site, which is the
       route MJ asked for. Read from braceability.com's own markup, not
       guessed. The other 17 CJ stores still need the same treatment and
       show their name until then -- the onerror below means a logo that
       ever stops serving falls back to the name rather than breaking. */
    /* Read off each merchant's own website, same as BraceAbility. Linked,
       not copied, so it stays current and stops serving if we part ways. */
    /* MJ sent these himself on 10 Dec, so they are his files, served from
       our own assets rather than hot-linked off a merchant's site. */
    'Canada Pet Care':  '/assets/partners/canada-pet-care.png',
    'GameFly':          '/assets/partners/gamefly.png',
    'NordVPN':          '/assets/partners/nordvpn.png',
    'Botanic Choice':   '/assets/partners/botanic-choice.png',
    'FragranceShop.com':'/assets/partners/fragranceshop.png',
    'Diecast':          '/assets/partners/diecast.png',
    'Rexing':           '/assets/partners/rexing.png',
    'GroundLuxe':       '/assets/partners/groundluxe.png',
    'Corel Corporation':'/assets/partners/corel.png',
    'Abelssoft Int':    '/assets/partners/abelssoft.png',
    'Perfumania.com':   'https://perfumania.com/cdn/shop/files/perfumania-logo-desktop.jpg',
    'Budget Pet Care':  'https://budgetpetcare.b-cdn.net/images/bpc-logo.png',
    'Tech For Less':    'https://www.techforless.com/cdn/shop/files/techforlesslogo.png',
    'Flowers Fast':     'https://flowersfast.com/ff-logo-new2.jpg',
    'Click & Grow':     'https://www.clickandgrow.com/cdn/shop/files/logo-nwa25.svg?v=1767751910&width=160',
    'BraceAbility':     'https://cdn.shopify.com/s/files/1/0011/7958/2517/files/braceability-logo-premium-braces.png?height=628&pad_color=ffffff&v=1635864098&width=1200'
  },

  X_URL: 'https://x.com/EBFDailyde',
  /* DISABLED 6 Dec 2026. Instagram disabled @ebfdailydeals on 5 Dec and every
     free appeal route is closed (claude/instagram-appeal-exhausted-6-dec.md).
     The URL is kept, not deleted, because the account may be recovered.
     TO RESTORE: uncomment the line below, then put back the two render
     sites marked "IG button removed" in this file. Nothing else depends
     on it. IG_MARK is retained and unused for the same reason. */
  // IG_URL: 'https://www.instagram.com/ebfdailydeals/',
  YT_URL: 'https://www.youtube.com/@EBFDailydeals',
  PIN_URL: 'https://www.pinterest.com/ebfdailydeals/',

  /* The Facebook Page, created 3 Dec 2026. Facebook hands out the numeric
     profile.php?id= address until a Page sets a username; this is that real
     address and it resolves, so the button works today. If a username is set
     later, swap this one line for the /EBFDailyDeals form -- nothing else
     here depends on the shape of it. */
  FB_URL: 'https://www.facebook.com/profile.php?id=61596889812858',

  /* The Bluesky account, opened 9 Dec 2026. Unlike Facebook, the handle IS
     the address, so this one will not change shape later. Deals post here
     automatically three times a day (scripts/post-to-bluesky.py). */
  BS_URL: 'https://bsky.app/profile/ebfdailydeals.bsky.social',

  /* Bluesky's official butterfly, taken from the same simple-icons package
     as the other four (v16.40.0) and NOT redrawn. Their brand rules allow
     the mark in Bluesky Blue, black or white; black is the one that reads
     on our gold button, so it inherits the button's text colour exactly as
     the Facebook and X marks do. */
  BS_MARK: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false">' +
           '<path fill="currentColor" d="M5.202 2.857C7.954 4.922 10.913 9.11 12 11.358c1.087-2.247 4.046-6.436 6.798-8.501C20.783 1.366 24 .213 24 3.883c0 .732-.42 6.156-.667 7.037-.856 3.061-3.978 3.842-6.755 3.37 4.854.826 6.089 3.562 3.422 6.299-5.065 5.196-7.28-1.304-7.847-2.97-.104-.305-.152-.448-.153-.327 0-.121-.05.022-.153.327-.568 1.666-2.782 8.166-7.847 2.97-2.667-2.737-1.432-5.473 3.422-6.3-2.777.473-5.899-.308-6.755-3.369C.42 10.04 0 4.615 0 3.883c0-3.67 3.217-2.517 5.202-1.026"/></svg>',

  /* Facebook's official 'f' mark, from the same simple-icons package as the
     others and NOT redrawn. Meta's brand guidelines allow the mark in
     Facebook Blue, white or black -- black is the one that works on our gold
     button, so it inherits the button's dark text colour the way X and
     Instagram do, rather than being tinted to some in-between shade. */
  FB_MARK: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false">' +
           '<path fill="currentColor" d="M9.101 23.691v-7.98H6.627v-3.667h2.474v-1.58c0-4.085 1.848-5.978 5.858-5.978.401 0 .955.042 1.468.103a8.68 8.68 0 0 1 1.141.195v3.325a8.623 8.623 0 0 0-.653-.036 26.805 26.805 0 0 0-.733-.009c-.707 0-1.259.096-1.675.309a1.686 1.686 0 0 0-.679.622c-.258.42-.374.995-.374 1.752v1.297h3.919l-.386 2.103-.287 1.564h-3.246v8.245C19.396 23.238 24 18.179 24 12.044c0-6.627-5.373-12-12-12s-12 5.373-12 12c0 5.628 3.874 10.35 9.101 11.647Z"/></svg>',

  /* X's official mark, taken from the simple-icons package rather than drawn
     from memory, and never recoloured -- X's brand rules allow black or white
     only, so it sits black on our gold and is not tinted. */
  X_MARK: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" focusable="false">' +
          '<path fill="currentColor" d="M14.234 10.162 22.977 0h-2.072l-7.591 8.824L7.251 0H.258l9.168 13.343L.258 24H2.33l8.016-9.318L16.749 24h6.993zm-2.837 3.299-.929-1.329L3.076 1.56h3.182l5.965 8.532.929 1.329 7.754 11.09h-3.182z"/></svg>',

  /* Instagram's official glyph, same source and same rule: not redrawn, and
     used in a single flat colour, which their guidelines allow. */
  IG_MARK: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false">' +
           '<path fill="currentColor" d="M7.0301.084c-1.2768.0602-2.1487.264-2.911.5634-.7888.3075-1.4575.72-2.1228 1.3877-.6652.6677-1.075 1.3368-1.3802 2.127-.2954.7638-.4956 1.6365-.552 2.914-.0564 1.2775-.0689 1.6882-.0626 4.947.0062 3.2586.0206 3.6671.0825 4.9473.061 1.2765.264 2.1482.5635 2.9107.308.7889.72 1.4573 1.388 2.1228.6679.6655 1.3365 1.0743 2.1285 1.38.7632.295 1.6361.4961 2.9134.552 1.2773.056 1.6884.069 4.9462.0627 3.2578-.0062 3.668-.0207 4.9478-.0814 1.28-.0607 2.147-.2652 2.9098-.5633.7889-.3086 1.4578-.72 2.1228-1.3881.665-.6682 1.0745-1.3378 1.3795-2.1284.2957-.7632.4966-1.636.552-2.9124.056-1.2809.0692-1.6898.063-4.948-.0063-3.2583-.021-3.6668-.0817-4.9465-.0607-1.2797-.264-2.1487-.5633-2.9117-.3084-.7889-.72-1.4568-1.3876-2.1228C21.2982 1.33 20.628.9208 19.8378.6165 19.074.321 18.2017.1197 16.9244.0645 15.6471.0093 15.236-.005 11.977.0014 8.718.0076 8.31.0215 7.0301.0839m.1402 21.6932c-1.17-.0509-1.8053-.2453-2.2287-.408-.5606-.216-.96-.4771-1.3819-.895-.422-.4178-.6811-.8186-.9-1.378-.1644-.4234-.3624-1.058-.4171-2.228-.0595-1.2645-.072-1.6442-.079-4.848-.007-3.2037.0053-3.583.0607-4.848.05-1.169.2456-1.805.408-2.2282.216-.5613.4762-.96.895-1.3816.4188-.4217.8184-.6814 1.3783-.9003.423-.1651 1.0575-.3614 2.227-.4171 1.2655-.06 1.6447-.072 4.848-.079 3.2033-.007 3.5835.005 4.8495.0608 1.169.0508 1.8053.2445 2.228.408.5608.216.96.4754 1.3816.895.4217.4194.6816.8176.9005 1.3787.1653.4217.3617 1.056.4169 2.2263.0602 1.2655.0739 1.645.0796 4.848.0058 3.203-.0055 3.5834-.061 4.848-.051 1.17-.245 1.8055-.408 2.2294-.216.5604-.4763.96-.8954 1.3814-.419.4215-.8181.6811-1.3783.9-.4224.1649-1.0577.3617-2.2262.4174-1.2656.0595-1.6448.072-4.8493.079-3.2045.007-3.5825-.006-4.848-.0608M16.953 5.5864A1.44 1.44 0 1 0 18.39 4.144a1.44 1.44 0 0 0-1.437 1.4424M5.8385 12.012c.0067 3.4032 2.7706 6.1557 6.173 6.1493 3.4026-.0065 6.157-2.7701 6.1506-6.1733-.0065-3.4032-2.771-6.1565-6.174-6.1498-3.403.0067-6.156 2.771-6.1496 6.1738M8 12.0077a4 4 0 1 1 4.008 3.9921A3.9996 3.9996 0 0 1 8 12.0077"/></svg>',

  /* YouTube's official play-button icon, same source as the two above and
     NOT redrawn. Three rules of theirs are honoured here, and they are the
     reason this does not just use currentColor the way X and Instagram do:

       1. The icon may only be YouTube Red, Almost Black (#282828) or White.
          Our button is light gold, and their guidance puts Almost Black on
          any background lighter than 40% grey -- so it is hard-coded to
          #282828 rather than inheriting the button's #1a1308. Close, but
          not the same colour, and the rule names an exact one.
       2. In the monochrome icon the triangle is knocked out so the
          background shows through. The path below is a compound path that
          does exactly that: the gold shows through the triangle. Checked
          by rendering it, not assumed.
       3. The icon may be made a link only when the link goes to YouTube.
          This one goes to our own channel.

     Sized 20 against X's 15 and Instagram's 16 because this glyph is a wide
     rectangle rather than a square -- at 16 it reads smaller than its
     neighbours even though the box is the same. */
  YT_MARK: '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false">' +
           '<path fill="#282828" d="M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z"/></svg>',

  /* Pinterest's official badge, same source again. The thing to know here
     is that this glyph is the WHOLE badge -- a filled disc with the script
     P knocked out of it -- not a bare letter. That matters, because their
     guidelines say to use the badge and never to take the P out of its
     circle, and a loose P on our gold button would be exactly that.

     Colour: they allow red, black or white, and say black or white when
     colour use is limited, which is our case. So it is hard-coded #000
     rather than inheriting the button's #1a1308 -- the two are the same to
     the eye at this size, but the rule says black and this costs nothing.

     Sized 16 rather than 20: a solid disc carries far more weight than an
     outline, so at YouTube's size it swamps the other three. */
  PIN_MARK: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false">' +
            '<path fill="#000000" d="M12.017 0C5.396 0 .029 5.367.029 11.987c0 5.079 3.158 9.417 7.618 11.162-.105-.949-.199-2.403.041-3.439.219-.937 1.406-5.957 1.406-5.957s-.359-.72-.359-1.781c0-1.663.967-2.911 2.168-2.911 1.024 0 1.518.769 1.518 1.688 0 1.029-.653 2.567-.992 3.992-.285 1.193.6 2.165 1.775 2.165 2.128 0 3.768-2.245 3.768-5.487 0-2.861-2.063-4.869-5.008-4.869-3.41 0-5.409 2.562-5.409 5.199 0 1.033.394 2.143.889 2.741.099.12.112.225.085.345-.09.375-.293 1.199-.334 1.363-.053.225-.172.271-.401.165-1.495-.69-2.433-2.878-2.433-4.646 0-3.776 2.748-7.252 7.92-7.252 4.158 0 7.392 2.967 7.392 6.923 0 4.135-2.607 7.462-6.233 7.462-1.214 0-2.354-.629-2.758-1.379l-.749 2.848c-.269 1.045-1.004 2.352-1.498 3.146 1.123.345 2.306.535 3.55.535 6.607 0 11.985-5.365 11.985-11.987C23.97 5.39 18.592.026 11.985.026L12.017 0z"/></svg>',

  /* A gold X button in the top bar of every page. The follow bar at the foot
     of the page stays as well -- most visitors never scroll that far, which
     is the whole reason this one exists. Injected here because each page
     writes its own <nav>, so editing eleven files by hand would drift. */
  followButtonInNav() {
    try {
      if (document.querySelector('.ebf-nav-x')) return;
      const right = document.querySelector('.nav-right') || document.querySelector('nav');
      if (!right) return;
      const make = (href, mark, label) => {
        const a = document.createElement('a');
        a.className = 'ebf-nav-x';
        a.href = href;
        a.target = '_blank';
        a.rel = 'me noopener';
        a.title = label;
        a.setAttribute('aria-label', label);
        a.innerHTML = mark;
        return a;
      };
      if (!document.getElementById('ebf-nav-x-css')) {
        const st = document.createElement('style');
        st.id = 'ebf-nav-x-css';
        st.textContent =
          '.ebf-nav-x{display:inline-flex;align-items:center;justify-content:center;' +
            'width:34px;height:34px;border-radius:50%;flex:0 0 34px;color:#1a1308;' +
            'background:linear-gradient(135deg,#c78b36,#f7d891 50%,#d39a42);' +
            'box-shadow:0 2px 9px rgba(186,118,40,.30),inset 0 1px rgba(255,255,255,.5);' +
            'text-decoration:none;transition:filter .15s,transform .15s;}' +
          '.ebf-nav-x:hover{filter:brightness(1.08);transform:translateY(-1px);}' +
          '@media(max-width:700px){.ebf-nav-x{width:30px;height:30px;flex:0 0 30px;}}';
        document.head.appendChild(st);
      }
      /* Each insert goes in front of the last, so this list is in reverse:
         it ends up reading Facebook, Bluesky, X, YouTube, Pinterest left to
         right. Bluesky sits second because, with Facebook, it is one of the
         two that post by themselves -- the live ones go first. */
      right.insertBefore(make(this.PIN_URL, this.PIN_MARK, 'Follow us on Pinterest'),
                         right.firstChild);
      right.insertBefore(make(this.YT_URL, this.YT_MARK, 'Watch us on YouTube'),
                         right.firstChild);
      /* IG button removed 6 Dec 2026 -- account disabled. See IG_URL above. */
      right.insertBefore(make(this.X_URL, this.X_MARK, 'Follow us on X'),
                         right.firstChild);
      right.insertBefore(make(this.BS_URL, this.BS_MARK, 'Follow us on Bluesky'),
                         right.firstChild);
      right.insertBefore(make(this.FB_URL, this.FB_MARK, 'Follow us on Facebook'),
                         right.firstChild);
    } catch (_) { /* never let a nav tweak break the page */ }
  },

  /* The nav search box used to be the only thing in the bar allowed to
     shrink: `.nav-search` is flex:1 with min-width:0, while `.nav-right`
     (four follow icons, Get Alerts, Sign In) is flex-shrink:0. So as the
     window narrowed, everything else held its size and the search box was
     squeezed towards nothing -- which is why it read as "the search doesn't
     work". The search itself was always fine; you just could not get at it.

     So it becomes a small round button that sits beside the icons, and
     opens out across them when you click it. The gold rim is on it in both
     states and is the same gradient the follow buttons use, so it belongs
     with them rather than looking bolted on.

     Each page writes its own <nav> and gives the input a different id
     (mainSearch, searchInput, nav-search-input, main-search), so this
     works off `.nav-search input` and never touches how a page submits. */
  compactSearchInNav() {
    try {
      const wrap = document.querySelector('.nav-search');
      if (!wrap || wrap.dataset.ebfCompact) return;
      const input = wrap.querySelector('input');
      if (!input) return;
      wrap.dataset.ebfCompact = '1';

      if (!document.getElementById('ebf-compact-search-css')) {
        const st = document.createElement('style');
        st.id = 'ebf-compact-search-css';
        st.textContent = [
          '.nav-search.ebf-cs{flex:0 0 44px;width:44px;max-width:44px;',
            'min-width:44px;position:relative;margin:0 0 0 auto;}',
          /* Anchored LEFT, so opening grows rightward ACROSS the icons.
             right:0 was the bug: pinned at its right edge it grew the other
             way, over the logo side, which is what MJ saw on every page. The
             open width is measured in JS, because a fixed 380px starting this
             close to the right edge runs off the screen. */
          '.nav-search.ebf-cs .ebf-cs-shell{position:absolute;left:0;top:50%;',
            'transform:translateY(-50%);height:40px;width:40px;border-radius:999px;',
            'display:flex;align-items:center;overflow:hidden;z-index:70;',
            'border:1px solid transparent;',
            'background:linear-gradient(#16130f,#16130f) padding-box,',
            'linear-gradient(135deg,#c78b36,#f7d891 50%,#d39a42) border-box;',
            'box-shadow:0 2px 9px rgba(186,118,40,.30),',
            'inset 0 1px rgba(255,255,255,.08);',
            'transition:width .42s cubic-bezier(.22,1,.36,1);cursor:text;}',
          '.nav-search.ebf-cs.ebf-open .ebf-cs-shell{',
            'box-shadow:0 0 0 3px rgba(216,169,79,.18),0 6px 18px rgba(0,0,0,.45);}',
          /* Closed, it is a 40px circle and the magnifier is the only thing in
             it, so it centres. The offsets below exist to sit the icon to the
             LEFT of the text once the box opens; left on while closed they
             pushed it low and right of the ring's centre. */
          '.nav-search.ebf-cs:not(.ebf-open) .ebf-cs-shell{justify-content:center;}',
          '.nav-search.ebf-cs:not(.ebf-open) .ebf-cs-shell > svg,',
          '.nav-search.ebf-cs:not(.ebf-open) .search-icon{',
            'margin-left:0 !important;margin-right:0 !important;flex:0 0 auto;}',
          /* The closed input is 0 wide but keeps 18px of padding, which still
             takes up room in the row and pushed the icon 9px left of centre. */
          '.nav-search.ebf-cs:not(.ebf-open) input{padding:0 !important;}',
          /* Two different magnifiers across the site: the homepage wraps it in
             <span class="search-icon">, while search.html drops a bare <svg>
             in at position:absolute;left:14px. Only the first was handled, so
             on the results page the icon was painted straight over the word
             "Search". Both are laid out as a normal first child now. */
          '.nav-search.ebf-cs .search-icon{position:static;transform:none;',
            'flex:0 0 40px;display:flex;align-items:center;justify-content:center;}',
          '.nav-search.ebf-cs .ebf-cs-shell > svg{position:static !important;',
            'left:auto !important;top:auto !important;transform:none !important;',
            'flex:0 0 36px;margin-left:12px;}',
          /* NOT a shrinking flex child. As a flex item it was squeezed to
             nothing in the collapsed state and re-laid-out on every frame of
             the opening, so the letters crushed into each other. Its width is
             set once, to the final width, before the shell opens -- the text
             is laid out a single time and the shell simply reveals it. */
          '.nav-search.ebf-cs input{flex:0 0 auto;min-width:0;width:0;',
            'background:transparent;border:0;box-shadow:none;padding:0 14px 0 4px;',
            'height:38px;opacity:0;pointer-events:none;',
            'transition:opacity .2s ease .16s;}',
          '.nav-search.ebf-cs.ebf-open input{opacity:1;pointer-events:auto;}',
          /* Three pages -- search, categories, alerts -- hide .nav-search
             entirely below 700px in their own CSS. That was a fair call when
             it was a full-width box that did not fit; it is not fair now that
             it is a 44px button, and it left a phone shopper on the search
             page with no search box at all. So it is shown again.
             The four follow icons go the other way on a narrow screen: they
             measured 390px of nav inside a 390px viewport, hanging off the
             right edge, which is the crowding MJ reported. Search matters
             more than a follow button on a phone, and the follow bar above
             the footer still carries all four on every page. */
          /* Open: the crossable icons go invisible, keeping their space, so
             the box never sits on top of anything readable. */
          '.nav-right.ebf-cs-stepaside .ebf-nav-x{visibility:hidden;}',
          '.nav-search.ebf-cs .ebf-cs-shell{transition:width .42s cubic-bezier(.22,1,.36,1),',
            'left .42s cubic-bezier(.22,1,.36,1),box-shadow .3s ease;}',
          /* Below 700px the bar has no room for it: measured live, the open
             box came out 54px wide on four of the five pages, which is not a
             search box, it is a slot. So on a narrow screen it leaves the bar
             when it opens and takes its own full-width row underneath --
             covering nothing, because nothing is there. */
          '@media(max-width:700px){',
            '.nav-search.ebf-cs.ebf-open .ebf-cs-shell{position:fixed;',
              'left:10px !important;right:10px;top:var(--ebf-cs-top,62px);',
              'width:auto !important;transform:none;height:44px;z-index:9000;}',
            '.nav-search.ebf-cs.ebf-open .ebf-cs-shell input{opacity:1;}',
            '.nav-search.ebf-cs{display:block !important;}',
            '.nav-right .ebf-nav-x{display:none !important;}',
          '}'
        ].join('');
        document.head.appendChild(st);
      }

      /* Wrap whatever the page already put in there -- the magnifier and the
         input -- rather than rebuilding it, so each page keeps its own
         placeholder, its own id and its own submit handler. */
      const shell = document.createElement('div');
      shell.className = 'ebf-cs-shell';
      while (wrap.firstChild) shell.appendChild(wrap.firstChild);
      wrap.appendChild(shell);
      wrap.classList.add('ebf-cs');

      /* How far right can it go before it leaves the screen? Measured at the
         moment of opening, from the circle's own left edge to whichever comes
         first: the end of the nav bar, or the window. So it covers the icons
         and stops, at any screen width, phone included -- no media query to
         get wrong and no fixed width to overflow. */
      /* Where can it grow without landing on anything?
         MJ's screenshot had the open box sitting on top of "Get Alerts": I
         was letting it run to the end of the nav bar. Measured on the live
         homepage at 1280, the circle is at 861, the four follow icons run
         905-1071, and Get Alerts starts at 1081. So the real right-hand
         boundary is Get Alerts, not the edge of the bar.

         The four icons are the one thing it may cross, and while it is open
         they are made invisible rather than covered -- their space stays
         reserved, so nothing shifts and nothing legible is hidden underneath.

         His own idea does the rest: if the room on the right is not enough,
         it opens leftward as well, from the circle outward both ways. On a
         390px phone the right side has 87px and the left has over 100, so
         both sides together are what make it usable there. */
      const edges = () => {
        const vw   = document.documentElement.clientWidth || window.innerWidth || 0;
        const nr   = document.querySelector('.nav-right');
        const bar  = wrap.closest('nav') || wrap.parentNode;
        const here = shell.getBoundingClientRect();

        let right = vw > 0 ? vw - 8 : here.right + 320;
        if (nr) {
          [...nr.children].forEach(c => {
            if (c.classList && c.classList.contains('ebf-nav-x')) return;  /* crossable */
            const b = c.getBoundingClientRect();
            if (b.width > 0 && b.left >= here.right - 1) right = Math.min(right, b.left - 10);
          });
        }

        /* Nothing to the left may be covered either, so the boundary is
           whatever visible thing ends closest to the circle. */
        let left = 8;
        [...bar.querySelectorAll('a,button,img,span')].forEach(el => {
          if (wrap.contains(el) || (nr && nr.contains(el))) return;
          const b = el.getBoundingClientRect();
          if (b.width > 0 && b.right <= here.left + 1) left = Math.max(left, b.right + 10);
        });

        return { left, right, here };
      };      const WANT = 380, FLOOR = 170;
      const NARROW = () => (document.documentElement.clientWidth || window.innerWidth || 0) <= 700;
      const place = () => {
        if (NARROW()) {
          /* Full-width row under the bar. Its top is the bar's own bottom, so
             it follows the real header height instead of a guessed number. */
          const bar = wrap.closest('nav') || wrap.parentNode;
          const bottom = Math.round(bar.getBoundingClientRect().bottom + 6);
          shell.style.setProperty('--ebf-cs-top', bottom + 'px');
          shell.style.left = '';
          shell.style.width = '';
          const vwNow = document.documentElement.clientWidth || window.innerWidth || 360;
          input.style.width = Math.max(60, vwNow - 20 - 46) + 'px';
          return;
        }
        const { left: leftLimit, right: rightLimit, here } = edges();
        const wrapLeft = wrap.getBoundingClientRect().left;
        let start = here.left;
        const roomRight = rightLimit - start;
        /* Short on the right? Take the difference out of the left, as far as
           the left boundary allows -- opening from the circle both ways. */
        if (roomRight < WANT) start = Math.max(leftLimit, start - (WANT - roomRight));
        const width = Math.max(Math.min(rightLimit - start, WANT), Math.min(FLOOR, rightLimit - leftLimit));
        shell.style.left  = Math.round(start - wrapLeft) + 'px';
        shell.style.width = Math.round(width) + 'px';
        /* 46px covers the magnifier and the right-hand padding. Set before the
           box moves, so the text is measured once at its final size. */
        input.style.width = Math.max(60, Math.round(width) - 46) + 'px';
      };
      const open = () => {
        place();
        wrap.classList.add('ebf-open');
        const nr = document.querySelector('.nav-right');
        if (nr) nr.classList.add('ebf-cs-stepaside');
        setTimeout(() => { try { input.focus(); } catch (_) {} }, 60);
      };

      /* A box with something typed in it stays open: on the results page the
         search is the thing being used, and collapsing it there would hide
         the shopper's own query from them. */
      const reset = () => {
        wrap.classList.remove('ebf-open');
        shell.style.width = '';
        shell.style.left = '';
        input.style.width = '';
        const nr = document.querySelector('.nav-right');
        if (nr) nr.classList.remove('ebf-cs-stepaside');
      };
      const close = () => { if (!input.value.trim()) reset(); };

      shell.addEventListener('click', e => {
        if (!wrap.classList.contains('ebf-open')) { e.preventDefault(); open(); }
      });
      input.addEventListener('focus', open);
      input.addEventListener('keydown', e => {
        if (e.key === 'Escape') { input.value = ''; input.blur(); reset(); }
      });
      document.addEventListener('click', e => { if (!wrap.contains(e.target)) close(); });

      /* On the results page the page's own script fills this input from the
         URL after we run, so the box was collapsing over the shopper's own
         query. Open it if there is a query either in the field or in the URL,
         and look again once the page has had its turn. */
      const hasQuery = () => {
        if (input.value.trim()) return true;
        try { return !!(new URLSearchParams(location.search).get('q') || '').trim(); }
        catch (_) { return false; }
      };
      const sync = () => {
        if (!hasQuery()) return;
        open();
      };
      sync();
      setTimeout(sync, 0);
      window.addEventListener('load', sync);
      /* Turning a phone sideways changes the room available, so an open box
         is measured again rather than keeping a width from the old width. */
      window.addEventListener('resize', () => {
        if (!wrap.classList.contains('ebf-open')) return;
        place();
      });
    } catch (_) { /* a nav tweak must never take the page down */ }
  },

  /* The nav bar only fitted at 1440 and wider. Measured on the live search
     page: 1292px of content, so at 1280 it ran 12px past the edge and clipped
     Sign In, and at 1024 it ran 268px past. The burger that rescues it only
     appears at 860, so every common laptop width was broken.

     Three steps down, giving the width back in the order the shopper misses
     it least: the follow icons first (they are also in the bar above the
     footer, on every page), then the link padding, then the word "Get" and
     the "Alerts" label, which leaves its bell. Nothing is removed that is not
     reachable somewhere else on the page.

     Lives here because all six pages carrying this nav would otherwise each
     need the same fix, and they already disagree about their breakpoints. */
  navFitsOnScreen() {
    try {
      if (document.getElementById('ebf-nav-fit')) return;
      const st = document.createElement('style');
      st.id = 'ebf-nav-fit';
      st.textContent = [
        '@media(max-width:1400px){.nav-right .ebf-nav-x{display:none !important;}}',
        '@media(max-width:1180px){',
          '.nav-link{padding-left:9px !important;padding-right:9px !important;}',
          '.nav-links{gap:0 !important;}',
        '}',
        /* Phone. Measured at 390: logo 153 + search 44 + buttons 238 +
           burger 44 came to 533px of nav in a 390px window, so search,
           categories and alerts scrolled sideways. The buttons keep their
           icons and lose their words -- targeted by structure, not by class,
           because these pages spell the same button three different ways
           (btn-signin, signin-btn, btn-alerts) and a class list would miss
           one again, which is exactly what happened at 1080. */
        '@media(max-width:700px){',
          '.nav-right a,.nav-right button{font-size:0 !important;gap:0 !important;',
            'padding-left:11px !important;padding-right:11px !important;}',
          '.nav-right a svg,.nav-right button svg{width:18px;height:18px;}',
          '.nav-logo img{height:30px !important;}',
        '}',
        '@media(max-width:1080px){',
          '.btn-alerts{font-size:0 !important;gap:0 !important;padding:9px 12px !important;}',
          '.btn-alerts svg{width:17px;height:17px;}',
          /* the bar's own side padding is the last 16px, and it buys the
             14px that still hung over the edge at 1024 */
          'nav{padding-left:16px !important;padding-right:16px !important;}',
          /* the wordmark beside the mark, which is ~100px and says what
             the mark beside it already says */
          /* .wordmark only exists on the homepage -- the other pages build
             their logo differently -- so this helps there and the gap
             between the nav's own sections covers the rest everywhere. */
          '.nav-logo .wordmark{display:none !important;}',
          'nav{gap:8px !important;}',
          '.nav-links{margin-left:0 !important;}',
        '}'
      ].join('');
      document.head.appendChild(st);
    } catch (_) { /* a nav tweak must never take the page down */ }
  },

  /* A small Contact link in the footer of every page.
     index, categories and membership carry it in their own footer markup, and
     search.html and alerts.html have no <footer> element at all, so this adds
     it wherever it is missing and leaves the rest alone. */
  contactLinkInFooter() {
    try {
      if (document.querySelector('a[href*="contact.html"]')) return;
      const anchor = document.querySelector('footer')
                  || document.getElementById('ebf-partners');
      if (!anchor) return;
      const row = document.createElement('div');
      row.className = 'ebf-contact-row';
      row.innerHTML =
        '<a href="contact.html">Contact Us</a>' +
        '<span aria-hidden="true">\u00b7</span>' +
        '<a href="privacy.html">Privacy</a>' +
        '<span aria-hidden="true">\u00b7</span>' +
        '<a href="standards.html">Our Standards</a>';
      const css = document.createElement('style');
      css.textContent =
        '.ebf-contact-row{display:flex;flex-wrap:wrap;gap:10px;justify-content:center;' +
        'align-items:center;margin:14px 0 4px;font-size:13px;color:#a89a8a;}' +
        '.ebf-contact-row a{color:#a89a8a;text-decoration:none;}' +
        '.ebf-contact-row a:hover{color:#f4d18b;text-decoration:underline;}';
      document.head.appendChild(css);
      anchor.parentNode.insertBefore(row, anchor.nextSibling);
    } catch (_) { /* a footer link must never take the page down */ }
  },

  /* The TraceMark badge in the footer of every page.
     The TraceMark symbol in our gold rather than the kit's default,
     linking to the full policy. It sits with the other
     footer links so it reads as part of the shop, not a sticker. */
  traceMarkInFooter() {
    try {
      if (document.getElementById('ebf-tracemark-badge')) return;
      const anchor = document.querySelector('.ebf-contact-row')
                  || document.querySelector('footer')
                  || document.getElementById('ebf-partners');
      if (!anchor) return;

      const css = document.createElement('style');
      css.textContent =
        '#ebf-tracemark-badge{display:flex;justify-content:center;margin:10px 0 6px;}' +
        '#ebf-tracemark-badge a{display:inline-flex;align-items:center;gap:7px;' +
          'padding:5px 12px 5px 9px;border:1px solid rgba(213,160,71,.3);border-radius:999px;' +
          'color:#a89a8a;font-size:11.5px;letter-spacing:.02em;text-decoration:none;' +
          'background:rgba(36,31,27,.6);transition:border-color .15s,color .15s;}' +
        '#ebf-tracemark-badge a:hover{border-color:rgba(244,209,139,.65);color:#f4d18b;}' +
        '#ebf-tracemark-badge svg{width:15px;height:15px;display:block;color:#e9bf72;}' +
        '#ebf-tracemark-badge b{color:#c9bfb1;font-weight:700;}';
      document.head.appendChild(css);

      const row = document.createElement('div');
      row.id = 'ebf-tracemark-badge';
      row.innerHTML =
        '<a href="ai-use-policy.html" title="Our original work policy">' +
          '<svg viewBox="0 0 32 32" role="img" aria-label="TraceMark" focusable="false">' +
            '<circle cx="16" cy="16" r="14" fill="none" stroke="currentColor" stroke-width="2"/>' +
            '<path d="M9 17c0-4 2.8-7 7-7s7 3 7 7c0 3.7-2.2 6.3-5.5 7.4M11 22c1.2 1.4 3 2.2 5 2.2 3.4 0 6.2-2.3 6.2-5.5M12 17c0-2.4 1.6-4.3 4-4.3s4 1.9 4 4.3c0 1.9-1 3.5-2.6 4.2M14.3 20.5c.5.3 1.1.5 1.7.5 1.3 0 2.3-.9 2.3-2.2" fill="none" stroke="currentColor" stroke-linecap="round" stroke-width="1.8"/>' +
            '<path d="M16 14.4v3.2m-1.6-1.6h3.2" stroke="currentColor" stroke-linecap="round" stroke-width="1.4"/>' +
          '</svg>' +
          '<span><b>Protected by TraceMark\u2122</b> \u00b7 copying and AI training prohibited</span>' +
        '</a>';
      anchor.parentNode.insertBefore(row, anchor.nextSibling);
    } catch (_) { /* a footer badge must never take the page down */ }
  },

  comingSoonLinks() {
    if (this._isSharedGiftList()) return;
    if (document.getElementById('ebf-follow')) return;
    // search.html and alerts.html have no <footer> element, so requiring one
    // meant the bar silently never appeared on two of the seven public pages.
    const footer = document.querySelector('footer');
    const partners = document.getElementById('ebf-partners');
    const anchor = footer || partners || null;

    const wrap = document.createElement('div');
    wrap.id = 'ebf-follow';
    wrap.innerHTML =
      '<div class="ebf-follow-in">' +
        '<span class="ebf-follow-k">Follow the deals</span>' +
        '<a class="ebf-follow-btn" href="' + this.FB_URL + '" target="_blank" ' +
           'rel="me noopener" aria-label="Follow Everyday Black Friday on Facebook">' +
          this.FB_MARK + '<span>EBF Daily Deals</span>' +
        '</a>' +
        '<a class="ebf-follow-btn" href="' + this.BS_URL + '" target="_blank" ' +
           'rel="me noopener" aria-label="Follow Everyday Black Friday on Bluesky">' +
          this.BS_MARK + '<span>@ebfdailydeals</span>' +
        '</a>' +
        '<a class="ebf-follow-btn" href="' + this.X_URL + '" target="_blank" ' +
           'rel="me noopener" aria-label="Follow Everyday Black Friday on X">' +
          this.X_MARK + '<span>@EBFDailyde</span>' +
        '</a>' +
        /* IG button removed 6 Dec 2026 -- account disabled. See IG_URL above. */
        '<a class="ebf-follow-btn" href="' + this.YT_URL + '" target="_blank" ' +
           'rel="me noopener" aria-label="Watch Everyday Black Friday on YouTube">' +
          this.YT_MARK + '<span>@EBFDailydeals</span>' +
        '</a>' +
        '<a class="ebf-follow-btn" href="' + this.PIN_URL + '" target="_blank" ' +
           'rel="me noopener" aria-label="Follow Everyday Black Friday on Pinterest">' +
          this.PIN_MARK + '<span>@ebfdailydeals</span>' +
        '</a>' +
        '<span class="ebf-follow-note">New price drops posted every day.</span>' +
      '</div>';

    if (!document.getElementById('ebf-follow-css')) {
      const st = document.createElement('style');
      st.id = 'ebf-follow-css';
      st.textContent =
        '#ebf-follow{border-top:1px solid rgba(214,166,92,.28);' +
          'background:linear-gradient(180deg,rgba(214,166,92,.10),rgba(214,166,92,.03));' +
          'padding:26px 20px;}' +
        '.ebf-follow-in{max-width:1360px;margin:0 auto;display:flex;align-items:center;' +
          'justify-content:center;gap:16px;flex-wrap:wrap;text-align:center;}' +
        '.ebf-follow-k{font-size:17px;font-weight:800;color:#f2e6cf;letter-spacing:.01em;}' +
        /* The site\'s own primary button style, so this reads as a real
           call to action rather than a note in the small print. */
        '.ebf-follow-btn{display:inline-flex;align-items:center;gap:8px;cursor:pointer;' +
          'font:inherit;font-size:15px;font-weight:800;color:#1a1308;text-decoration:none;' +
          'background:linear-gradient(110deg,#c78b36,#f7d891 48%,#d39a42);' +
          'border:none;border-radius:999px;padding:12px 26px;' +
          'box-shadow:0 3px 14px rgba(186,118,40,.30),inset 0 1px rgba(255,255,255,.5);' +
          'transition:filter .15s,transform .15s;}' +
        '.ebf-follow-btn:hover{filter:brightness(1.07);transform:translateY(-1px);}' +
        '.ebf-follow-ico{width:15px;height:15px;display:block;}' +
        '.ebf-follow-note{font-size:13.5px;color:#a89b87;}' +
        '@media(max-width:560px){.ebf-follow-in{flex-direction:column;gap:12px;}' +
          '.ebf-follow-k{font-size:16px;}}';
      document.head.appendChild(st);
    }

    if (anchor && anchor.parentNode) {
      anchor.parentNode.insertBefore(wrap, anchor);
    } else {
      document.body.appendChild(wrap);
    }
  },

  /* A guest opening a shared gift list is not a shopper browsing the site.
   * They followed a link from a relative to claim one present. Dropping the
   * partners chain and the follow-us bar onto that page buried the list under
   * the shop's own marketing while it was still loading -- which is most of
   * why the shared view looked broken rather than slow. */
  _isSharedGiftList() {
    try {
      return /\/plans\//.test(location.pathname) &&
             new URLSearchParams(location.search).has('s');
    } catch (e) { return false; }
  },

  partnersStrip() {
    // Claim the slot synchronously. Checking again after an await is too late
    // if two callers got here first.
    if (this._isSharedGiftList()) return;
    if (this._partnersStarted || document.getElementById('ebf-partners')) return;
    this._partnersStarted = true;
    Promise.all([
      EBF.fetchCatalog(),
      fetch('/data/offers.json').then(r => r.ok ? r.json() : []).catch(() => [])
    ])
      .then(([all, offers]) => {
        if (!all || !all.length) return;
        const counts = {};
        all.forEach(p => { if (p.store) counts[p.store] = (counts[p.store] || 0) + 1; });

        // A partner we carry products from, biggest range first.
        const partners = Object.keys(counts)
          .sort((a, b) => counts[b] - counts[a])
          .map(s => ({ name: s, n: counts[s],
                       // "/search" not "search.html": the site moved to
                       // extensionless URLs and search.html now answers 308,
                       // so every partner chip was costing a redirect hop.
                       href: '/search?store=' + encodeURIComponent(s) }));

        /* Stores that pay us but send no product feed used to be invisible
           here, because this list was built from the product file alone. CJ
           confirmed in writing that several of our advertisers publish
           promotional links only, so "has no products" does not mean "is not
           a partner" -- Trampoline Parts, Tenergy, Swan & Edgar and
           SilverRushStyle are all approved and all earn. They are listed too
           now, pointing at the department carrying their offer.

           Matched loosely on purpose: the catalogue says "Perfumania.com" and
           "zChocolat.com" where the offer file says "Perfumania" and
           "zChocolat", and listing both would put each of them up twice. */
        const key = v => String(v).toLowerCase().replace(/\.com\b/g, '').replace(/[^a-z0-9]/g, '');
        const seen = new Set(partners.map(p => key(p.name)));
        const today = new Date().toISOString().slice(0, 10);
        (offers || []).forEach(o => {
          if (!o || !o.store || !o.category) return;
          if (o.ends && o.ends < today) return;
          if (seen.has(key(o.store))) return;
          seen.add(key(o.store));
          /* Was '/deals/' + o.category + '/'. That assumed every department
             has a hub page, and build-department-hubs.py only builds one for
             departments with at least MIN_ITEMS products. "services" has 11,
             so it has no hub -- and this strip was putting a link to a 404 on
             the homepage. Found 6 Dec 2026 by walking the live site; every
             static check passed it, because the href is built in JavaScript
             and the page it points at was never supposed to exist.

             /search?cat= always exists and shows that department's products,
             so it cannot rot when a department grows past the threshold or
             falls back under it. */
          partners.push({ name: o.store, n: null,
                          href: '/search?cat=' + encodeURIComponent(o.category) });
        });

        /* MJ, night of 20 Dec: "the golden chain, it's meant to be also
           Amazon and eBay. I don't know where they are ... it's a rule from
           eBay that you have to write their logo somewhere on the site."

           They were missing because this strip is built from the product
           file, and neither sells through it: Amazon is read live from its
           own feed and eBay's listings come from EPN picks. So both are
           named here rather than waiting for data that will never arrive.

           They appear as NAMES in our own type, not as logo pictures, and
           that is deliberate. EPN's rules require their exact Creative
           Gallery file used whole -- no cropping, no recolouring, no
           resizing to match a row -- and suspend accounts over it; Amazon's
           operating agreement restricts its mark the same way. We hold
           neither file. Setting a name in our own type infringes nothing,
           and a drawn or cropped copy would be a legal problem rather than
           a design one. Drop the official files in as
           EBF.PARTNER_LOGOS entries and they will be used automatically --
           see claude/partners-chain-what-it-needs-9-dec.md. */
        const named = key => partners.some(p => key(p.name) === key);
        const k = v => String(v).toLowerCase().replace(/[^a-z0-9]/g, '');
        if (!partners.some(p => k(p.name) === 'amazon')) {
          partners.push({ name: 'Amazon', n: null, href: '/search?store=Amazon' });
        }
        if (!partners.some(p => k(p.name) === 'ebay')) {
          partners.push({ name: 'eBay', n: null, href: '' });
        }

        const stores = partners;
        if (!stores.length) return;

        if (!document.getElementById('ebf-partners-css')) {
          const st = document.createElement('style');
          st.id = 'ebf-partners-css';
          st.textContent =
            '#ebf-partners{border-top:1px solid rgba(139,99,47,.35);padding:30px 24px 34px;' +
            'background:linear-gradient(180deg,rgba(26,21,16,.55),rgba(16,15,14,.9));}' +
            '#ebf-partners .pt-inner{max-width:1180px;margin:0 auto;text-align:center;}' +
            "#ebf-partners h2{font-family:'Playfair Display',Georgia,serif;font-size:19px;" +
            'font-weight:600;color:#f3e6cf;margin:0 0 4px;letter-spacing:.01em;}' +
            '#ebf-partners p{color:#9d9078;font-size:13px;margin:0 0 18px;}' +
            '#ebf-partners .pt-row{overflow:hidden;-webkit-mask-image:linear-gradient(90deg,transparent,#000 7%,#000 93%,transparent);'+
            'mask-image:linear-gradient(90deg,transparent,#000 7%,#000 93%,transparent);}' +
            '#ebf-partners .pt-track{display:flex;align-items:center;width:max-content;'+
            'animation:pt-roll 78s linear infinite;}' +
            '#ebf-partners .pt-row:hover .pt-track{animation-play-state:paused;}' +
            '@keyframes pt-roll{from{transform:translateX(0)}to{transform:translateX(-50%)}}' +
                        /* The chain is a photograph, not CSS. MJ made the render; this
               is one measured period of it (672px in the original, shipped
               at 2x), cut so it tiles with no visible join -- the seam sits
               in flat oval glass and is cross-faded, and it measures LESS
               different than two ordinary neighbouring columns. The EBF
               seal is part of the metal, at the size he asked to keep. */
            '#ebf-partners .pt-unit{position:relative;display:block;flex:0 0 auto;'+
            'width:247px;height:120px;background-image:url(/assets/partner-chain.png);'+
            'background-size:247px 120px;background-repeat:repeat-x;'+
            /* brings the oval centre from 204/206 of the tile to the middle */
            'background-position-x:-121px;}' +
            '#ebf-partners .pt-unit > a{position:absolute;inset:0;display:flex;'+
            'align-items:center;justify-content:center;gap:6px;padding:0 44px;'+
            'text-decoration:none;color:#f2e6cd;text-align:center;}' +
            /* Some partners only publish a JPEG, which has no transparency,
               so their logo arrived as a hard white rectangle on the dark
               glass. A small rounded ivory plate under every logo makes
               that read as deliberate instead of broken, and keeps the
               ones that DO have transparency legible on the same dark
               background. */
            '#ebf-partners .pt-logo{max-height:34px;max-width:138px;width:auto;height:auto;'+
            'object-fit:contain;display:block;background:rgba(253,250,244,.93);'+
            'border-radius:8px;padding:5px 9px;box-shadow:0 1px 6px rgba(0,0,0,.35),'+
            'inset 0 0 0 1px rgba(201,162,77,.3);}' +
            '#ebf-partners .pt-name{font-family:\'Playfair Display\',Georgia,serif;'+
            'font-size:15px;line-height:1.15;color:#f4e8ce;letter-spacing:.2px;'+
            'display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;'+
            'overflow:hidden;max-width:150px;}' +
            '@media(prefers-reduced-motion:reduce){#ebf-partners .pt-track{animation:none;'+
            'flex-wrap:wrap;width:auto;justify-content:center;}}' +
            /* The plate used to be drawn here: a dark gradient, a border and
               a radius on every <a>. That is what was covering the chain --
               the metal loaded fine underneath it. The oval IS the plate
               now, so the link itself carries no background at all. */
            '#ebf-partners a{background:none;border:0;box-shadow:none;padding:0;'+
            'border-radius:0;}' +
            '#ebf-partners .pt-unit > a:hover .pt-logo,'+
            '#ebf-partners .pt-unit > a:hover .pt-name{transform:scale(1.05);}' +
            '#ebf-partners .pt-logo,#ebf-partners .pt-name{transition:transform .18s;}' +
            "#ebf-partners .pt-n{font-family:'DM Sans',system-ui,sans-serif;color:#c6b797;" +
            'font-weight:500;font-size:11.5px;letter-spacing:0;}' +
            '#ebf-partners .pt-offer{font-family:\'DM Sans\',system-ui,sans-serif;'+
            'color:#e3bf79;font-weight:600;font-size:10.5px;letter-spacing:.08em;'+
            'text-transform:uppercase;}';
          document.head.appendChild(st);
        }

        const esc = v => String(v).replace(/[&<>"']/g,
          c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

        const sec = document.createElement('section');
        sec.id = 'ebf-partners';
        sec.innerHTML =
          '<div class="pt-inner"><h2>Our proud partners</h2>' +
          '<p>Every store we work with directly. Open one to see all of its deals.</p>' +
          /* MJ, on the call: "a nice golden square... with a picture of EBF
             and the company. And again EBF, like a chain." So it is one line
             that keeps moving: a glowing gold link, EBF beside a partner,
             another link, EBF beside the next partner, round and round.
             The row is printed twice and the track travels exactly half its
             width, which is what makes the loop seamless.
             A partner shows its real logo file when we hold one and its name
             in our own type when we do not. Nothing is drawn: MJ's rule, and
             a redrawn logo is a trademark problem rather than a design one. */
          '<div class="pt-row"><div class="pt-track">' +
          [0, 1].map(pass => stores.map(s =>
            '<span class="pt-unit" aria-hidden="' + (pass ? 'true' : 'false') + '">' +
              /* A partner we must NAME but have nowhere to send anyone renders as
                 text. This strip promises "Open one to see all of its deals", and
                 eBay's chip pointed at /search?store=eBay, which matches 0 rows in
                 catalog.json, products.json and amazon-partners.json alike -- eBay
                 reaches the site only as EPN picks embedded on 30 shelf pages,
                 never as a row the search can filter. The name still has to appear
                 (EPN's rules, and MJ on 20 Dec: "it's a rule from eBay that you
                 have to write their logo somewhere on the site"), so the name stays
                 and only the promise goes. Give it an href the day an eBay page
                 exists and it is a link again, with no other change. */
              (s.href
                ? '<a href="' + esc(s.href) + '"' + (pass ? ' tabindex="-1"' : '') + '>'
                : '<span class="pt-dead">') +
                (EBF.PARTNER_LOGOS && EBF.PARTNER_LOGOS[s.name]
                  ? '<img class="pt-logo" src="' + esc(EBF.PARTNER_LOGOS[s.name]) +
                    '" alt="' + esc(s.name) + '" decoding="async"' +
                    ' onerror="this.replaceWith(document.createTextNode(this.alt))">'
                  : '<span class="pt-name">' + esc(s.name) + '</span>' +
                    (s.n === null
                      ? '<span class="pt-offer">offers</span>'
                      : '<span class="pt-n">' + s.n + '</span>')) +
              (s.href ? '</a>' : '</span>') +
            '</span>').join('')).join('') +
          '</div></div></div>';

        const foot = document.querySelector('footer');
        if (foot && foot.parentNode) foot.parentNode.insertBefore(sec, foot);
        else document.body.appendChild(sec);
      });
  },

  init() {
    /* shared.js auto-calls init() at the bottom of this file, and six pages
       also call EBF.init() themselves -- so init ran TWICE on most pages.
       partnersStrip() starts an async fetch, so its "already there?" guard
       passed on both runs before either had inserted anything, and the
       "Our proud partners" strip rendered twice on the page. */
    if (this._inited) return;
    this._inited = true;
    // show any cached user immediately for snappy UI
    this.updateAuthUI(this.getUser());
    // handle a fresh Google redirect, otherwise refresh the stored session
    this.handleAuthRedirect().then(handled => { if (!handled && this.getSession()) this.loadSbUser(); });
    // load announcement
    this.loadAnnouncement();
    this.followButtonInNav();
    this.compactSearchInNav();
    this.contactLinkInFooter();
    this.traceMarkInFooter();
    this.navFitsOnScreen();
    /* Chrome can retire a push subscription on its own and hand the service
       worker a replacement. Listen on every page, not just the alerts page,
       or a shopper whose subscription rotated would go quiet without either
       of us knowing. */
    this.watchPushResubscribe();
    // the partner strip at the foot of every page
    this.partnersStrip();
    this.comingSoonLinks();
    // inject toast animation CSS
    if (!document.getElementById('ebf-anim-css')) {
      const s = document.createElement('style');
      s.id = 'ebf-anim-css';
      s.textContent = '@keyframes ebfSlideIn{from{transform:translateX(100%);opacity:0}to{transform:translateX(0);opacity:1}} .nav-avatar{width:28px;height:28px;border-radius:50%;object-fit:cover;border:2px solid #e6b65a;}';
      document.head.appendChild(s);
    }
  }
});
const EBF = window.EBF;

// Auto-init when DOM is ready
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', () => EBF.init());
} else {
  EBF.init();
}

/* auto-update footer copyright year */
document.addEventListener('DOMContentLoaded',function(){try{document.querySelectorAll('.js-year').forEach(function(e){e.textContent=new Date().getFullYear();});}catch(_){}} );


/* ══════════════════════════════════════════════════════════════
   MOBILE NAVIGATION — builds the phone menu on every page.
   Runs from the shared script so no page markup changes: it reads
   each page's own nav links (keeping that page's "active" state)
   and puts them in a drawer behind a menu button. Styles live in
   css/stage.css under MOBILE NAVIGATION; above 900px nothing here
   is visible and the desktop bar is untouched.
   ══════════════════════════════════════════════════════════════ */
(function () {
  function buildMobileNav() {
    var nav = document.querySelector('nav');
    if (!nav || nav.querySelector('.nav-burger')) return;

    var sources = nav.querySelectorAll('.nav-links a, .btn-alerts');
    if (!sources.length) return;

    var drawer = document.createElement('div');
    drawer.className = 'nav-drawer';
    drawer.id = 'navDrawer';
    Array.prototype.forEach.call(sources, function (a) {
      var copy = a.cloneNode(true);
      copy.removeAttribute('id');
      copy.className = a.classList.contains('active') ? 'active' : '';
      drawer.appendChild(copy);
    });

    var burger = document.createElement('button');
    burger.type = 'button';
    burger.className = 'nav-burger';
    burger.setAttribute('aria-label', 'Menu');
    burger.setAttribute('aria-expanded', 'false');
    burger.setAttribute('aria-controls', 'navDrawer');
    burger.innerHTML = '<span><span class="bar"></span><span class="bar"></span><span class="bar"></span></span>';

    function setOpen(open) {
      drawer.classList.toggle('open', open);
      burger.setAttribute('aria-expanded', open ? 'true' : 'false');
    }
    burger.addEventListener('click', function (e) {
      e.stopPropagation();
      setOpen(burger.getAttribute('aria-expanded') !== 'true');
    });
    drawer.addEventListener('click', function (e) {
      if (e.target.closest('a')) setOpen(false);
    });
    document.addEventListener('click', function (e) {
      if (!drawer.contains(e.target) && !burger.contains(e.target)) setOpen(false);
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') setOpen(false);
    });
    window.addEventListener('resize', function () {
      if (window.innerWidth > 900) setOpen(false);
    });

    nav.appendChild(burger);
    document.body.appendChild(drawer);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', buildMobileNav);
  } else {
    buildMobileNav();
  }
})();

/* ══════════════════════════════════════════════════════════════
   INSTALL TO DESKTOP — "Keep EBF one click away"
   Adds the manifest link, registers the service worker, and shows
   the install card when the browser offers it. Nothing is shown to
   people who already installed, who dismissed it, or whose browser
   does not support installing. Runs from the shared script so no
   page markup changes.
   ══════════════════════════════════════════════════════════════ */
(function () {
  var DISMISSED = 'ebf_install_dismissed';
  var deferred = null;

  function head(tag, attrs) {
    var el = document.createElement(tag);
    Object.keys(attrs).forEach(function (k) { el.setAttribute(k, attrs[k]); });
    document.head.appendChild(el);
    return el;
  }

  if (!document.querySelector('link[rel="manifest"]')) {
    head('link', { rel: 'manifest', href: '/manifest.webmanifest' });
  }
  if (!document.querySelector('meta[name="theme-color"]')) {
    head('meta', { name: 'theme-color', content: '#0f0c08' });
  }
  head('link', { rel: 'apple-touch-icon', href: '/assets/icon-192.png' });

  if ('serviceWorker' in navigator) {
    window.addEventListener('load', function () {
      navigator.serviceWorker.register('/sw.js').catch(function () { /* install prompt simply won't appear */ });
    });
  }

  function alreadyInstalled() {
    return window.matchMedia('(display-mode: standalone)').matches ||
           window.navigator.standalone === true;
  }

  function card() {
    var el = document.createElement('div');
    el.className = 'ebf-install';
    el.setAttribute('role', 'dialog');
    el.setAttribute('aria-label', 'Add EBF Daily Deals to your desktop');
    el.innerHTML =
      '<h4>Keep EBF one click away</h4>' +
      '<p>The best prices go in hours. Don’t go looking for them — we’ll be right there on your desktop.</p>' +
      '<div class="ebf-install-row">' +
        '<button type="button" class="ebf-install-go">Add to desktop</button>' +
        '<button type="button" class="ebf-install-no">Not now</button>' +
      '</div>';
    document.body.appendChild(el);
    requestAnimationFrame(function () { el.classList.add('show'); });

    el.querySelector('.ebf-install-no').addEventListener('click', function () {
      try { localStorage.setItem(DISMISSED, '1'); } catch (e) {}
      el.classList.remove('show');
      setTimeout(function () { el.remove(); }, 300);
    });
    el.querySelector('.ebf-install-go').addEventListener('click', function () {
      el.classList.remove('show');
      setTimeout(function () { el.remove(); }, 300);
      if (!deferred) return;
      deferred.prompt();
      deferred.userChoice.finally(function () {
        try { localStorage.setItem(DISMISSED, '1'); } catch (e) {}
        deferred = null;
      });
    });
  }

  window.addEventListener('beforeinstallprompt', function (e) {
    e.preventDefault();
    deferred = e;
    var dismissed = false;
    try { dismissed = localStorage.getItem(DISMISSED) === '1'; } catch (err) {}
    if (dismissed || alreadyInstalled()) return;
    /* let the page settle first — an offer in the first second reads as a pop-up */
    setTimeout(function () { if (deferred) card(); }, 2500);
  });

  window.addEventListener('appinstalled', function () {
    try { localStorage.setItem(DISMISSED, '1'); } catch (e) {}
    deferred = null;
  });

  /* Permanent way back in, for anyone who said "not now". */
  window.EBF = window.EBF || {};
  window.EBF.promptInstall = function () {
    if (deferred) { deferred.prompt(); return true; }
    return false;
  };
})();

/* ------------------------------------------------------------------
   AMAZON BAND
   Appends one wide Amazon band under the results on search.html.
   Done from here, with no HTML edit, so it can't collide with Codex.
   Watches #deals-grid instead of being called by renderDeals(), because
   renderDeals lives in search.html and we don't want to touch that file.
   ------------------------------------------------------------------ */
(function amazonBand(){
  // Cloudflare Pages serves this page as /search, not /search.html,
  // so both spellings have to match.
  if(!/(^|\/)search(\.html)?$/.test(location.pathname)) return;

  var urls = {};          // slug -> tagged Amazon search url
  var ebay = {};          // slug -> tagged eBay search url
  var names = {};         // slug -> department name
  var tag = '';
  var band = null;

  function esc(v){
    return String(v).replace(/[&<>"']/g, function(c){
      return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];
    });
  }

  function currentCat(){
    // syncURL() keeps ?cat= current on every filter change
    var p = new URLSearchParams(location.search);
    var c = p.get('cat');
    return (c && (urls[c] || ebay[c])) ? c : '';
  }

  function build(){
    var pag = document.getElementById('pagination');
    if(!pag || !pag.parentNode) return null;
    var el = document.createElement('section');
    el.className = 'ebf-amz-band';
    el.hidden = true;
    pag.parentNode.insertBefore(el, pag.nextSibling);
    return el;
  }

  function paint(){
    if(!band) band = build();
    if(!band) return;

    /* This band is the ONLY place a department page sends a shopper out to
       a retailer. It sits under our own products on purpose: a click on a
       category used to jump straight to Amazon, which lost the visitor at
       the first click. Both retailers we earn from go here together. */
    var slug = currentCat();
    var amzHref = slug ? urls[slug]
                : (tag ? 'https://www.amazon.com/deals?tag=' + encodeURIComponent(tag) : '');
    var ebyHref = slug ? ebay[slug] : '';
    if(!amzHref && !ebyHref){ band.hidden = true; return; }

    var label = slug ? (names[slug] || slug) : '';
    var head  = label ? 'More ' + esc(label) + ' from our partner stores'
                      : 'More deals from our partner stores';
    var sub   = 'Prices on these are shown by the retailer, not by us.';

    var links = '';
    if(amzHref){
      links += '<a class="ebf-amz-go" href="' + esc(amzHref) + '" target="_blank" ' +
        'rel="sponsored nofollow noopener">' +
        (label ? 'All ' + esc(label) + ' on Amazon' : 'Browse Amazon deals') + ' →</a>';
    }
    if(ebyHref){
      links += '<a class="ebf-amz-go" href="' + esc(ebyHref) + '" target="_blank" ' +
        'rel="sponsored nofollow noopener">' +
        (label ? 'All ' + esc(label) + ' on eBay' : 'Browse eBay deals') + ' →</a>';
    }

    band.innerHTML =
      '<div class="ebf-amz-copy"><h3>' + head + '</h3><p>' + sub + '</p></div>' +
      '<div class="ebf-amz-links">' + links + '</div>' +
      '<p class="ebf-amz-note">As an Amazon Associate we may earn from qualifying purchases.</p>';
    band.hidden = false;
  }

  function start(){
    var grid = document.getElementById('deals-grid');
    if(grid && window.MutationObserver){
      new MutationObserver(paint).observe(grid, { childList:true });
    }
    window.addEventListener('popstate', paint);
    paint();
  }

  Promise.all([
    fetch('/data/amazon-categories.json').then(function(r){ return r.ok ? r.json() : []; }).catch(function(){ return []; }),
    fetch('/data/config.json').then(function(r){ return r.ok ? r.json() : null; }).catch(function(){ return null; }),
    fetch('/data/ebay-categories.json').then(function(r){ return r.ok ? r.json() : []; }).catch(function(){ return []; })
  ]).then(function(res){
    (res[0] || []).forEach(function(x){ if(x && x.category && x.url) urls[x.category] = x.url; });
    (res[2] || []).forEach(function(x){ if(x && x.category && x.url) ebay[x.category] = x.url; });
    tag = (res[1] && res[1].site && res[1].site.affiliate_tag) || '';
    var cats = (window.EBF_CATALOG && window.EBF_CATALOG.cats) || [];
    cats.forEach(function(c){ names[c.slug] = c.name; });
    if(document.readyState === 'loading'){
      document.addEventListener('DOMContentLoaded', start);
    } else { start(); }
  });
})();

/* ------------------------------------------------------------------
   PARTNER OFFER CARDS
   Renders the offers in data/offers.json above the product grid on a
   department page. Done from here so search.html is never edited.
   If a department has offers but no products, the grid's own "no
   matching deals" block is hidden - the page is not empty, it just
   has offers rather than products in it.
   ------------------------------------------------------------------ */
(function offerCards(){
  if(!/(^|\/)search(\.html)?$/.test(location.pathname)) return;

  var offers = [], host = null;

  function esc(v){
    return String(v).replace(/[&<>"']/g, function(c){
      return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];
    });
  }

  function currentCat(){
    return new URLSearchParams(location.search).get('cat') || '';
  }

  function card(o){
    return '<div class="ebf-offer">' +
      '<div class="ebf-offer-store">' + esc(o.store) + '</div>' +
      '<h3>' + esc(o.headline) + '</h3>' +
      '<p>' + esc(o.blurb) + '</p>' +
      '<a class="ebf-offer-go" href="' + esc(o.url) + '" target="_blank" ' +
        'rel="sponsored nofollow noopener">' + esc(o.cta) + ' →</a>' +
    '</div>';
  }

  // An offer with an "ends" date stops showing itself the day after. Until
  // 2 Dec 2026 nothing here had an end date, so a Perfumania card went on
  // saying "their Black Friday sale is live now" into December, pointing at a
  // link CJ had already retired. A date in the file is cheaper than
  // remembering.
  function live(o){
    if(!o.ends) return true;                 // no date given means evergreen
    var t = Date.parse(o.ends + 'T23:59:59Z');
    return isNaN(t) ? true : Date.now() <= t;
  }

  function paint(){
    var grid = document.getElementById('deals-grid');
    if(!grid) return;
    var cat = currentCat();
    // No category chosen means the shopper is browsing or searching
    // everything, and a wall of partner offers there would be noise.
    var mine = cat ? offers.filter(function(o){
      return o.category === cat && live(o);
    }) : [];

    if(!host){
      host = document.createElement('section');
      host.className = 'ebf-offers';
      grid.parentNode.insertBefore(host, grid);
    }
    if(!mine.length){ host.hidden = true; return; }

    host.innerHTML =
      '<div class="ebf-offers-head"><h2>Offers from our partners</h2>' +
      '<span>' + mine.length + (mine.length === 1 ? ' offer' : ' offers') + '</span></div>' +
      '<div class="ebf-offer-grid">' + mine.map(card).join('') + '</div>' +
      '<p class="ebf-offer-note">These stores sell plans and subscriptions rather than ' +
      'single products, so prices are shown on their own site.</p>';
    host.hidden = false;

    // the department has something in it, so don't tell the shopper it's empty
    var empty = grid.querySelector('.empty');
    if(empty) empty.style.display = 'none';

    // the breadcrumb counts products only, so a department made entirely of
    // offers announced itself as "0 products" right above three offers
    var crumb = document.getElementById('results-crumb');
    if(crumb && /\b0 products?\b/.test(crumb.innerHTML)){
      crumb.innerHTML = crumb.innerHTML.replace(
        /\b0 products?\b/,
        mine.length + (mine.length === 1 ? ' offer' : ' offers'));
    }
  }

  fetch('/data/offers.json')
    .then(function(r){ return r.ok ? r.json() : []; })
    .catch(function(){ return []; })
    .then(function(list){
      offers = list || [];
      if(!offers.length) return;
      function start(){
        var grid = document.getElementById('deals-grid');
        if(grid && window.MutationObserver){
          new MutationObserver(paint).observe(grid, { childList:true });
        }
        window.addEventListener('popstate', paint);
        paint();
      }
      if(document.readyState === 'loading'){
        document.addEventListener('DOMContentLoaded', start);
      } else { start(); }
    });
})();

/* ------------------------------------------------------------------
   TODAY'S DEALS (homepage)
   Two strips built from data/products.json: the biggest real discounts,
   and the useful things under $25 - MJ's point that a visitor who buys
   three small useful items is worth more than one who buys nothing.

   Everything here has a photograph and a price we are licensed to show.
   No Amazon product appears: Amazon prices and photos may only come
   from the Product Advertising API, and we do not have it yet.
   ------------------------------------------------------------------ */
(function todaysDeals(){
  var host = document.getElementById('todays-deals');
  if(!host) return;

  function esc(v){
    return String(v).replace(/[&<>"']/g, function(c){
      return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];
    });
  }
  function money(n){ return '$' + Number(n).toFixed(2).replace(/\.00$/, ''); }

  function card(p){
    var off = p.discount ? '<span class="ebf-tc-off">' + p.discount + '% OFF</span>' : '';
    var was = (p.original_price && p.original_price > p.price)
      ? '<span class="ebf-tc-was">' + money(p.original_price) + '</span>' : '';
    return '<a class="ebf-tc" href="' + esc(p.affiliate_url) + '" target="_blank" ' +
             'rel="sponsored nofollow noopener">' +
      '<div class="ebf-tc-img">' + off +
        '<img src="' + esc(p.image) + '" alt="' + esc(p.title) + '" loading="lazy" ' +
        'onerror="this.closest(\'.ebf-tc\').style.display=\'none\'">' +
      '</div>' +
      '<div class="ebf-tc-body">' +
        '<div class="ebf-tc-name">' + esc(p.title) + '</div>' +
        '<div class="ebf-tc-store">' + esc(p.store) + '</div>' +
        '<div class="ebf-tc-price"><span class="ebf-tc-now">' + money(p.price) + '</span>' + was + '</div>' +
      '</div></a>';
  }

  function strip(title, note, link, items){
    if(!items.length) return '';
    return '<section class="ebf-today">' +
      '<div class="ebf-today-head"><h2>' + esc(title) + '</h2><p>' + esc(note) + '</p>' +
      '<a href="' + link + '">See all →</a></div>' +
      '<div class="ebf-today-grid">' + items.map(card).join('') + '</div>' +
    '</section>';
  }

  /* one product per store before repeating a store, so one supplier
     cannot take over the row */
  function spread(list, n){
    var seen = {}, out = [], leftovers = [];
    list.forEach(function(p){
      if(out.length < n && !seen[p.store]){ seen[p.store] = 1; out.push(p); }
      else leftovers.push(p);
    });
    return out.concat(leftovers).slice(0, n);
  }

  EBF.fetchCatalog()
    .then(function(all){
      if(!all || !all.length) return;
      // This strip sits on the homepage, so it takes the shop-window view of
      // the catalogue rather than the whole of it. See frontPageSafe() in
      // supabase-client.js for what that leaves out, and why.
      if(window.EBF && typeof window.EBF.frontPageSafe === 'function'){
        all = window.EBF.frontPageSafe(all);
      }

      var discounted = all.filter(function(p){ return p.discount && p.discount >= 15; })
                          .sort(function(a,b){ return b.discount - a.discount; });

      var cheap = all.filter(function(p){ return p.price > 0 && p.price <= 25; })
                     .sort(function(a,b){
                       return (b.discount || 0) - (a.discount || 0) || a.price - b.price;
                     });

      host.innerHTML =
        strip('Today’s biggest savings',
              'Real prices from our partner stores, updated through the day.',
              'search.html?sort=discount', spread(discounted, 10)) +
        strip('Useful things under $25',
              'The small stuff worth adding to any order.',
              'search.html', spread(cheap, 10));
      host.hidden = false;
    });
})();

/* ============================================================
   Price notes: "lowest we've recorded", from our own records only
   ------------------------------------------------------------
   data/price-history.json has been filling up on every refresh run for a
   while and nothing on the site ever showed it to a visitor. This is the
   one feature camelcamelcamel is built on, and DealNews's credibility is
   the same thing in words ("lowest price we could find").

   Two hard rules, because a wrong price claim is worse than no claim:

   1. Every number here is a price WE recorded ourselves, on a date we
      recorded it. Nothing is estimated, inferred, or taken from a store's
      own "was" price. The wording always says "we've recorded" so a
      shopper knows exactly what the claim covers -- our window, not all
      of time, and not the whole internet.

   2. Fewer than two separate days of history means we know nothing yet, so
      we print nothing. Tracking only began recently, so for the first days
      no card will show a note at all. That is correct, not broken: the
      notes switch themselves on, product by product, as real history
      accumulates. Do not "fix" this by loosening the check.

   Painted by a MutationObserver rather than by editing dealCard and the
   other card builders. Cards get rendered from a dozen places on this site
   and the last time a change had to be made in every one of them, five of
   the seven got edited and the price alerts went blind to 340 products.
   One observer covers every render path, present and future.
   ============================================================ */
(function () {
  var hist = null;          /* id -> {first,last,lo,hi,points} */
  var loaded = false;

  function fmt(n) { return '$' + Number(n).toFixed(2); }

  function shortDate(iso) {
    var p = String(iso || '').split('-');
    if (p.length < 3) return '';
    var m = ['Jan','Feb','Mar','Apr','May','Jun',
             'Jul','Aug','Sep','Oct','Nov','Dec'][Number(p[1]) - 1];
    return m ? m + ' ' + Number(p[2]) : '';
  }

  /* The note for one product, or '' when we can't say anything true. */
  function noteFor(id, price) {
    if (!hist || !id || !(price > 0)) return '';
    var h = hist[id];
    if (!h || !Array.isArray(h.points)) return '';

    /* Distinct days, not raw points -- several readings on one day is still
       one day of knowledge. */
    var days = {}, i;
    for (i = 0; i < h.points.length; i++) days[h.points[i][0]] = 1;
    if (Object.keys(days).length < 2) return '';

    var lo = Array.isArray(h.lo) ? Number(h.lo[0]) : NaN;
    var loOn = Array.isArray(h.lo) ? h.lo[1] : '';

    /* At or below the lowest we ever logged. Half a cent of slack so a
       rounding difference doesn't hide a genuine match. */
    if (isFinite(lo) && price <= lo + 0.005) {
      var since = shortDate(h.first);
      return 'Lowest price we\'ve recorded' + (since ? ' since ' + since : '');
    }

    /* Otherwise: cheaper than the last price we logged before today. */
    var prev = null;
    for (i = h.points.length - 1; i >= 0; i--) {
      if (h.points[i][0] !== h.last) { prev = h.points[i]; break; }
    }
    if (prev) {
      var was = Number(prev[1]);
      if (isFinite(was) && was - price >= 1) {
        var on = shortDate(prev[0]);
        return 'Down ' + fmt(was - price) + ' from the ' + fmt(was) +
               ' we recorded' + (on ? ' on ' + on : '');
      }
    }

    /* Mention the low only when it is genuinely below today's price. */
    if (isFinite(lo) && lo < price) {
      var loDay = shortDate(loOn);
      return 'We\'ve seen it as low as ' + fmt(lo) +
             (loDay ? ' on ' + loDay : '');
    }
    return '';
  }

  function style() {
    if (document.getElementById('ebf-price-note-css')) return;
    var s = document.createElement('style');
    s.id = 'ebf-price-note-css';
    s.textContent =
      '.ebf-price-note{display:block;margin-top:4px;font-size:12px;' +
      'line-height:1.35;color:#6b6b6b;font-weight:600;}' +
      '.ebf-price-note.low{color:#1a7f4b;}' +
      '@media (prefers-color-scheme:dark){.ebf-price-note{color:#9a9a9a;}' +
      '.ebf-price-note.low{color:#4fc98a;}}';
    document.head.appendChild(s);
  }

  /* Price shown on the card, so the note can never contradict it. */
  function shownPrice(card) {
    var el = card.querySelector('.price-now, .ebf-tc-now');
    if (!el) return NaN;
    var m = String(el.textContent).replace(/,/g, '').match(/([0-9]+(?:\.[0-9]+)?)/);
    return m ? Number(m[1]) : NaN;
  }

  function paint(card) {
    if (!card || card.getAttribute('data-ph-done')) return;
    card.setAttribute('data-ph-done', '1');
    var id = card.getAttribute('data-id');
    var txt = noteFor(id, shownPrice(card));
    if (!txt) return;
    var host = card.querySelector('.card-price');
    if (!host) return;
    var span = document.createElement('span');
    span.className = 'ebf-price-note' + (txt.indexOf('Lowest') === 0 ? ' low' : '');
    span.textContent = txt;
    host.appendChild(span);
  }

  function paintAll(root) {
    if (!loaded) return;
    var cards = (root || document).querySelectorAll
      ? (root || document).querySelectorAll('.deal-card[data-id]') : [];
    for (var i = 0; i < cards.length; i++) paint(cards[i]);
  }

  function watch() {
    if (!window.MutationObserver) return;
    new MutationObserver(function (muts) {
      for (var i = 0; i < muts.length; i++) {
        var added = muts[i].addedNodes;
        for (var j = 0; j < added.length; j++) {
          var n = added[j];
          if (n.nodeType !== 1) continue;
          if (n.classList && n.classList.contains('deal-card')) paint(n);
          else paintAll(n);
        }
      }
    }).observe(document.documentElement, { childList: true, subtree: true });
  }

  fetch('/data/price-history.json')
    .then(function (r) { return r.ok ? r.json() : null; })
    .catch(function () { return null; })
    .then(function (j) {
      hist = (j && j.products) || null;
      loaded = true;
      if (!hist) return;
      style();
      paintAll(document);
    });

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', watch);
  } else { watch(); }

  /* Exposed so a page can repaint after it swaps a grid wholesale. */
  window.EBF_PRICE_NOTES = { repaint: function () { paintAll(document); },
                             noteFor: noteFor };
})();
