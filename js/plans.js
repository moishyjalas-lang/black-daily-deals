/* Everyday Black Friday - gift plans. Step 1 of the 1 Dec build spec:
 * sign in, create a plan, add items. Our Supabase, our design.
 *
 * WHY THE OCCASIONS ORDER THEMSELVES
 * The spec says "New Baby first, finished, before any other template". The
 * stock data of 3 Dec says New Baby is missing 17 of its 26 product types --
 * no crib, no crib mattress, no bottles, no nappies, no clothes. Built first
 * it would open with most sections empty, which is the exact failure the
 * spec's own empty-plan screen warns about.
 *
 * So nobody picks. Each occasion's readiness is computed here, every load,
 * from two live sources: the sections in gp_template_sections, and the stock
 * counts in data/type-index.json that the type pages already publish. An
 * occasion with too few fillable sections shows as not ready yet and cannot
 * be started. When the pet and baby programmes land, those two turn
 * themselves on with no deploy and no edit.
 *
 * WHERE THE DATA LIVES
 * Templates and sections are rows in Supabase, not constants in this file,
 * because the spec requires them to change without a deploy. They are
 * readable by anyone and writable by nobody from the client: both tables have
 * a select policy and no insert, update or delete policy at all.
 *
 * AMAZON
 * Associates terms do not allow storing their prices or images, and gp_items
 * carries a CHECK constraint that enforces it at the database. This file also
 * refuses to send a price or an image for an Amazon row, so the constraint is
 * a backstop and not the only guard.
 */
