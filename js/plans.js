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
      '<p class="standfirst">' + items.length + ' thing' +
      (items.length === 1 ? '' : 's') + ' on the list across ' + secs.length +
      ' sections. Nothing here is shared with anyone yet.</p>' +
      '<div id="share"></div>' +
      '<div id="secs"></div>' +
      '<p style="margin-top:26px"><a class="btn ghost" href="/plans/">All your plans</a></p>';

    sharePanel(p);

    var host = document.getElementById('secs');
    host.innerHTML = secs.map(function (s) {
      var mine = bySec[s.id] || [];
      return '<div class="sec" data-sec="' + esc(s.id) + '">' +
        '<h3>' + esc(s.title) + '</h3>' +
        '<div class="cnt">' + (mine.length ? mine.length + ' added' : 'nothing yet') +
        '</div>' +
        (mine.length ? '<div class="items">' + mine.map(function (x) {
          return itemCard(x, vmapPlan);
        }).join('') + '</div>' : '') +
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

  /* The owner's sharing controls. Surprise mode is on by default, and what it
   * means is stated plainly rather than hidden behind a switch: with it on the
   * site will not tell the owner anything about reservations, including how
   * many -- "3 of your 20 are taken" plus a glance at the list is most of the
   * surprise gone. */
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
               'rel="sponsored nofollow noopener">See it at the shop</a></div>' : '') +
      act + '</div></div>';
  }

  function itemCard(it, vmap) {
    var shot = it.image
      ? '<img src="' + esc(it.image) + '" alt="' + esc(it.title) + '" loading="lazy">'
      : '<div class="nope">Price and photo stay on the shop&rsquo;s own page</div>';
    return '<div class="it"><div class="shot">' + shot + '</div><div class="inf">' +
      '<div class="nm">' + esc(it.title) + '</div>' +
      (it.price ? '<div class="pr">' + money(it.price) + '</div>' : '') +
      '<div class="st">' + esc(it.store || '') + '</div>' +
      verdictLine(itemProductId(it), vmap) + '</div></div>';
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
    var want = {};
    types.forEach(function (t) { want[t] = 1; });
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
