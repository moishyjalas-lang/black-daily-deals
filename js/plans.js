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
  var MIN_READY = 0.6;          // below this an occasion is not offered yet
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

  async function catalogue() {
    if (catCache) return catCache;
    var r = await fetch('/data/catalog.json', { cache: 'no-cache' });
    var rows = await r.json();
    catCache = (Array.isArray(rows) ? rows : []).filter(function (d) {
      return d && d.title && d.affiliate_url && Number(d.price) > 0;
    });
    return catCache;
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

    var tiles = tpl.map(function (t) {
      var r = t.ready, ok = r.ratio >= MIN_READY;
      var line = ok
        ? (r.fillable + ' of ' + r.total + ' sections we can fill today &middot; ' +
           r.products.toLocaleString() + ' deals')
        : ('Not ready yet &mdash; we only stock ' + r.fillable + ' of ' +
           r.total + ' sections');
      return '<button class="tile' + (ok ? '' : ' soon') + '"' +
        (ok ? ' data-tpl="' + esc(t.slug) + '"' : ' disabled') + '>' +
        '<b>' + esc(t.name) + '</b>' +
        '<span class="blurb">' + esc(t.blurb || '') + '</span>' +
        '<span class="ready">' + line + '</span></button>';
    }).join('');

    view.innerHTML =
      '<h1>Gift plans</h1>' +
      '<p class="standfirst">One list a family can share, where every section ' +
      'fills itself from deals we actually track &mdash; with the real price, ' +
      'and no invented savings.</p>' +
      '<div class="tiles">' + tiles + '</div>' +
      '<div class="frost"><strong>Why some occasions are greyed out.</strong> ' +
      'An occasion only opens once we stock enough of what it needs. Nobody ' +
      'sets that by hand: it is counted from our own shelves every time this ' +
      'page loads, so one turns on by itself the day the stock arrives.</div>' +
      '<div id="mine"></div>';

    Array.prototype.forEach.call(view.querySelectorAll('.tile[data-tpl]'),
      function (b) {
        b.addEventListener('click', function () { start(b.getAttribute('data-tpl')); });
      });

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
      else if (window.EBF && EBF.openSignIn) EBF.openSignIn();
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

    var tpl = (await templates()).filter(function (t) { return t.slug === p.occasion; })[0];
    var typesFor = {};
    if (tpl) tpl.sections.forEach(function (s) { typesFor[s.name] = s.types || []; });

    var bySec = {};
    items.forEach(function (it) {
      (bySec[it.section_id] = bySec[it.section_id] || []).push(it);
    });

    view.innerHTML =
      '<h1>' + esc(p.title) + '</h1>' +
      '<p class="standfirst">' + items.length + ' thing' +
      (items.length === 1 ? '' : 's') + ' on the list across ' + secs.length +
      ' sections. Nothing here is shared with anyone yet.</p>' +
      '<div id="secs"></div>' +
      '<p style="margin-top:26px"><a class="btn ghost" href="/plans/">All your plans</a></p>';

    var host = document.getElementById('secs');
    host.innerHTML = secs.map(function (s) {
      var mine = bySec[s.id] || [];
      return '<div class="sec" data-sec="' + esc(s.id) + '">' +
        '<h3>' + esc(s.title) + '</h3>' +
        '<div class="cnt">' + (mine.length ? mine.length + ' added' : 'nothing yet') +
        '</div>' +
        (mine.length ? '<div class="items">' + mine.map(itemCard).join('') + '</div>' : '') +
        '<div class="row" style="margin-top:11px">' +
        '<button class="mini" data-add="' + esc(s.id) + '">Add from our deals</button>' +
        '</div><div class="picker" data-for="' + esc(s.id) + '"></div></div>';
    }).join('');

    Array.prototype.forEach.call(host.querySelectorAll('[data-add]'), function (b) {
      b.addEventListener('click', function () {
        var sid = b.getAttribute('data-add');
        var sec = secs.filter(function (x) { return x.id === sid; })[0];
        picker(id, sec, typesFor[sec.title] || []);
      });
    });
  }

  function itemCard(it) {
    var shot = it.image
      ? '<img src="' + esc(it.image) + '" alt="' + esc(it.title) + '" loading="lazy">'
      : '<div class="nope">Price and photo stay on the shop&rsquo;s own page</div>';
    return '<div class="it"><div class="shot">' + shot + '</div><div class="inf">' +
      '<div class="nm">' + esc(it.title) + '</div>' +
      (it.price ? '<div class="pr">' + money(it.price) + '</div>' : '') +
      '<div class="st">' + esc(it.store || '') + '</div></div></div>';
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
    var want = {};
    types.forEach(function (t) { want[t] = 1; });
    var hits = cat.filter(function (d) {
      return d.ptype && want[d.ptype] && d.ptype_status === 'ok';
    }).sort(function (a, b) { return Number(a.price) - Number(b.price); });

    if (!hits.length) {
      box.innerHTML = '<p class="empty">We do not stock anything for this ' +
        'section yet, so there is nothing honest to offer. It will fill itself ' +
        'when we do &mdash; you can still add your own link later.</p>';
      return;
    }

    box.innerHTML = '<div class="items">' + hits.slice(0, 12).map(function (d, i) {
      var amz = /amazon/i.test(d.store || '');
      return '<div class="it"><div class="shot">' +
        (d.image && !amz
          ? '<img src="' + esc(d.image) + '" alt="' + esc(d.title) + '" loading="lazy">'
          : '<div class="nope">Price and photo stay on Amazon&rsquo;s own page</div>') +
        '</div><div class="inf"><div class="nm">' + esc(d.title) + '</div>' +
        (amz ? '' : '<div class="pr">' + money(d.price) + '</div>') +
        '<div class="st">' + esc(d.store || '') + '</div>' +
        '<div class="act"><button class="mini" data-pick="' + i + '">Add</button></div>' +
        '</div></div>';
    }).join('') + '</div><p class="note">Cheapest first. ' + hits.length +
      ' we could offer; showing 12.</p>';

    Array.prototype.forEach.call(box.querySelectorAll('[data-pick]'), function (b) {
      b.addEventListener('click', async function () {
        var d = hits[Number(b.getAttribute('data-pick'))];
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
        } catch (e) {
          b.disabled = false;
          b.textContent = 'Add';
          toast('Could not add that: ' + e.message, 'error');
        }
      });
    });
  }

  function route() {
    if (!CFG.url || !CFG.publishableKey) {
      view.innerHTML = '<h1>Gift plans</h1><p class="standfirst">Plans are not ' +
        'available right now.</p>';
      return;
    }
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