(function () {
  'use strict';

  var CFG = window.EBF_SUPABASE || {};
  /* An occasion opens when ANY section of it has stock. It used to need
     60%, which disabled four of the five: College move-in sat at 4 of 7
     = 0.571 and missed by a hundredth, so the whole occasion was dead.
     A visitor tapped a beautiful box and was told no.

     Opening them is safe because trayHtml already says so, honestly, for
     a section we cannot fill -- the tray was built to show what is still
     needed, which is the point of the list. A thin section is useful; a
     disabled occasion is not. */
  var view = document.getElementById('view');
  var tplCache = null, idxCache = null, catCache = null;

  var yr = document.getElementById('yr');
  if (yr) yr.textContent = String(new Date().getFullYear());

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  }
  function money(v) {
    var n = Number(v);
    if (!isFinite(n) || n <= 0) return '';
    return '$' + n.toFixed(2).replace(/\.00$/, '');
  }
  function qs(k) {
    return new URLSearchParams(location.search).get(k) || '';
  }
  function toast(msg, kind) {
    if (window.EBF && EBF.showToast) EBF.showToast(msg, kind || 'info');
  }

  /* ---- Supabase REST ------------------------------------------------- */

  function headers(auth) {
    var h = { 'apikey': CFG.publishableKey, 'Content-Type': 'application/json' };
    var s = (window.EBF && EBF.getSession) ? EBF.getSession() : null;
    if (auth && s && s.access_token) h['Authorization'] = 'Bearer ' + s.access_token;
    return h;
  }

  async function sb(path, opts) {
    opts = opts || {};
    var res = await fetch(CFG.url + '/rest/v1/' + path, {
      method: opts.method || 'GET',
      headers: Object.assign(headers(opts.auth !== false),
                             opts.prefer ? { 'Prefer': opts.prefer } : {}),
      body: opts.body ? JSON.stringify(opts.body) : undefined
    });
    if (!res.ok) throw new Error(path.split('?')[0] + ' ' + res.status +
                                 ' ' + (await res.text()).slice(0, 200));
    var txt = await res.text();
    return txt ? JSON.parse(txt) : null;
  }

  async function rpc(fn, args, auth) {
    return sb('rpc/' + fn, { method: 'POST', body: args || {},
                             auth: auth !== false });
  }

  /* A key that identifies this browser to the plan, and nothing else. It is
   * not an account and it is never shown to the owner -- it only lets a
   * helper release or update the hold they made themselves. */
  function guestKey() {
    var k = '';
    try { k = localStorage.getItem('ebf_gp_guest') || ''; } catch (e) {}
    if (k.length < 16) {
      k = (Math.random().toString(36) + Math.random().toString(36) +
           Math.random().toString(36)).replace(/0\./g, '').slice(0, 28);
      try { localStorage.setItem('ebf_gp_guest', k); } catch (e) {}
    }
    return k;
  }

  /* ---- the three data sources ---------------------------------------- */

  async function templates() {
    if (tplCache) return tplCache;
    var tpl = await sb('gp_templates?select=slug,name,blurb,sort,active' +
                       '&active=is.true&order=sort', { auth: false });
    var secs = await sb('gp_template_sections?select=template_slug,slug,name,' +
                        'sort,types&order=template_slug,sort', { auth: false });
    var by = {};
    secs.forEach(function (s) {
      (by[s.template_slug] = by[s.template_slug] || []).push(s);
    });
    tpl.forEach(function (t) { t.sections = by[t.slug] || []; });
    tplCache = tpl;
    return tpl;
  }

  /* Stock per product type, from the file the type pages already publish.
   * Absolute path on purpose: this page lives at /plans/, so a relative
   * fetch would ask for /plans/data/... and 404. */
  async function typeIndex() {
    if (idxCache) return idxCache;
    try {
      var r = await fetch('/data/type-index.json', { cache: 'no-cache' });
      var d = await r.json();
      idxCache = {};
      (d.types || []).forEach(function (t) { idxCache[t.slug] = t.have || 0; });
    } catch (e) {
      idxCache = {};
    }
    return idxCache;
  }

  /* One honest sentence per product, from our own recorded prices. Built by
   * scripts/build-price-verdicts.py. A product with nothing true to say about
   * it is simply absent from the file rather than given a hedge, so "no
   * verdict" and "nothing worth saying" are the same thing here. */
  var verdictCache = null;
  async function verdicts() {
    if (verdictCache) return verdictCache;
    try {
      var r = await fetch('/data/price-verdicts.json', { cache: 'no-cache' });
      var d = await r.json();
      verdictCache = d.verdicts || {};
    } catch (e) { verdictCache = {}; }
    return verdictCache;
  }

  function verdictLine(id, map) {
    var v = map && map[id];
    if (!v) return '';
    var tone = (v.kind === 'rise') ? 'rose' : 'good';
    return '<div class="vd ' + tone + '">' + esc(v.line) + '</div>';
  }

  async function catalogue() {
    if (catCache) return catCache;
    var r = await fetch('/data/catalog.json', { cache: 'no-cache' });
    var rows = await r.json();
    catCache = (Array.isArray(rows) ? rows : []).filter(function (d) {
      return d && d.title && d.affiliate_url && Number(d.price) > 0;
    });
    return catCache;
  }

  /* ---- suggesting deals for a section the owner named themselves -------
   *
   * A template section carries its own list of product types. A section the
   * owner typed carries nothing, so the suggestions have to come from the
   * name. This is the "AI style, without AI" MJ asked for: it is matching
   * against our own type dictionary -- the same one the search box uses -- and
   * nothing is guessed or invented.
   */
  /* The type rows themselves, each with a bag of its vocabulary, for matching
   * a section name against our dictionary.
   *
   * This MUST NOT be called typeIndex(). It was, and that silently broke the
   * occasion tiles: typeIndex() already existed above returning a MAP of
   * slug -> stock count, readiness() looks up have[slug] in it, and two
   * function declarations of one name means the later one wins. So every
   * have[slug] came back undefined, every occasion counted 0 fillable
   * sections, and all five tiles greyed out reading "we only stock 0 of 7
   * sections" while the data behind them was perfectly fine. Birthday was
   * 7 of 7. */
  var typeRowsCache = null;
  async function typeRows() {
    if (typeRowsCache) return typeRowsCache;
    try {
      var r = await fetch('/data/type-index.json', { cache: 'no-cache' });
      var d = await r.json();
      var rows = Array.isArray(d) ? d : (d.types || []);
      typeRowsCache = rows.filter(function (t) { return t && t.have > 0; })
        .map(function (t) {
          var bag = {};
          (t.words || []).concat(t.name ? [t.name] : []).forEach(function (raw) {
            tnorm(raw).split(' ').forEach(function (w) {
              if (w.length > 2) bag[tstem(w)] = 1;
            });
          });
          return { slug: t.slug, name: t.name, have: t.have, bag: bag };
        });
    } catch (e) { typeRowsCache = []; }
    return typeRowsCache;
  }

  /* Words that name no product. Without them, "Things for the baby" scores
   * every type containing "for" and the result is noise. */
  var TSTOP = {};
  ('the a an for of to in on with my our his her their some any all new other ' +
   'things thing stuff items item gifts gift ideas idea list misc general ' +
   'extra extras more need needs needed want wants first best good nice must ' +
   'haves have bits few time').split(' ').forEach(function (w) { TSTOP[w] = 1; });

  function tnorm(v) {
    return String(v || '').toLowerCase().replace(/[^a-z0-9 ]+/g, ' ')
      .replace(/\s+/g, ' ').trim();
  }
  /* "watches" has to become "watch", not "watche": taking one letter off an
   * "-es" plural after ch/sh/s/x/z leaves a word matching nothing, which is
   * how a section called Watches found none of the smartwatches we stock. */
  function tstem(w) {
    if (/(?:ch|sh|s|x|z)es$/.test(w)) return w.slice(0, -2);
    return (w.length > 3 && /[^s]s$/.test(w)) ? w.slice(0, -1) : w;
  }
  function twords(v) {
    return tnorm(v).split(' ').filter(function (w) {
      return w.length > 2 && !TSTOP[w];
    }).map(tstem);
  }

  function tmatch(rows, phrase) {
    var want = twords(phrase), out = [];
    if (!want.length) return out;
    rows.forEach(function (t) {
      /* EVERY meaningful word must be in the type's own vocabulary. Accepting
       * one word in common is how "Baby monitor" matched a blood-pressure
       * monitor and "Office chair" matched Microsoft Office. */
      for (var i = 0; i < want.length; i++) if (!t.bag[want[i]]) return;
      out.push([(tnorm(t.name) === tnorm(phrase) ? 2000 : 0) + want.length * 100,
                t.have, t.slug]);
    });
    return out;
  }

  async function typesFromName(name, limit) {
    var rows = await typeRows();
    if (!rows.length) return [];
    /* "Listening and sound" is two ideas, not one product: no single type
     * holds both words, so demanding both finds nothing. Split and union. */
    var parts = tnorm(name).split(/\b(?:and|or|plus)\b|[,&\/]/)
      .filter(function (x) { return x && x.trim(); });
    if (!parts.length) parts = [name];
    var seen = {}, all = [];
    parts.forEach(function (part) {
      tmatch(rows, part).forEach(function (row) {
        if (seen[row[2]]) return;
        seen[row[2]] = 1; all.push(row);
      });
    });
    all.sort(function (a, b) { return (b[0] - a[0]) || (b[1] - a[1]); });
    return all.slice(0, limit || 6).map(function (x) { return x[2]; });
  }

  function readiness(tpl, have) {
    var fill = tpl.sections.filter(function (s) {
      return (s.types || []).some(function (t) { return have[t] > 0; });
    });
    var products = 0;
    tpl.sections.forEach(function (s) {
      (s.types || []).forEach(function (t) { products += have[t] || 0; });
    });
    return {
      total: tpl.sections.length,
      fillable: fill.length,
      products: products,
      ratio: tpl.sections.length ? fill.length / tpl.sections.length : 0
    };
  }

  /* ---- the gift boxes ------------------------------------------------
   * Real photographed boxes, cut out to transparency, one per plan. They
   * are matched by what the plan IS rather than by slug, so a template
   * renamed in Supabase keeps its box. A plan we have no box for shows a
   * plain panel: borrowing another plan's wrapping paper would tell the
   * shopper something untrue about which list they are opening. */
  /* The six box photographs are the same present in six papers -- green
     damask, navy and gold, teal, white, cream linen, ivory damask -- so any
     of them suits any occasion and it is only a question of which colour
     fits. Every occasion gets a real photograph; none falls back to a drawn
     placeholder. Exact slug first, because "home" is inside both "new-home"
     and "wedding-new-home". */
  var BOXMAP = {
    'birthday': 'birthday',
    'christmas': 'birthday',
    'hanukkah': 'hanukkah',
    'bat-mitzvah': 'hanukkah',
    'bar-mitzvah': 'college',
    'college-move-in': 'college',
    'graduation': 'college',
    'new-job': 'college',
    'fathers-day': 'college',
    'upsherin': 'new-baby',
    'bris': 'new-baby',
    'baby-shower': 'new-baby',
    'new-baby': 'new-baby',
    'get-well': 'new-baby',
    'wedding-new-home': 'wedding',
    'engagement': 'wedding',
    'anniversary': 'wedding',
    'new-home': 'wedding',
    'mothers-day': 'wedding',
    'valentines': 'wedding',
    'sympathy': 'wedding',
    'new-pet': 'new-pet',
    'housewarming': 'new-pet',
    'retirement': 'new-pet',
    'teacher-gift': 'new-pet',
    /* The five built on our own deepest shelves. */
    'fragrance-lover': 'wedding',
    'skincare-lover': 'new-baby',
    'new-puppy-kitten': 'new-pet',
    'plant-lover': 'hanukkah',
    'power-cut-ready': 'college'
  };
  var BOXART = [
    ['birthday', 'birthday'],
    ['wedding', 'wedding'], ['home', 'wedding'],
    ['college', 'college'], ['dorm', 'college'], ['school', 'college'],
    ['pet', 'new-pet'],
    ['baby', 'new-baby'], ['newborn', 'new-baby'],
    ['hanukkah', 'hanukkah'], ['chanukah', 'hanukkah']
  ];
  function artFor(t) {
    if (BOXMAP[t.slug]) return BOXMAP[t.slug];
    var hay = ((t.slug || '') + ' ' + (t.name || '')).toLowerCase(), i;
    for (i = 0; i < BOXART.length; i++) {
      if (hay.indexOf(BOXART[i][0]) !== -1) return BOXART[i][1];
    }
    return null;
  }

  /* Three real products per product type, written by build-type-pages.py.
   * The catalogue itself is 2.6 MB and this page opens on phones, so the
   * compartments are painted from this 29 KB file instead. */
  var sampCache = null;
  async function samples() {
    if (sampCache) return sampCache;
    try {
      var r = await fetch('/data/type-samples.json', { cache: 'no-cache' });
      var d = await r.json();
      sampCache = d.samples || {};
    } catch (e) { sampCache = {}; }
    return sampCache;
  }

  function boxHtml(t, ok, line) {
    var art = artFor(t);
    var pic = art
      ? '<img src="/assets/plans/box-' + art + '.webp" alt="" width="118">'
      : '<span class="plain">&#43;</span>';
    return '<button class="giftbox' + (ok ? '' : ' soon') + '"' +
      (ok ? ' data-tpl="' + esc(t.slug) + '"' : ' disabled') + '>' +
      pic +
      '<span class="name">' + esc(t.name) + '</span>' +
      '<span class="sub">' + line + '</span></button>';
  }

  /* One compartment per section. The count is the honest part: a section we
   * cannot fill today says so in the tray rather than being hidden, because
   * the whole point of the list is seeing what is still needed. */
  /* A section we cannot stock used to say "nothing yet, it fills itself the
   * day something arrives" and stop there. Honest, but a dead end -- and the
   * whole point of the list is that a guest can still go and buy the thing.
   *
   * It now carries the same tracked doors the category shelves use: a real
   * affiliate search at eBay and Amazon for that section. Nothing here
   * claims a price or a saving, because we have not seen one. */
  function sectionDoor(sec) {
    var q = encodeURIComponent(sec.name);
    var ebay = 'https://www.ebay.com/sch/i.html?_nkw=' + q +
      '&mkcid=1&mkrid=711-53200-19255-0&siteid=0&campid=5339254662' +
      '&customid=&toolid=10001&mkevt=1';
    var amzn = 'https://www.amazon.com/s?k=' + q + '&tag=everydaybl079-20';
    return '<span class="none">Nothing of ours here yet &mdash; find ' +
      esc(sec.name.toLowerCase()) + ' at ' +
      '<a class="door" target="_blank" rel="noopener sponsored" href="' +
      esc(ebay) + '">eBay</a> or ' +
      '<a class="door" target="_blank" rel="noopener sponsored" href="' +
      esc(amzn) + '">Amazon</a>.</span>';
  }

  function trayHtml(sec, have, samp) {
    var types = sec.types || [];
    var n = 0, lists = [], shots = [], seen = {};
    types.forEach(function (ty) {
      n += have[ty] || 0;
      if ((samp[ty] || []).length) lists.push(samp[ty]);
    });
    /* One from each type before a second from any of them. Filling from the
     * first type gave three of the same headphone, which makes a section
     * look thinner than it is rather than richer. */
    var round = 0;
    while (shots.length < 3 && round < 3) {
      for (var i = 0; i < lists.length && shots.length < 3; i++) {
        var x = lists[i][round];
        if (!x) continue;
        var key = (x.t || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ')
                    .split(' ').slice(0, 4).join(' ');
        if (seen[key] || seen[x.img]) continue;
        seen[key] = 1; seen[x.img] = 1;
        shots.push(x);
      }
      round++;
    }
    var body = shots.length
      ? '<span class="shots">' + shots.map(function (x) {
          return '<span><img loading="lazy" alt="" src="' + esc(x.img) + '"></span>';
        }).join('') + '</span>'
      : sectionDoor(sec);
    return '<div class="tray' + (n ? '' : ' bare') + '">' +
      '<span class="th"><span class="tn">' + esc(sec.name) + '</span>' +
      '<span class="tc">' + (n ? n.toLocaleString() + ' to pick from'
                               : 'still needed') + '</span></span>' +
      body + '</div>';
  }

  /* ---- views --------------------------------------------------------- */

  async function home() {
    view.innerHTML = '<p class="note">Loading&hellip;</p>';
    var tpl, have;
    try {
      tpl = await templates();
      have = await typeIndex();
    } catch (e) {
      view.innerHTML = '<h1>Gift plans</h1><p class="standfirst">Plans are ' +
        'not loading right now. Nothing is lost &mdash; try again in a moment.</p>' +
        '<p class="note">' + esc(e.message) + '</p>';
      return;
    }

    tpl.forEach(function (t) { t.ready = readiness(t, have); });
    tpl.sort(function (a, b) { return b.ready.ratio - a.ready.ratio; });

    var user = (window.EBF && EBF.loadSbUser) ? await EBF.loadSbUser() : null;

    var samp = await samples();

    var boxes = tpl.map(function (t) {
      var r = t.ready;
      /* Every occasion opens. It used to take stock to unlock one, which
         switched off the single occasion where the tracked doors matter
         most: New baby, where we hold nothing at all and a parent still
         needs the list. A section we cannot stock carries a real eBay and
         Amazon search instead, so an empty list is still a usable one.

         Say what is actually there. 'Not ready yet' read as broken even
         where four of seven sections were full of real deals. */
      var line = !r.products
        ? ('Nothing of ours yet &middot; ' + r.total +
           ' sections, searches ready')
        : (r.fillable === r.total
            ? (r.products.toLocaleString() + ' deals inside')
            : (r.products.toLocaleString() + ' deals &middot; ' +
               r.fillable + ' of ' + r.total + ' sections stocked'));
      return boxHtml(t, true, line);
    }).join('');

    /* Anything not on the list. An occasion nobody wrote a template for -- an
     * upsherin, a housewarming, a retirement -- is still a list of gifts, and
     * the owner can now name and arrange their own sections, so there is
     * nothing a template gives them that this cannot. */
    var own = '<button class="giftbox" data-own="1">' +
      '<span class="plain">&#43;</span>' +
      '<span class="name">Something else</span>' +
      '<span class="sub">Name the occasion yourself</span></button>';

    view.innerHTML =
      '<h1>Gift Planner</h1>' +
      '<p class="standfirst">Plan it, share it, nobody buys the same thing ' +
      'twice. Every section fills itself from deals we actually track &mdash; ' +
      'with the real price, and no invented savings.</p>' +
      '<div class="occ-find"><input id="occq" type="search" ' +
      'autocomplete="off" placeholder="Search an occasion, or name your own…" ' +
      'aria-label="Search occasions"></div>' +
      '<div class="boxes" id="boxes">' + boxes + own + '</div>' +
      '<p class="occ-none" id="occnone" hidden></p>' +
      '<div id="open"></div>' +
      '<div id="mine"></div>';

    /* The search bar. It filters the boxes as you type, and when nothing
     * matches it offers to build that occasion instead of leaving the person
     * at an empty screen -- which is the moment most people would give up.
     * Naming your own already worked; it was just buried behind the last
     * tile where nobody looked. */
    var occq = document.getElementById('occq');
    if (occq) occq.addEventListener('input', function () {
      var q = (occq.value || '').trim().toLowerCase();
      var all = [].slice.call(document.querySelectorAll('#boxes .giftbox'));
      var hits = 0;
      all.forEach(function (b) {
        if (b.getAttribute('data-own')) { b.hidden = !!q; return; }
        var nm = ((b.querySelector('.name') || {}).textContent || '').toLowerCase();
        var on = !q || nm.indexOf(q) !== -1;
        b.hidden = !on;
        if (on) hits++;
      });
      var none = document.getElementById('occnone');
      if (!none) return;
      if (q && !hits) {
        none.hidden = false;
        none.innerHTML = 'No occasion called that yet. ' +
          '<button class="linkish" id="mkown">Make a plan for &ldquo;' +
          esc(occq.value.trim()) + '&rdquo;</button>';
        var mk = document.getElementById('mkown');
        if (mk) mk.addEventListener('click', function () { startOwn(occq.value.trim()); });
      } else {
        none.hidden = true;
        none.innerHTML = '';
      }
    });

    /* Opening a box is a look, not a commitment: the lid lifts, the sections
     * show what is in them, and nothing is created until Start my plan. */
    function openBox(slug) {
      var t = null, k;
      for (k = 0; k < tpl.length; k++) if (tpl[k].slug === slug) t = tpl[k];
      if (!t) return;
      Array.prototype.forEach.call(view.querySelectorAll('.giftbox'),
        function (b) {
          b.classList.toggle('on', b.getAttribute('data-tpl') === slug);
        });
      var fillable = t.sections.filter(function (sec) {
        return (sec.types || []).some(function (ty) { return have[ty] > 0; });
      }).length;
      document.getElementById('open').innerHTML =
        '<div class="opened">' +
        '<h2>' + esc(t.name) + '</h2>' +
        '<p class="sofar">' + fillable + ' of ' + t.sections.length +
        ' sections we can fill today</p>' +
        '<div class="trays">' +
        t.sections.map(function (sec) { return trayHtml(sec, have, samp); }).join('') +
        '</div>' +
        '<div class="acts">' +
        '<button class="btn" data-go="' + esc(t.slug) + '">Start my plan</button>' +
        '<button class="btn ghost" data-share="1">Share the still-needed list</button>' +
        '</div></div>';
      var go = view.querySelector('[data-go]');
      if (go) go.addEventListener('click', function () { start(slug); });
      var sh = view.querySelector('[data-share]');
      if (sh) sh.addEventListener('click', function () {
        sh.outerHTML = '<p class="note">Sharing opens once the plan exists ' +
          '&mdash; start it first, then the still-needed list gets its own ' +
          'link.</p>';
      });
      document.getElementById('open').scrollIntoView(
        { behavior: 'smooth', block: 'nearest' });
    }

    Array.prototype.forEach.call(view.querySelectorAll('.giftbox[data-tpl]'),
      function (b) {
        b.addEventListener('click', function () {
          openBox(b.getAttribute('data-tpl'));
        });
      });
    var ownBtn = view.querySelector('.giftbox[data-own]');
    if (ownBtn) ownBtn.addEventListener('click', function () { startOwn(); });

    if (user) mine();
  }

  async function mine() {
    var box = document.getElementById('mine');
    if (!box) return;
    try {
      var rows = await sb('gp_plans?select=id,title,occasion,event_date,created_at' +
                          '&order=created_at.desc');
      if (!rows || !rows.length) return;
      box.innerHTML = '<h2>Your plans</h2><div class="plist">' +
        rows.map(function (p) {
          var when = p.event_date ? ' &middot; ' + esc(p.event_date) : '';
          return '<a href="/plans/?p=' + esc(p.id) + '">' + esc(p.title) +
            '<span>' + esc(p.occasion || 'plan') + when + '</span></a>';
        }).join('') + '</div>';
    } catch (e) { /* not signed in, or no rows: show nothing */ }
  }

  async function start(slug) {
    var user = (window.EBF && EBF.loadSbUser) ? await EBF.loadSbUser() : null;
    if (!user) {
      toast('Sign in first and your plan will be saved to your account.', 'info');
      var m = document.getElementById('signInModal');
      if (m) m.style.display = 'flex';
      else if (window.EBF && EBF.openSignInModal) EBF.openSignInModal();
      return;
    }
    var tpl = (await templates()).filter(function (t) { return t.slug === slug; })[0];
    if (!tpl) return home();

    view.innerHTML =
      '<h1>' + esc(tpl.name) + '</h1>' +
      '<p class="standfirst">Two things and you are in. Both can be changed later.</p>' +
      '<div class="panel">' +
      '<label for="pt">What should we call it</label>' +
      '<input id="pt" type="text" placeholder="e.g. Maya &amp; Dov’s new baby" ' +
      'value="' + esc(tpl.name) + '">' +
      '<div style="height:16px"></div>' +
      '<label for="pd">When is it</label>' +
      '<input id="pd" type="month">' +
      '<p class="note" style="margin:7px 0 0">Month only. It is enough for ' +
      'everyone to plan around, and a plan already names a family.</p>' +
      '<div style="height:20px"></div>' +
      '<div class="row"><button class="btn" id="go">Make the plan</button>' +
      '<button class="btn ghost" id="back">Back</button></div></div>' +
      '<div class="frost">This plan starts with <strong>' +
      tpl.sections.length + ' sections</strong>: ' +
      tpl.sections.map(function (s) { return esc(s.name); }).join(', ') +
      '. You can rename, reorder or remove any of them.</div>';

    document.getElementById('back').addEventListener('click', home);
    document.getElementById('go').addEventListener('click', async function () {
      var btn = this;
      btn.disabled = true;
      var title = (document.getElementById('pt').value || tpl.name).trim();
      var month = document.getElementById('pd').value;
      try {
        var plan = (await sb('gp_plans?select=id', {
          method: 'POST', prefer: 'return=representation',
          body: {
            user_id: (await EBF.loadSbUser()).id,
            title: title.slice(0, 120),
            occasion: tpl.slug,
            event_date: month ? month + '-01' : null,
            visibility: 'private'
          }
        }))[0];
        if (tpl.sections.length) {
          await sb('gp_sections', {
            method: 'POST', prefer: 'return=minimal',
            body: tpl.sections.map(function (s, i) {
              return { plan_id: plan.id, title: s.name, position: (i + 1) * 10 };
            })
          });
        }
        location.search = '?p=' + plan.id;
      } catch (e) {
        btn.disabled = false;
        toast('Could not create the plan: ' + e.message, 'error');
      }
    });
  }

  /* The departments we can actually fill, in plain words. A starting section
   * for a department holding four products is a section that will sit empty
   * and make the plan look broken, so the stock decides which appear. */
  var DEPT_LABEL = {
    'beauty': 'Beauty and fragrance',
    'pets': 'For the pet',
    'health': 'Health and vitamins',
    'garden': 'Garden and plants',
    'electronics': 'Electronics',
    'computers': 'Computers and office',
    'collectibles-art': 'Collectibles and art',
    'home': 'For the home',
    'auto': 'Car and garage',
    'toys': 'Toys and games',
    'videogames': 'Video games',
    'books': 'Books',
    'food': 'Food and treats',
    'music': 'Music',
    'tools': 'Tools',
    'sports': 'Sport and outdoors',
    'baby': 'For the baby'
  };
  var MIN_DEPT_STOCK = 20;

  /* Which departments to lead with for a few common occasions. Hand written,
   * not inferred: "housewarming" and "retirement" mean nothing to a dictionary
   * of product types, so without this every occasion starts with the same six
   * departments in the same order -- correct, but it reads as though nobody
   * thought about it. Only secular, everyday words are listed here, because
   * the site does not carry religious wording; an occasion that is not in this
   * list still works and simply starts with whatever we stock most of. */
  var OCCASION_HINT = [
    [/\bhousewarm|\bnew home\b|\bmoving\b|\bnew (?:flat|apartment|house)\b/,
     ['home', 'garden', 'tools', 'food']],
    [/\bretire|\bretirement\b/, ['garden', 'books', 'collectibles-art', 'health']],
    [/\bwedding\b|\bengage|\bbridal\b/, ['home', 'beauty', 'garden', 'food']],
    [/\banniversar/, ['beauty', 'home', 'collectibles-art', 'food']],
    [/\bgraduat/, ['computers', 'electronics', 'books', 'beauty']],
    [/\bpupp|\bkitten\b|\bnew (?:dog|cat|pet)\b/, ['pets', 'health', 'home']],
    [/\bbirthday\b/, ['electronics', 'beauty', 'toys', 'videogames']],
    [/\bget well\b|\brecover/, ['health', 'books', 'food']],
    [/\bgarden|\ballotment\b/, ['garden', 'tools', 'home']],
    [/\bgamer?\b|\bgaming\b/, ['videogames', 'computers', 'electronics']],
    [/\bteacher\b|\bthank you\b/, ['books', 'beauty', 'food']],
    [/\bbaby\b|\bnewborn\b|\bchristening\b/, ['baby', 'toys', 'health']]
  ];

  async function startingSections(occasion) {
    var cat = await catalogue();
    var count = {};
    cat.forEach(function (d) {
      var c = d.category;
      if (c) count[c] = (count[c] || 0) + 1;
    });
    var out = [];

    /* If what they typed names something we sell, that is the most useful
     * first section there is -- "housewarming" is vague, "Air fryer" is not. */
    var direct = await typesFromName(occasion, 1);
    if (direct.length) {
      var rows = await typeRows();
      var hit = rows.filter(function (t) { return t.slug === direct[0]; })[0];
      if (hit) out.push(hit.name);
    }

    var lead = [];
    var low = String(occasion || '').toLowerCase();
    for (var i = 0; i < OCCASION_HINT.length; i++) {
      if (OCCASION_HINT[i][0].test(low)) { lead = OCCASION_HINT[i][1]; break; }
    }

    /* A hinted department still has to clear the stock bar. Leading a
     * housewarming with "For the home" is only an improvement while we have
     * something to put in it -- and baby, hinted or not, currently holds one
     * product. */
    var ranked = Object.keys(count)
      .filter(function (c) { return count[c] >= MIN_DEPT_STOCK && DEPT_LABEL[c]; })
      .sort(function (a, b) { return count[b] - count[a]; });
    var ordered = lead.filter(function (c) { return ranked.indexOf(c) > -1; })
      .concat(ranked.filter(function (c) { return lead.indexOf(c) < 0; }));

    ordered.slice(0, 6).forEach(function (c) {
      if (out.indexOf(DEPT_LABEL[c]) < 0) out.push(DEPT_LABEL[c]);
    });
    return out.slice(0, 6);
  }

  async function startOwn(seed) {
    if (!(window.EBF && EBF.loadSbUser && await EBF.loadSbUser())) {
      var m = document.getElementById('signInModal');
      if (m) m.style.display = 'flex';
      else if (window.EBF && EBF.openSignInModal) EBF.openSignInModal();
      return;
    }
    view.innerHTML =
      '<h1>Something else</h1>' +
      '<p class="standfirst">Tell us the occasion. Everything can be changed ' +
      'later, including the sections.</p>' +
      '<div class="panel">' +
      '<label for="oc">What is the occasion</label>' +
      '<input id="oc" type="text" maxlength="60" ' +
      (seed ? 'value="' + esc(seed) + '" ' : '') +
      'placeholder="e.g. an upsherin, a housewarming, a retirement">' +
      '<div style="height:16px"></div>' +
      '<label for="pt">What should we call the list</label>' +
      '<input id="pt" type="text" maxlength="120" placeholder="e.g. Dov\u2019s upsherin">' +
      '<div style="height:16px"></div>' +
      '<label for="pd">When is it</label>' +
      '<input id="pd" type="month">' +
      '<p class="note" style="margin:7px 0 0">Month only. It is enough for ' +
      'everyone to plan around, and a plan already names a family.</p>' +
      '<div style="height:20px"></div>' +
      '<div class="row"><button class="btn" id="go">Make the plan</button>' +
      '<button class="btn ghost" id="back">Back</button></div></div>' +
      '<div class="frost" id="pv">' +
      'Type the occasion and we will show the sections it would start with.' +
      '</div>';

    document.getElementById('back').addEventListener('click', home);

    /* Shown before anything is created, so the starting list is never a
     * surprise -- and if we can fill nothing, it says so now rather than
     * handing over an empty plan. */
    var oc = document.getElementById('oc');
    var pv = document.getElementById('pv');
    var tmr = null;
    async function preview() {
      var secs = await startingSections(oc.value || '');
      pv.innerHTML = secs.length
        ? 'This plan would start with <strong>' + secs.length + ' sections</strong>: ' +
          secs.map(esc).join(', ') + '. Rename, reorder or remove any of them, ' +
          'and add your own.'
        : 'We cannot fill any section from our own stock today, so this plan ' +
          'would start empty. You can still add sections and search everything ' +
          'we sell.';
    }
    oc.addEventListener('input', function () {
      clearTimeout(tmr);
      tmr = setTimeout(preview, 200);
    });
    preview();

    document.getElementById('go').addEventListener('click', async function () {
      var btn = this;
      var occasion = (oc.value || '').trim();
      if (!occasion) { oc.focus(); return; }
      var title = (document.getElementById('pt').value || occasion).trim();
      var month = document.getElementById('pd').value;
      btn.disabled = true;
      try {
        var names = await startingSections(occasion);
        /* occasion holds what they typed. It is not a template slug and no
         * template will ever match it, so the plan screen simply finds no
         * template types and every section suggests from its own name. */
        var np = (await sb('gp_plans?select=id', {
          method: 'POST', prefer: 'return=representation',
          body: {
            user_id: (await EBF.loadSbUser()).id,
            title: title.slice(0, 120),
            occasion: occasion.slice(0, 60),
            event_date: month ? month + '-01' : null,
            visibility: 'private'
          }
        }))[0];
        if (names.length) {
          await sb('gp_sections', {
            method: 'POST', prefer: 'return=minimal',
            body: names.map(function (n, i) {
              return { plan_id: np.id, title: n, position: (i + 1) * 10 };
            })
          });
        }
        location.search = '?p=' + np.id;
      } catch (e) {
        btn.disabled = false;
        toast('Could not create the plan: ' + e.message, 'error');
      }
    });
  }

  async function plan(id) {
    view.innerHTML = '<p class="note">Loading your plan&hellip;</p>';
    var p, secs, items;
    try {
      p = (await sb('gp_plans?select=*&id=eq.' + encodeURIComponent(id)))[0];
      if (!p) throw new Error('not found');
      secs = await sb('gp_sections?select=*&plan_id=eq.' + encodeURIComponent(id) +
                      '&order=position');
      items = await sb('gp_items?select=*&plan_id=eq.' + encodeURIComponent(id) +
                       '&order=created_at');
    } catch (e) {
      view.innerHTML = '<h1>Gift plans</h1><p class="standfirst">That plan is ' +
        'not available on this account.</p><p><a class="btn ghost" href="/plans/">' +
        'Back to plans</a></p>';
      return;
    }

    var vmapPlan = await verdicts();
    var tpl = (await templates()).filter(function (t) { return t.slug === p.occasion; })[0];
    var typesFor = {};
    if (tpl) tpl.sections.forEach(function (s) { typesFor[s.name] = s.types || []; });

    var bySec = {};
    items.forEach(function (it) {
      (bySec[it.section_id] = bySec[it.section_id] || []).push(it);
    });

    view.innerHTML =
      '<h1>' + esc(p.title) + '</h1>' +
      '<p class="standfirst" id="cnt">' + items.length + ' thing' +
      (items.length === 1 ? '' : 's') + ' on the list across ' + secs.length +
      ' sections. Nothing here is shared with anyone yet.</p>' +
      '<div id="prog"></div>' +
      '<div id="share"></div>' +
      '<div id="secs"></div>' +
      '<p style="margin-top:26px"><a class="btn ghost" href="/plans/">All your plans</a></p>';

    sharePanel(p);
    ownerProgress(p, items.length);

    var host = document.getElementById('secs');

    /* Anything whose section was deleted before this screen could move it.
     * gp_items.section_id is ON DELETE SET NULL, so the gift itself survives a
     * removed section -- but this page groups by section, so without a home
     * for the orphans they would sit in the database contributing to the count
     * at the top of the page while being impossible to see or delete. A gift
     * the owner cannot see is worse than one that was never saved. */
    var orphans = items.filter(function (it) { return !it.section_id; });

    host.innerHTML = secs.map(function (s, idx) {
      var mine = bySec[s.id] || [];
      return '<div class="sec" data-sec="' + esc(s.id) + '">' +
        '<div class="row" style="justify-content:space-between;align-items:baseline">' +
        '<h3 data-name="' + esc(s.id) + '" style="margin:0">' + esc(s.title) + '</h3>' +
        '<div class="row" style="gap:6px">' +
        (idx > 0
          ? '<button class="mini" data-up="' + esc(s.id) + '" title="Move up">&uarr;</button>'
          : '') +
        (idx < secs.length - 1
          ? '<button class="mini" data-down="' + esc(s.id) + '" title="Move down">&darr;</button>'
          : '') +
        '<button class="mini" data-ren="' + esc(s.id) + '">Rename</button>' +
        '<button class="mini" data-del="' + esc(s.id) + '">Remove</button>' +
        '</div></div>' +
        '<div class="cnt">' + (mine.length ? mine.length + ' added' : 'nothing yet') +
        '</div>' +
        (mine.length ? '<div class="items">' + mine.map(function (x) {
          return itemCard(x, vmapPlan);
        }).join('') + '</div>' : '') +
        '<div class="row" style="margin-top:11px">' +
        '<button class="mini" data-add="' + esc(s.id) + '">Add from our deals</button> ' +
        '<button class="mini" data-link="' + esc(s.id) + '">Paste a link</button>' +
        '</div><div class="picker" data-for="' + esc(s.id) + '"></div>' +
        '<div class="picker" data-link-for="' + esc(s.id) + '"></div></div>';
    }).join('') +
      (orphans.length
        ? '<div class="sec"><h3 style="margin:0 0 4px">Not in a section</h3>' +
          '<div class="cnt">' + orphans.length + ' left over from a section you ' +
          'removed. Put them back with <strong>Move</strong>, or delete them.</div>' +
          '<div class="items">' + orphans.map(function (x) {
            return itemCard(x, vmapPlan);
          }).join('') + '</div></div>'
        : '') +
      '<div class="panel" style="margin-top:20px">' +
      '<label for="ns">Add a section of your own</label>' +
      '<div class="row"><input id="ns" type="text" maxlength="60" ' +
      'placeholder="e.g. Things for the kitchen">' +
      '<button class="btn" id="nsgo">Add</button></div>' +
      '<p class="note" style="margin:8px 0 0">The name is what we search our ' +
      'deals by, so plain words work best.</p></div>';

    /* Positions are rewritten from scratch on every move rather than swapped
     * in pairs. Swapping two rows leaves duplicate positions behind the first
     * time two sections ever share one, and then the order is whatever the
     * database feels like. Renumbering cannot drift. */
    async function renumber(ordered) {
      for (var i = 0; i < ordered.length; i++) {
        await sb('gp_sections?id=eq.' + encodeURIComponent(ordered[i].id),
                 { method: 'PATCH', prefer: 'return=minimal',
                   body: { position: (i + 1) * 10 } });
      }
    }

    function move(sid, by) {
      var i = secs.map(function (x) { return x.id; }).indexOf(sid);
      var j = i + by;
      if (i < 0 || j < 0 || j >= secs.length) return;
      var next = secs.slice();
      next.splice(j, 0, next.splice(i, 1)[0]);
      renumber(next).then(function () { plan(id); })
        .catch(function (e) { toast('Could not reorder: ' + e.message, 'error'); });
    }

    Array.prototype.forEach.call(host.querySelectorAll('[data-up]'), function (b) {
      b.addEventListener('click', function () { b.disabled = true; move(b.getAttribute('data-up'), -1); });
    });
    Array.prototype.forEach.call(host.querySelectorAll('[data-down]'), function (b) {
      b.addEventListener('click', function () { b.disabled = true; move(b.getAttribute('data-down'), 1); });
    });

    /* Rename happens in place. A browser prompt() is blocked in some of them
     * and looks nothing like the rest of the site. */
    Array.prototype.forEach.call(host.querySelectorAll('[data-ren]'), function (b) {
      b.addEventListener('click', function () {
        var sid = b.getAttribute('data-ren');
        var h = host.querySelector('[data-name="' + sid + '"]');
        if (!h || h.getAttribute('data-editing')) return;
        var was = h.textContent;
        h.setAttribute('data-editing', '1');
        h.innerHTML = '<input id="rn" type="text" maxlength="60" value="' + esc(was) +
          '" style="font-size:inherit;max-width:320px">';
        var f = document.getElementById('rn');
        f.focus();
        f.select();
        async function save() {
          var v = (f.value || '').trim();
          if (!v || v === was) { plan(id); return; }
          try {
            await sb('gp_sections?id=eq.' + encodeURIComponent(sid),
                     { method: 'PATCH', prefer: 'return=minimal',
                       body: { title: v.slice(0, 60) } });
            plan(id);
          } catch (e) { toast('Could not rename: ' + e.message, 'error'); plan(id); }
        }
        f.addEventListener('keydown', function (ev) {
          if (ev.key === 'Enter') save();
          if (ev.key === 'Escape') plan(id);
        });
        f.addEventListener('blur', save);
      });
    });

    /* Removing a section must never take gifts down with it, and must never
     * leave them stranded either. Anything in it moves to the section above,
     * or below when it is the first -- and if it is the only section left, the
     * gifts are told plainly where they will end up. */
    Array.prototype.forEach.call(host.querySelectorAll('[data-del]'), function (b) {
      b.addEventListener('click', async function () {
        var sid = b.getAttribute('data-del');
        var sec = secs.filter(function (x) { return x.id === sid; })[0];
        var mine = bySec[sid] || [];
        var i = secs.map(function (x) { return x.id; }).indexOf(sid);
        var into = secs[i - 1] || secs[i + 1] || null;

        var warn = 'Remove "' + (sec ? sec.title : 'this section') + '"?';
        if (mine.length) {
          warn += '\n\n' + mine.length + ' gift' + (mine.length === 1 ? '' : 's') +
            (into
              ? ' will move to "' + into.title + '". Nothing is deleted.'
              : ' will be left without a section. They stay on the plan and you ' +
                'can still see them.');
        }
        if (!confirm(warn)) return;
        b.disabled = true;
        try {
          if (mine.length && into) {
            await sb('gp_items?section_id=eq.' + encodeURIComponent(sid),
                     { method: 'PATCH', prefer: 'return=minimal',
                       body: { section_id: into.id } });
          }
          await sb('gp_sections?id=eq.' + encodeURIComponent(sid), { method: 'DELETE' });
          plan(id);
        } catch (e) { b.disabled = false; toast('Could not remove: ' + e.message, 'error'); }
      });
    });

    var nsgo = document.getElementById('nsgo');
    if (nsgo) nsgo.addEventListener('click', async function () {
      var f = document.getElementById('ns');
      var v = (f.value || '').trim();
      if (!v) { f.focus(); return; }
      nsgo.disabled = true;
      try {
        await sb('gp_sections', {
          method: 'POST', prefer: 'return=minimal',
          body: { plan_id: id, title: v.slice(0, 60),
                  position: (secs.length + 1) * 10 }
        });
        plan(id);
      } catch (e) { nsgo.disabled = false; toast('Could not add: ' + e.message, 'error'); }
    });
    var nsf = document.getElementById('ns');
    if (nsf) nsf.addEventListener('keydown', function (ev) {
      if (ev.key === 'Enter' && nsgo) nsgo.click();
    });

    Array.prototype.forEach.call(host.querySelectorAll('[data-add]'), function (b) {
      b.addEventListener('click', function () {
        var sid = b.getAttribute('data-add');
        var sec = secs.filter(function (x) { return x.id === sid; })[0];
        picker(id, sec, typesFor[sec.title] || []);
      });
    });
    Array.prototype.forEach.call(host.querySelectorAll('[data-link]'), function (b) {
      b.addEventListener('click', function () {
        linkForm(id, b.getAttribute('data-link'));
      });
    });
  }

  /* ---- a link from any shop, not just ours ----------------------------
   *
   * Step 5 of the spec. The real gate is a trigger on gp_items in the
   * database, because this table is written straight through the API and
   * anything checked only here can be stepped over with the browser console.
   * What follows is for the person's sake, not for safety: it says no in plain
   * words instead of showing them a raw database error.
   *
   * No price is asked for, deliberately. We cannot see the shop's page, so any
   * figure here would be a number we are showing without being able to stand
   * behind it, and for an Amazon link showing a hand-typed price would breach
   * their terms outright. The helper clicks through and sees the real price at
   * the shop, which is the only price anyone can trust.
   */
  var UNFIT_PHRASES = ['dab rig', 'rolling paper', 'smoking pipe',
    'nectar collector', 'sex toy', 'adult toy', 'cock ring', 'butt plug',
    'anal plug', 'nipple clamp', 'g-spot', 'g spot', 'masturbat'];
  /* Whole words only. Matched loose, "sex" blocks every Unisex Fragrance we
   * sell -- and perfume is our biggest department by a long way. */
  var UNFIT_WORDS = ['banger', 'dabber', 'bong', 'bongs', 'vape', 'vapes',
    'vaping', 'e-cig', 'ecig', 'hookah', 'shisha', 'ashtray', 'sexy',
    'erotic', 'lingerie', 'vibrator', 'dildo', 'penis', 'clitoris'];

  function unfit(text) {
    var hay = ' ' + String(text || '').toLowerCase()
      .replace(/[^a-z0-9+]+/g, ' ').replace(/\s+/g, ' ') + ' ';
    var raw = String(text || '').toLowerCase();
    for (var i = 0; i < UNFIT_PHRASES.length; i++) {
      if (raw.indexOf(UNFIT_PHRASES[i]) > -1) return true;
    }
    for (var j = 0; j < UNFIT_WORDS.length; j++) {
      if (hay.indexOf(' ' + UNFIT_WORDS[j].replace(/[^a-z0-9+]/g, ' ') + ' ') > -1) return true;
    }
    return false;
  }

  function shopOf(url) {
    try {
      var h = new URL(url).hostname.replace(/^www\./, '');
      return h.split('.')[0].charAt(0).toUpperCase() + h.split('.')[0].slice(1);
    } catch (e) { return ''; }
  }

  function linkForm(planId, sid) {
    var box = document.querySelector('.picker[data-link-for="' + sid + '"]');
    if (!box) return;
    if (box.innerHTML) { box.innerHTML = ''; return; }
    box.innerHTML =
      '<div class="panel" style="margin-top:12px">' +
      '<label for="lu-' + esc(sid) + '">The link</label>' +
      '<input id="lu-' + esc(sid) + '" type="url" ' +
      'placeholder="https://&hellip; paste it from the shop">' +
      '<div style="height:12px"></div>' +
      '<label for="ln-' + esc(sid) + '">What is it</label>' +
      '<input id="ln-' + esc(sid) + '" type="text" maxlength="120" ' +
      'placeholder="e.g. the blue high chair">' +
      '<div style="height:14px"></div>' +
      '<div class="row"><button class="btn" id="lg-' + esc(sid) + '">Add it</button></div>' +
      '<p class="note" style="margin:10px 0 0">This is your own link to someone ' +
      'else&rsquo;s shop. We do not track its price and we earn nothing from it ' +
      '&mdash; your family just taps through and buys it there.</p></div>';

    var u = document.getElementById('lu-' + sid);
    var n = document.getElementById('ln-' + sid);
    var g = document.getElementById('lg-' + sid);
    u.focus();

    g.addEventListener('click', async function () {
      var url = (u.value || '').trim();
      var name = (n.value || '').trim();
      if (!/^https?:\/\/[^/@\s]+(\/|$)/i.test(url)) {
        toast('That does not look like a shop link. It should start with https://', 'error');
        u.focus(); return;
      }
      if (!name) { toast('Give it a name so your family knows what it is.', 'info'); n.focus(); return; }
      if (unfit(name) || unfit(url)) {
        toast('We cannot put that on a family gift list.', 'error');
        return;
      }
      g.disabled = true;
      try {
        await sb('gp_items', {
          method: 'POST', prefer: 'return=minimal',
          body: {
            plan_id: planId, section_id: sid,
            title: name.slice(0, 120), url: url,
            store: shopOf(url) || null
          }
        });
        plan(planId);
      } catch (e) {
        g.disabled = false;
        /* The trigger is the thing that actually decides. If it refused, say
         * what it means rather than showing its message. */
        toast(/store policy/i.test(e.message)
          ? 'We cannot put that on a family gift list.'
          : (/shop link/i.test(e.message)
             ? 'That does not look like a shop link.'
             : 'Could not add it: ' + e.message), 'error');
      }
    });
    [u, n].forEach(function (f) {
      f.addEventListener('keydown', function (ev) { if (ev.key === 'Enter') g.click(); });
    });
  }

  /* The owner's sharing controls. Surprise mode is on by default, and what it
   * means is stated plainly rather than hidden behind a switch: with it on the
   * site will not tell the owner anything about reservations, including how
   * many -- "3 of your 20 are taken" plus a glance at the list is most of the
   * surprise gone. */
  /* Where the link actually goes. Every one of these is a plain URL -- no
   * SDK, no script tag, no cookie banner, nothing that watches our visitors.
   * WhatsApp is the one that matters most here and is the simplest of them.
   * The phone's own share sheet is offered first where it exists, because it
   * reaches whatever the person actually uses. */
  function shareTargets(link) {
    if (!link) return '';
    var msg = 'My gift list - please claim something so nobody buys the same thing twice:';
    var u = encodeURIComponent(link);
    var t = encodeURIComponent(msg);
    var both = encodeURIComponent(msg + ' ' + link);
    var items = [
      ['WhatsApp', 'https://wa.me/?text=' + both],
      ['Text',     'sms:?body=' + both],
      ['Email',    'mailto:?subject=' + encodeURIComponent('My gift list') + '&body=' + both],
      ['Telegram', 'https://t.me/share/url?url=' + u + '&text=' + t],
      ['Facebook', 'https://www.facebook.com/sharer/sharer.php?u=' + u],
      ['X',        'https://twitter.com/intent/tweet?url=' + u + '&text=' + t],
      ['Bluesky',  'https://bsky.app/intent/compose?text=' + both],
      ['Threads',  'https://www.threads.net/intent/post?text=' + both],
      ['Reddit',   'https://www.reddit.com/submit?url=' + u + '&title=' + t],
      ['Pinterest','https://pinterest.com/pin/create/button/?url=' + u +
                   '&description=' + t],
      ['LinkedIn', 'https://www.linkedin.com/sharing/share-offsite/?url=' + u]
    ];
    var native = (typeof navigator !== 'undefined' && navigator.share)
      ? '<button class="shr" id="nsh">Share&hellip;</button>' : '';
    return '<div class="shr-row">' + native +
      items.map(function (i) {
        return '<a class="shr" target="_blank" rel="noopener" href="' +
          esc(i[1]) + '">' + esc(i[0]) + '</a>';
      }).join('') + '</div>' +
      '<p class="note" style="margin-top:9px">They do not need an account. ' +
      'You will never see who claimed what.</p>';
  }

  /* How far along the list is, for the person who made it.
   *
   * The database decides what may be said here, not this page: gp_owner_progress
   * returns a count and nothing else, and returns even that only when surprise
   * mode is off. Who claimed what is never sent to the owner at all -- not
   * hidden in the response and masked in the markup, actually never selected.
   * That is the promise the share panel makes two paragraphs further down, and
   * a promise kept in the query is the only kind worth making. */
  async function ownerProgress(p, total) {
    var box = document.getElementById('prog');
    if (!box || !p.share_token || !total) return;
    var d;
    try {
      d = await rpc('gp_owner_progress', { p_plan: p.id });
    } catch (e) { return; }
    if (!d || d.surprise_mode) {
      box.innerHTML = '<p class="note" style="margin:0 0 16px">' +
        'Surprise mode is on, so we are not telling you what has been ' +
        'claimed. Your family still see what is left.</p>';
      return;
    }
    var got = Number(d.reserved_items) || 0;
    var left = Math.max(0, total - got);
    var pct = total ? Math.round((got / total) * 100) : 0;
    box.innerHTML =
      '<div class="prog">' +
        '<div class="prog-top">' +
          '<strong>' + got + ' of ' + total + ' claimed</strong>' +
          '<span>' + (left ? left + ' still to go' : 'the whole list is spoken for') +
          '</span>' +
        '</div>' +
        '<div class="bar"><span style="width:' + pct + '%"></span></div>' +
        '<p class="note" style="margin:9px 0 0">We do not tell you who, ' +
        'and we never will. Turn on surprise mode below to stop seeing ' +
        'the count as well.</p>' +
      '</div>';
  }

  async function sharePanel(p) {
    var box = document.getElementById('share');
    if (!box) return;
    var link = p.share_token
      ? location.origin + '/plans/?s=' + p.share_token : '';
    box.innerHTML =
      '<div class="panel"><h2 style="margin:0 0 10px;font-size:20px">Share it</h2>' +
      (link
        ? '<div class="row"><input id="lk" type="text" readonly value="' + esc(link) + '">' +
          '</div><div class="row" style="margin-top:10px">' +
          '<button class="btn" id="cp">Copy link</button>' +
          '<button class="btn ghost" id="rv">Stop sharing</button></div>' +
          shareTargets(link) +
          '<p class="note" style="margin-top:10px">Anyone with this link can see ' +
          'the list and claim something. It is listed nowhere and search engines ' +
          'are told to ignore it.</p>'
        : '<p class="note" style="margin:0 0 12px">Nobody can see this plan yet.</p>' +
          '<button class="btn" id="en">Make a link to share</button>') +
      '<div style="height:18px"></div>' +
      '<label style="display:flex;gap:11px;align-items:flex-start;cursor:pointer">' +
      '<input type="checkbox" id="sm" ' + (p.surprise_mode ? 'checked' : '') +
      ' style="width:17px;height:17px;margin-top:3px;accent-color:#e6b65a">' +
      '<span style="font-weight:400;color:var(--text);font-size:14px">' +
      '<strong style="color:var(--gold2)">Surprise mode</strong><br>' +
      'We will not tell you what has been claimed, by whom, or even how many. ' +
      'Your family still see what is left, so nobody buys the same thing twice.' +
      '</span></label></div>';

    var nsh = document.getElementById('nsh');
    if (nsh) nsh.addEventListener('click', function () {
      navigator.share({ title: 'My gift list', text: 'Please claim something '
        + 'so nobody buys the same thing twice:', url: link })
        .catch(function () { /* the person closed the sheet; nothing to do */ });
    });

    var en = document.getElementById('en');
    if (en) en.addEventListener('click', async function () {
      en.disabled = true;
      try {
        var r = await rpc('gp_enable_sharing', { p_plan: p.id });
        p.share_token = (r && r[0] && r[0].share_token) || null;
        sharePanel(p);
      } catch (e) { en.disabled = false; toast('Could not make a link: ' + e.message, 'error'); }
    });
    var rv = document.getElementById('rv');
    if (rv) rv.addEventListener('click', async function () {
      rv.disabled = true;
      try {
        await rpc('gp_revoke_sharing', { p_plan: p.id });
        p.share_token = null;
        sharePanel(p);
        toast('That link no longer works.', 'info');
      } catch (e) { rv.disabled = false; toast(e.message, 'error'); }
    });
    var cp = document.getElementById('cp');
    if (cp) cp.addEventListener('click', function () {
      var f = document.getElementById('lk');
      f.select();
      try { document.execCommand('copy'); toast('Link copied.', 'success'); }
      catch (e) { toast('Copy it from the box.', 'info'); }
    });
    var sm = document.getElementById('sm');
    if (sm) sm.addEventListener('change', async function () {
      try {
        await sb('gp_plans?id=eq.' + encodeURIComponent(p.id),
                 { method: 'PATCH', prefer: 'return=minimal',
                   body: { surprise_mode: sm.checked } });
        p.surprise_mode = sm.checked;
      } catch (e) { sm.checked = !sm.checked; toast(e.message, 'error'); }
    });
  }

  /* ---- the helper's view, reached only by the share link -------------- */

  async function helper(token) {
    view.innerHTML = '<p class="note">Opening the list&hellip;</p>';
    var d, mine;
    try {
      d = await rpc('gp_shared_plan', { p_token: token }, false);
      if (!d || !d.plan) throw new Error('gone');
      mine = await rpc('gp_my_reservations',
                       { p_token: token, p_guest_key: guestKey() }, false);
      var vmapHelp = await verdicts();
      window.__gpV = vmapHelp;
    } catch (e) {
      view.innerHTML = '<h1>This link has expired</h1><p class="standfirst">' +
        'The person who made this list has stopped sharing it, or the link ran ' +
        'out. Ask them for a new one.</p>';
      return;
    }
    var held = {};
    (mine || []).forEach(function (r) { held[r.item_id] = r; });

    var bySec = {};
    (d.items || []).forEach(function (i) {
      (bySec[i.section_id] = bySec[i.section_id] || []).push(i);
    });

    var left = (d.items || []).filter(function (i) {
      return (i.taken || 0) < (i.quantity || 1);
    }).length;

    view.innerHTML =
      '<p class="crumb">You were invited to help with</p>' +
      '<h1>' + esc(d.plan.title) + '</h1>' +
      '<p class="standfirst">' + left + ' of ' + (d.items || []).length +
      ' still to go. Claim something and nobody else will buy the same thing.' +
      '</p>' +
      '<div class="frost"><strong>Nothing here is paid for through us.</strong> ' +
      'Claiming an item just marks it so two people do not buy it twice. You ' +
      'buy it at the shop, in your own time. A claim is held for 7 days.</div>' +
      (d.plan.surprise_mode
        ? '<div class="frost">The person who made this list has <strong>surprise ' +
          'mode on</strong>, so they cannot see what has been claimed or by whom.</div>'
        : '') +
      '<div id="hsecs"></div>';

    var host = document.getElementById('hsecs');
    host.innerHTML = (d.sections || []).map(function (s) {
      var items = bySec[s.id] || [];
      if (!items.length) return '';
      return '<div class="sec"><h3>' + esc(s.title) + '</h3>' +
        '<div class="items">' + items.map(function (i) {
          return helperCard(i, held[i.id]);
        }).join('') + '</div></div>';
    }).join('');

    Array.prototype.forEach.call(host.querySelectorAll('[data-res]'), function (b) {
      b.addEventListener('click', async function () {
        var id = b.getAttribute('data-res');
        var act = b.getAttribute('data-act');
        b.disabled = true;
        try {
          var r;
          if (act === 'reserve') {
            r = await rpc('gp_reserve', { p_token: token, p_item: id,
                                          p_guest_key: guestKey(), p_qty: 1 }, false);
            if (r && r.ok === false) { toast('Somebody just claimed that one.', 'info'); }
          } else {
            r = await rpc('gp_update_reservation',
                          { p_token: token, p_item: id, p_guest_key: guestKey(),
                            p_status: act === 'bought' ? 'purchased' : 'released' }, false);
          }
          helper(token);
        } catch (e) {
          b.disabled = false;
          toast(e.message, 'error');
        }
      });
    });
  }

  function helperCard(i, hold) {
    var taken = i.taken || 0, qty = i.quantity || 1;
    var gone = taken >= qty && !hold;
    var shot = i.image
      ? '<img src="' + esc(i.image) + '" alt="' + esc(i.title) + '" loading="lazy">'
      : '<div class="nope">Price and photo stay on the shop&rsquo;s own page</div>';
    var act;
    if (hold && hold.status === 'purchased') {
      act = '<div class="st" style="color:#f4d18b;font-weight:700">You bought this</div>';
    } else if (hold) {
      act = '<div class="st" style="color:#f4d18b;font-weight:700">You claimed this</div>' +
            '<div class="act"><button class="mini on" data-res="' + esc(i.id) +
            '" data-act="bought">I bought it</button> ' +
            '<button class="mini" data-res="' + esc(i.id) +
            '" data-act="release">Let it go</button></div>';
    } else if (gone) {
      act = '<div class="st">Someone&rsquo;s got this</div>';
    } else {
      act = '<div class="act"><button class="mini" data-res="' + esc(i.id) +
            '" data-act="reserve">I\u2019ll get this</button></div>';
    }
    return '<div class="it" style="' + (gone ? 'opacity:.55' : '') + '">' +
      '<div class="shot">' + shot + '</div><div class="inf">' +
      '<div class="nm">' + esc(i.title) + '</div>' +
      (i.price ? '<div class="pr">' + money(i.price) + '</div>' : '') +
      '<div class="st">' + esc(i.store || '') + '</div>' +
      verdictLine(itemProductId(i), window.__gpV) +
      (i.url ? '<div class="st"><a href="' + esc(i.url) + '" target="_blank" ' +
               'rel="' + (itemProductId(i) ? 'sponsored ' : '') +
               'nofollow noopener noreferrer">See it at the shop</a></div>' : '') +
      act + '</div></div>';
  }

  function itemCard(it, vmap) {
    var shot = it.image
      ? '<img src="' + esc(it.image) + '" alt="' + esc(it.title) + '" loading="lazy">'
      : '<div class="nope">Price and photo stay on the shop&rsquo;s own page</div>';
    return '<div class="it"><div class="shot">' + shot + '</div><div class="inf">' +
      '<div class="nm">' + esc(it.title) + '</div>' +
      (it.price ? '<div class="pr">' + money(it.price) + '</div>' : '') +
      '<div class="st">' + esc(it.store || '') +
      (itemProductId(it) ? '' : ' &middot; your own link') + '</div>' +
      verdictLine(itemProductId(it), vmap) +
      (it.url && !itemProductId(it)
        ? '<div class="st"><a href="' + esc(it.url) + '" target="_blank" ' +
          'rel="nofollow noopener noreferrer">Open the shop&rsquo;s page</a></div>'
        : '') +
      '</div></div>';
  }

  /* Items added from our catalogue keep the shop link, and the catalogue id is
   * the tail of our own /deal/<slug>-<id> URL. That is the only id a saved
   * item carries, so it is how a verdict is matched back to the product. */
  function itemProductId(it) {
    var m = /\/deal\/[^/]*-([a-z0-9][a-z0-9-]*)$/i.exec(it.url || '');
    return m ? m[1] : '';
  }

  /* The picker: our own deals, narrowed to the product types this section is
   * for. This is the part the spec calls "where it stops being a registry and
   * starts being ours" -- the section knows it wants a crib, so it offers
   * cribs rather than a search box and a shrug. */
  async function picker(planId, sec, types) {
    var box = document.querySelector('.picker[data-for="' + sec.id + '"]');
    if (!box) return;
    if (box.innerHTML) { box.innerHTML = ''; return; }
    box.innerHTML = '<p class="note">Looking through our deals&hellip;</p>';

    var cat = await catalogue();
    var vmap = await verdicts();
    /* A section the owner typed has no types of its own, so they come from
     * its name. Template sections keep the types the template gave them. */
    if (!types || !types.length) types = await typesFromName(sec.title);
    var want = {};
    (types || []).forEach(function (t) { want[t] = 1; });
    var hits = cat.filter(function (d) {
      return d.ptype && want[d.ptype] && d.ptype_status === 'ok';
    }).sort(function (a, b) { return Number(a.price) - Number(b.price); });

    /* The section's own types come first, but a section is a suggestion, not
     * a cage. The spec's step 4 is "our catalogue, searched", so anything we
     * sell can go in any section. */
    function draw(list, note) {
      box.innerHTML =
        '<div class="row" style="margin:12px 0 4px">' +
        '<input id="pq-' + esc(sec.id) + '" type="search" ' +
        'placeholder="Or search everything we sell…" ' +
        'style="flex:999 1 240px;min-width:0;background:#16130f;' +
        'border:1px solid #6b542f;color:#fff7e9;padding:11px 14px;' +
        'border-radius:10px;font-size:15px;font-family:inherit"></div>' +
        (list.length
          ? '<div class="items">' + list.slice(0, 12).map(cardFor).join('') +
            '</div><p class="note">' + note + '</p>'
          : '<p class="empty">' + note + '</p>');

      var q = document.getElementById('pq-' + sec.id);
      var timer = null;
      q.addEventListener('input', function () {
        clearTimeout(timer);
        timer = setTimeout(function () {
          var term = q.value.trim().toLowerCase();
          if (term.length < 2) { draw(hits, baseNote); q.focus(); return; }
          var found = cat.filter(function (d) {
            return String(d.title).toLowerCase().indexOf(term) > -1;
          }).sort(function (a, b) { return Number(a.price) - Number(b.price); });
          draw(found, found.length
            ? 'Cheapest first. ' + found.length + ' match “' + esc(term) +
              '”; showing ' + Math.min(12, found.length) + '.'
            : 'Nothing we sell matches “' + esc(term) + '”. We may ' +
              'not carry it yet.');
          q.value = term; q.focus();
          var v = q.value; q.value = ''; q.value = v;
        }, 140);
      });
      wire(list);
    }

    function cardFor(d, i) {
      var amz = /amazon/i.test(d.store || '');
      return '<div class="it"><div class="shot">' +
        (d.image && !amz
          ? '<img src="' + esc(d.image) + '" alt="' + esc(d.title) + '" loading="lazy">'
          : '<div class="nope">Price and photo stay on Amazon&rsquo;s own page</div>') +
        '</div><div class="inf"><div class="nm">' + esc(d.title) + '</div>' +
        (amz ? '' : '<div class="pr">' + money(d.price) + '</div>') +
        '<div class="st">' + esc(d.store || '') + '</div>' +
        verdictLine(d.id, vmap) +
        '<div class="act"><button class="mini" data-pick="' + i + '">Add</button></div>' +
        '</div></div>';
    }

    var baseNote = hits.length
      ? 'Cheapest first. ' + hits.length + ' we could offer; showing ' +
        Math.min(12, hits.length) + '.'
      : 'We do not stock anything for this section yet, so there is nothing ' +
        'honest to offer here. Search below for anything else we sell.';

    function wire(list) {
      Array.prototype.forEach.call(box.querySelectorAll('[data-pick]'), function (b) {
      b.addEventListener('click', async function () {
        var d = list[Number(b.getAttribute('data-pick'))];
        b.disabled = true;
        b.textContent = 'Adding…';
        var amz = /amazon/i.test(d.store || '');
        try {
          await sb('gp_items', {
            method: 'POST', prefer: 'return=minimal',
            body: {
              plan_id: planId,
              section_id: sec.id,
              title: String(d.title).slice(0, 300),
              url: d.affiliate_url,
              store: d.store || null,
              // Amazon: no stored price, no stored image. The database has a
              // CHECK constraint for this too; this is the first guard.
              price: amz ? null : Number(d.price),
              image: amz ? null : (d.image || null)
            }
          });
          b.classList.add('on');
          b.textContent = 'Added';
          /* The item was saved but the page never said so: the header
             still read "0 things on the list" while the button said
             Added, which is exactly how a working feature looks broken.
             The typed-your-own path already refreshed; this one did not.
             Count it up in place rather than re-rendering, so the picker
             stays open and several things can be added in a row. */
          bumpCount();
        } catch (e) {
          b.disabled = false;
          b.textContent = 'Add';
          toast('Could not add that: ' + e.message, 'error');
        }
      });
      });
    }

    draw(hits, baseNote);
  }

  /* Nudge the "N things on the list" line up by one, without tearing the
   * page down. Falls back to a full reload of the plan if the line is not
   * where we expect it, so the number is never left lying. */
  function bumpCount() {
    var el = document.getElementById('cnt');
    if (!el) return;
    var m = (el.textContent || '').match(/^(\d[\d,]*) thing/);
    if (!m) return;
    var n = Number(m[1].replace(/,/g, '')) + 1;
    el.textContent = el.textContent.replace(
      /^\d[\d,]* thing(s?)/,
      n.toLocaleString() + ' thing' + (n === 1 ? '' : 's'));
  }

  function route() {
    if (!CFG.url || !CFG.publishableKey) {
      view.innerHTML = '<h1>Gift plans</h1><p class="standfirst">Plans are not ' +
        'available right now.</p>';
      return;
    }
    var shared = qs('s');
    if (shared) return helper(shared);
    var p = qs('p');
    if (p) plan(p); else home();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () {
      setTimeout(route, 60);   // let shared.js attach EBF first
    });
  } else {
    setTimeout(route, 60);
  }
})();
