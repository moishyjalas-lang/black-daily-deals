/* The Beauty showroom walk.
 *
 * MJ's three rules, which everything here serves:
 *   1. one long experience, never cut, slow enough to feel like strolling
 *   2. three items a line, so the showroom stays visible at both sides
 *   3. ten items down the page, then the turn IS the next page
 *
 * HOW THE MOTION WORKS
 * --------------------
 * Scroll position drives one continuous number, `pos`, along the route.
 * Two <img> layers leapfrog: whichever frame `pos` currently sits inside is
 * the near layer, the next one is the far layer. Both are scaled the whole
 * time they are on screen, and the crossfade happens while both are still
 * moving. A slideshow cuts between stills at rest; because the handover here
 * lands mid-push, the eye reads it as continuing to walk forward.
 *
 * Codex's GAP-REVIEW-v2.md is right that these 29 stills are not one
 * calibrated 3D scene, and this does not pretend they are. Where the
 * geometry disagrees between two frames, the dissolve is what covers it --
 * so the dissolve is long and the push is slow. That is the honest ceiling
 * of a storyboard walk, and it is a good deal better than a crossfading
 * slideshow.
 *
 * NOTHING MOVES ON ITS OWN. The settled default in the brief is
 * shopper-controlled movement: the background only responds to scrolling,
 * and touching a filter or a card freezes it.
 */
(function () {
  'use strict';

  var FRAMES = window.SHOWROOM_FRAMES || [];
  var SEGMENTS = window.SHOWROOM_SEGMENTS || [];
  var PER_PAGE = 10;             /* 3 + 3 + 3 + 1, per decision 6 */
  var SMOOTHING = 0.055;         /* how lazily the view follows the scroll */
  /* MJ, 8 Dec: "you don't feel like you're moving through it, you feel like
     you're standing on it." He was right. An 8.5% push across a whole frame
     is a drift, not a walk -- at the speed a shopper scrolls past ten cards
     it reads as a still photograph that happens to breathe. A real step
     forward is a much bigger change in the frame, so the push is now 26%
     and each page of ten covers more of the route. Slow is about the RATE,
     which the smoothing controls; it was never about the distance. */
  var PUSH = 0.30;               /* how far a frame dollies while on screen */
  var DRIFT = 34;                /* px the ground slides down past you */

  var walk = document.getElementById('walk');
  var layers = [];
  var pos = 0, target = 0, frozen = false, raf = null;
  var seg = SEGMENTS[0], page = 0, all = [], facets = null, fillers = null,
      active = {}, pending = {};
  var priceMin = 0, priceMax = Infinity;
  var minDiscount = 0, activeStore = null, brandQuery = '';
  /* The pin bar's upper edge. The showroom has always had a minimum
     (SHOW.discount), but the pins name BANDS -- 30 to 49, 15 to 29 -- so a
     ceiling is needed for them to mean what their labels say. 0 is off. */
  var maxDiscount = 0;

  /* ---------- the moving background ---------- */

  function makeLayers() {
    for (var i = 0; i < 2; i++) {
      var im = document.createElement('img');
      im.alt = '';
      im.decoding = 'async';
      im.style.opacity = '0';
      walk.appendChild(im);
      layers.push(im);
    }
  }

  function frameSrc(n) {
    var f = FRAMES[Math.max(0, Math.min(FRAMES.length - 1, n))];
    return f ? f.src : '';
  }

  /* Load the frames around where we are, and no further. A shopper standing
     in Perfume should never pay to download the bath garden. */
  var warmed = {};
  function warm(n) {
    for (var i = n - 1; i <= n + 2; i++) {
      var s = frameSrc(i);
      if (s && !warmed[s]) { warmed[s] = true; new Image().src = s; }
    }
  }

  /* WHY THE FIRST TWO ATTEMPTS STILL FELT LIKE STANDING STILL
     ----------------------------------------------------------
     The push was the obvious thing to blame, and raising it was not
     enough. The real culprit was the dissolve. Fading frame A into
     frame B evenly across the whole gap means that for most of the
     journey you are looking at two half-transparent photographs laid on
     each other. The eye does not read that as travel; it reads it as
     pictures changing, which is exactly what MJ kept saying.

     Walking is: a long clear view, then a quick change of view, then a
     long clear view again. So the frame now stays SOLID for most of the
     gap while it pushes toward you, and the handover happens fast at the
     end. You spend your time looking at one clear scene coming closer,
     not at two blurred ones arguing.

     The second thing missing was the ground. Scaling from the centre is
     a zoom; walking also carries the floor down past your feet. A small
     downward drift, biggest at the moment of the step, supplies that. */
  var DISSOLVE = 0.24;           /* the last 24% of a gap is the handover */

  function paint() {
    var i = Math.floor(pos);
    var t = pos - i;
    var near = layers[i % 2], far = layers[(i + 1) % 2];
    var ns = frameSrc(i), fs = frameSrc(i + 1);
    if (near.dataset.src !== ns) { near.src = ns; near.dataset.src = ns; }
    if (far.dataset.src !== fs) { far.src = fs; far.dataset.src = fs; }

    /* The near frame pushes the whole way, so forward motion never pauses. */
    var nearScale = 1 + PUSH * t;
    var drift = DRIFT * t;

    /* The far frame only starts moving as the handover begins; before that
       it waits further back, where it belongs. */
    var ft = t <= 1 - DISSOLVE ? 0 : (t - (1 - DISSOLVE)) / DISSOLVE;
    var farScale = (1 - PUSH * 0.42) + PUSH * 0.42 * ft + PUSH * 0.06;

    near.style.transform = 'translate(-50%,calc(-50% + ' + drift.toFixed(1) +
      'px)) scale(' + nearScale.toFixed(4) + ')';
    far.style.transform = 'translate(-50%,calc(-50% + ' +
      (DRIFT * ft * 0.3).toFixed(1) + 'px)) scale(' + farScale.toFixed(4) + ')';

    var e = ft * ft * (3 - 2 * ft);
    near.style.opacity = String(1 - e);
    far.style.opacity = String(e);
    near.style.zIndex = '1';
    far.style.zIndex = '2';
  }

  function tick() {
    var d = target - pos;
    if (Math.abs(d) < 0.0002) { pos = target; paint(); raf = null; return; }
    pos += d * SMOOTHING;
    paint();
    raf = requestAnimationFrame(tick);
  }

  function moveTo(p, instant) {
    target = Math.max(0, Math.min(FRAMES.length - 1.001, p));
    warm(Math.round(target));
    if (instant) { pos = target; paint(); return; }
    if (!frozen && !raf) raf = requestAnimationFrame(tick);
  }

  /* Scroll maps to travel across this page's own stretch of the route, so
     paging inside Perfume never wanders into Skincare. */
  function pageSpan() {
    var pages = Math.max(1, Math.ceil(filtered().length / PER_PAGE));
    /* STROLLING, not marching. One full page of scrolling should carry you
       through roughly ONE change of room -- you get a long clear look at
       where you are standing before the next one arrives. An earlier
       version floored this at 2.6 frames per page, so a single screen of
       scrolling flicked the room three times. That was the "too fast".
       Clamped tight now: never less than a frame (or you stall on the
       spot), never much more than one (or it races). */
    var stops = Math.max(1, Math.min(pages, 4));
    var span = (seg.to - seg.from) / stops;
    var start = seg.from - 1 + span * (page % stops);
    return { start: start, span: Math.max(0.92, Math.min(span, 1.25)) };
  }

  function onScroll() {
    if (frozen) return;
    var doc = document.documentElement;
    var max = Math.max(1, doc.scrollHeight - window.innerHeight);
    var r = Math.max(0, Math.min(1, window.scrollY / max));
    var s = pageSpan();
    moveTo(s.start + r * s.span);
  }

  /* ---------- the turn ---------- */

  function turnTo(nextPage) {
    var bar = document.getElementById('turnbar');
    document.body.classList.add('turning');
    /* Walk the bend first, then put the next ten products down. The turn is
       the page change -- that was MJ's third rule. */
    var s = pageSpan();
    moveTo(s.start + s.span + 1.1);
    setTimeout(function () {
      page = nextPage;
      window.scrollTo({ top: 0, behavior: 'instant' in document.body.style ? 'instant' : 'auto' });
      render();
      document.body.classList.remove('turning');
      var ns = pageSpan();
      moveTo(ns.start, true);
      moveTo(ns.start + 0.25);
    }, 760);
  }

  /* ---------- products ---------- */

  function num(v) {
    var n = parseFloat(String(v == null ? '' : v).replace(/[$,]/g, ''));
    return isFinite(n) ? n : null;
  }

  /* THE FIELD NAMES ARE affiliate_url AND original_price. The first version
     read p.url and p.was_price, which exist on no product in the catalogue,
     so every View deal button pointed at "#" and no crossed-out price ever
     appeared -- a page that looked finished and could not earn a penny.
     Found by auditing the data, because the page itself looked perfect. */
  /* Where a card points. This MUST match the rule every other department
     hub uses (build-department-hubs.py), and this file had it backwards.

     A catalogue product carries affiliate_url and HAS a deal page of its own
     at /deal/<slug>-<id>.html -- all 2,323 Beauty products do, verified on
     disk. That page is where the price history, the was-price check and the
     affiliate disclosure live, and the link from its own department is the
     main internal link those 2,323 pages get. Sending the card straight to
     the merchant skipped all of it.

     A curated eBay or Amazon pick is the inverse: it keeps its link in `url`
     and has NO deal page. Pointing one at /deal/ is what put 898 dead links
     in front of Google in November, so a pick still goes straight out.

     affiliate_url is the dependable test, exactly as the hub builder says. */
  function slugify(t) {
    var s = String(t || '').toLowerCase().replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '').slice(0, 60).replace(/-+$/, '');
    return s || 'deal';
  }
  function offsiteLink(p) {
    return p.offsite_url || (p.affiliate_url ? '' : (p.url || p.link || ''));
  }
  function link(p) {
    var off = offsiteLink(p);
    if (off) return off;
    if (p.affiliate_url && p.id) return '/deal/' + slugify(p.title) + '-' + p.id + '.html';
    return '';
  }

  /* A card needs a photo, a price and somewhere to go. The 311 Amazon
     partner products in Beauty have no image and no price -- Amazon's terms
     do not let us store their images and we have no price without their API
     -- so they would render as empty frames with a dead button. They stay in
     the catalogue; they are just not something this grid can show honestly. */
  function showable(p) {
    return p && p.image && p.price !== null && p.price !== undefined
      && p.price !== '' && link(p);
  }

  function inSegment(p) {
    if (!p || p.category !== 'beauty' || !showable(p)) return false;
    /* The Everything tab has no subcategory: it is the whole department. */
    return seg.sub === null || (p.subcategory || '') === seg.sub;
  }

  function filtered() {
    var keys = Object.keys(active);
    return all.filter(function (p) {
      if (!inSegment(p)) return false;
      var pr = num(p.price);
      if (pr != null && (pr < priceMin || pr > priceMax)) return false;
      if (minDiscount && num(p.discount) < minDiscount) return false;
      if (maxDiscount && num(p.discount) > maxDiscount) return false;
      if (activeStore && p.store !== activeStore) return false;
      if (!keys.length) return true;
      var f = facets && facets.products[p.id];
      if (!f) return false;
      for (var i = 0; i < keys.length; i++) {
        var want = active[keys[i]];
        if (want.length && want.indexOf(f[keys[i]]) === -1) return false;
      }
      return true;
    });
  }

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function card(p) {
    var was = num(p.original_price || p.was_price || p.list_price);
    var pr = num(p.price);
    /* Only a link that actually leaves the site gets the sponsored/nofollow
       treatment and a new tab. An internal deal page is a normal internal
       link, and marking it nofollow would waste the very crawl path this
       fix exists to restore. */
    var out = !!offsiteLink(p);
    return '<a class="scard" href="' + esc(link(p)) + '"' +
      (out ? ' target="_blank" rel="sponsored nofollow noopener"' : '') + '>' +
      '<div class="pic"><img src="' + esc(p.image) + '" alt="' + esc(p.title) +
      '" loading="lazy" onerror="this.closest(\'.scard\').remove()"></div>' +
      '<div class="body">' +
      '<div class="store">' + esc(p.store || '') + '</div>' +
      '<div class="ttl">' + esc(p.title) + '</div>' +
      '<div class="price">' + (pr != null ? '$' + pr.toFixed(2) : '') +
      (was && pr && was > pr ? '<span class="was">$' + was.toFixed(2) + '</span>' : '') + '</div>' +
      '<div class="view">View deal</div>' +
      '</div></a>';
  }

  function render() {
    var rows = filtered();
    var pages = Math.max(1, Math.ceil(rows.length / PER_PAGE));
    if (page >= pages) page = 0;
    var slice = rows.slice(page * PER_PAGE, page * PER_PAGE + PER_PAGE);
    var grid = document.getElementById('show-grid');

    grid.innerHTML = slice.length
      ? slice.map(card).join('')
      : emptyShelf();

    /* Only offer a turn when there are real results behind it. The brief is
       explicit: do not show a working Next when no further results exist. */
    var bar = document.getElementById('turnbar');
    var parts = [];
    if (page > 0) parts.push('<button class="turn back" onclick="SHOW.turn(' + (page - 1) + ')">&#8592; Back</button>');
    if (page + 1 < pages) parts.push('<button class="turn" onclick="SHOW.turn(' + (page + 1) + ')">Turn the corner &#8594;</button>');
    bar.innerHTML = parts.join('');
    document.getElementById('pagenote').textContent =
      rows.length ? ('Stop ' + (page + 1) + ' of ' + pages + ' · ' + rows.length + ' ' +
        seg.label.toLowerCase() + ' deal' + (rows.length === 1 ? '' : 's')) : '';

    renderFilters(rows);
    renderApplied();
    /* The little shelf under Filters: decoration, not navigation, and it
       changes with the category. These objects are cut from Codex's own
       approved mockups rather than drawn here. */
    var shelf = document.getElementById('shelf');
    shelf.innerHTML = '<img src="/img/showroom/shelf-' + seg.key +
      '.webp" alt="" loading="lazy" onerror="this.remove()">';
  }

  /* An empty shelf is where a shopper is most likely to leave. Makeup and
     Tools hold nothing we can show -- their stock is Amazon partner records
     with no image and no price -- so instead of an apology they get the
     partners we are approved with. The fillers already know which eBay
     listings and Amazon names belong to this shelf. */
  function emptyShelf() {
    var anyFilter = Object.keys(active).length || minDiscount || activeStore ||
                    priceMin > 0 || priceMax !== Infinity;
    if (anyFilter) {
      return '<div class="sempty" style="grid-column:1/-1">No ' +
        esc(seg.label.toLowerCase()) + ' deals match these filters right now. ' +
        'Clearing one of them will bring more back.</div>';
    }
    var f = fillers && seg.sub ? fillers['beauty|' + seg.sub] : null;
    var out = '<div class="sempty" style="grid-column:1/-1">' +
      '<b>No store we are approved with stocks ' + esc(seg.label.toLowerCase()) +
      ' yet.</b><br>We only list a product once a partner actually stocks it' +
      ', so this shelf is empty on our side.' +
      (f ? ' Here is what our partners have while we fill it.' : '') + '</div>';
    if (!f) return out;
    if (f.ebay && f.ebay.listings.length) {
      out += f.ebay.listings.slice(0, 6).map(function (p) {
        return '<a class="scard" href="' + esc(p.url) +
          '" target="_blank" rel="sponsored nofollow noopener">' +
          '<div class="pic"><img src="' + esc(p.img) + '" alt="' + esc(p.title) +
          '" loading="lazy" onerror="this.closest(\'.scard\').remove()"></div>' +
          '<div class="body"><div class="store">on eBay</div>' +
          '<div class="ttl">' + esc(p.title) + '</div>' +
          '<div class="price">' + esc(p.price || '') + '</div>' +
          '<div class="view">See it on eBay</div></div></a>';
      }).join('');
    }
    var doors = [['eBay', f.ebay && f.ebay.browse], ['Amazon', f.amazon && f.amazon.browse]]
      .filter(function (d) { return d[1]; });
    if (doors.length) {
      out += '<div class="door-row" style="grid-column:1/-1">' + doors.map(function (d) {
        return '<a class="door" href="' + esc(d[1]) +
          '" target="_blank" rel="sponsored nofollow noopener">Search ' +
          esc(seg.label) + ' on ' + esc(d[0]) + ' &rarr;</a>';
      }).join('') + '</div>';
    }
    return out;
  }

  /* ---------- filters ---------- */

  function renderFilters(pool) {
    var host = document.getElementById('fbody');
    var html = '<div class="fgrp"><h4>Price</h4><div class="prow">' +
      '<input type="number" id="pmin" placeholder="Min" min="0">' +
      '<input type="number" id="pmax" placeholder="Max" min="0"></div>' +
      '<div class="fchips" style="margin-top:9px">' +
      '<button class="fchip" onclick="SHOW.price(0,50)">Under $50</button>' +
      '<button class="fchip" onclick="SHOW.price(50,100)">$50 &ndash; $100</button>' +
      '</div></div>';

    /* DISCOUNT. Built from the real discount field, not a guess: 633 of the
       2,323 showable beauty products carry one. Each threshold shows how many
       products are actually behind it, and a threshold nothing reaches is not
       offered at all -- a filter leading to an empty page is a dead end
       dressed as a choice. */
    var dCounts = [20, 30, 50].map(function (min) {
      return { min: min, n: pool.filter(function (x) {
        return num(x.discount) >= min; }).length };
    }).filter(function (d) { return d.n; });
    if (dCounts.length) {
      html += '<div class="fgrp"><h4>Discount</h4><div class="fchips">' +
        dCounts.map(function (d) {
          return '<button class="fchip' + (minDiscount === d.min ? ' on' : '') +
            '" onclick="SHOW.discount(' + d.min + ')">' + d.min +
            '% or more <i>' + d.n + '</i></button>';
        }).join('') + '</div></div>';
    }

    /* RETAILER. Who you would actually be buying from. The names come from
       the catalogue, so this list shrinks and grows with real stock rather
       than naming stores we no longer carry. */
    var stores = {};
    pool.forEach(function (x) { if (x.store) stores[x.store] = (stores[x.store] || 0) + 1; });
    var sKeys = Object.keys(stores).sort(function (a, b) { return stores[b] - stores[a]; });
    if (sKeys.length > 1) {
      html += '<div class="fgrp"><h4>Retailer</h4><div class="fchips">' +
        sKeys.slice(0, 8).map(function (k) {
          return '<button class="fchip' + (activeStore === k ? ' on' : '') +
            '" onclick="SHOW.store(' + JSON.stringify(k).replace(/"/g, '&quot;') +
            ')">' + esc(k) + ' <i>' + stores[k] + '</i></button>';
        }).join('') + '</div></div>';
    }

    /* The attribute filters exist only where the catalogue can support them.
       Perfume has them because build-facets.py read gender, concentration and
       bottle size out of 1,473 real titles. The other categories do not, and
       inventing a Skin concern filter nothing can answer would be worse than
       having none -- the brief says so and so does common sense. */
    /* Which facet set applies here. Perfume reads gender, concentration,
       bottle size and brand out of titles; skincare reads the product type
       the catalogue already stamps on every item. */
    var set = null;
    if (facets && seg.sub === facets.scope.subcategory) set = facets.facets;
    else if (facets && facets.skincare && seg.sub === facets.skincare.subcategory)
      set = facets.skincare.facets;
    if (set) {
      set.forEach(function (f) {
        var live = {};
        pool.forEach(function (p) {
          var v = (facets.products[p.id] || {})[f.key];
          if (v) live[v] = (live[v] || 0) + 1;
        });
        var picked = pending[f.key] || active[f.key] || [];
        var vals = f.values.filter(function (v) { return live[v.v] || picked.indexOf(v.v) !== -1; });
        var search = '';
        if (f.key === 'b') {
          /* 93 brands will not fit as chips, and an arbitrary top ten hides
             the one a shopper came for. The box filters the list as they
             type; the chips stay, so browsing still works. */
          if (brandQuery) {
            var q = brandQuery.toLowerCase();
            vals = vals.filter(function (v) { return v.v.toLowerCase().indexOf(q) !== -1; });
          }
          search = '<input class="bsearch" id="bq" placeholder="Search brands" value="' +
            esc(brandQuery) + '" oninput="SHOW.brandQuery(this.value)">';
          vals = vals.slice(0, 10);
        }
        if (!vals.length && !search) return;
        html += '<div class="fgrp"><h4>' + esc(f.name) + '</h4>' + search + '<div class="fchips">' +
          vals.map(function (v) {
            return '<button class="fchip' + (picked.indexOf(v.v) !== -1 ? ' on' : '') +
              '" onclick="SHOW.pick(\'' + f.key + '\',' + JSON.stringify(v.v).replace(/"/g, '&quot;') + ')">' +
              esc(v.v) + ' <i>' + (live[v.v] || 0) + '</i></button>';
          }).join('') + '</div></div>';
      });
    }
    host.innerHTML = html;
    var a = document.getElementById('pmin'), b = document.getElementById('pmax');
    if (priceMin > 0) a.value = priceMin;
    if (priceMax !== Infinity) b.value = priceMax;
    [a, b].forEach(function (el) { el.addEventListener('focus', freeze); });
  }

  function renderApplied() {
    var host = document.getElementById('applied');
    var chips = [];
    Object.keys(active).forEach(function (k) {
      active[k].forEach(function (v) {
        chips.push('<span class="achip">' + esc(v) +
          '<button onclick="SHOW.pick(\'' + k + '\',' + JSON.stringify(v).replace(/"/g, '&quot;') +
          ');SHOW.apply()" aria-label="Remove ' + esc(v) + '">&#10005;</button></span>');
      });
    });
    if (minDiscount) {
      chips.push('<span class="achip">' + minDiscount + '% or more' +
        '<button onclick="SHOW.discount(' + minDiscount + ')">&#10005;</button></span>');
    }
    if (activeStore) {
      chips.push('<span class="achip">' + esc(activeStore) +
        '<button onclick="SHOW.store(' + JSON.stringify(activeStore).replace(/"/g, '&quot;') +
        ')">&#10005;</button></span>');
    }
    if (priceMin > 0 || priceMax !== Infinity) {
      chips.push('<span class="achip">$' + priceMin + ' &ndash; ' +
        (priceMax === Infinity ? 'any' : '$' + priceMax) +
        '<button onclick="SHOW.price(0,Infinity);SHOW.apply()">&#10005;</button></span>');
    }
    host.innerHTML = chips.join('');
  }

  function renderTabs() {
    document.getElementById('cat-tabs').innerHTML = SEGMENTS.map(function (s) {
      /* MJ, 8 Dec: a plain golden pill is not enough up there -- he asked
         for a real bottle. Each tab wears a coin cut from Codex's own
         category mockup: the purple flacon for perfume, the cream tube for
         skincare, the pump bottle for hair, the scrub jar for bath. Real
         art, nothing drawn and nothing generated. */
      return '<button class="cat-tab' + (s.key === seg.key ? ' active' : '') +
        '" onclick="SHOW.go(\'' + s.key + '\')">' +
        '<img src="/img/showroom/tab-' + s.key + '.webp" alt="" loading="lazy"' +
        ' onerror="this.remove()">' + esc(s.label) + '</button>';
    }).join('');
  }

  /* ---------- motion control ---------- */

  function freeze() {
    if (frozen) return;
    frozen = true;
    if (raf) { cancelAnimationFrame(raf); raf = null; }
    document.getElementById('motion-toggle').textContent = 'Start the walk';
  }

  /* GUIDED TOUR. Codex looked for play / pause / skip and found only a
     freeze button. The walk is still shopper-driven by default -- that was
     the settled decision -- but Play now carries you along the route on its
     own at a stroll, Pause stops where you stand, and Skip jumps you to the
     next stop on the route rather than the next frame, which is what a
     shopper means by skipping ahead. */
  var tour = null;

  function tourStep() {
    if (frozen) { stopTour(); return; }
    var next = Math.min(FRAMES.length - 1.001, target + 0.012);
    if (next >= FRAMES.length - 1.01) { stopTour(); return; }
    moveTo(next);
    tour = setTimeout(tourStep, 90);
  }

  function startTour() {
    frozen = false;
    document.body.classList.remove('walk-still');
    if (tour) clearTimeout(tour);
    tourStep();
    setTourUi(true);
  }

  function stopTour() {
    if (tour) { clearTimeout(tour); tour = null; }
    setTourUi(false);
  }

  function setTourUi(running) {
    var b = document.getElementById('tour-play');
    if (b) b.textContent = running ? 'Pause' : 'Play the tour';
  }

  var SHOW = {
    playTour: function () { tour ? stopTour() : startTour(); },
    skipStop: function () {
      /* The next landmark, not the next frame. */
      var stops = SEGMENTS.map(function (s) { return s.from - 1; })
                          .filter(function (n) { return n > pos + 0.3; });
      stopTour();
      moveTo(stops.length ? stops[0] : FRAMES.length - 1.001);
    },
    go: function (key) {
      var s = SEGMENTS.filter(function (x) { return x.key === key; })[0];
      if (!s || s.key === seg.key) return;
      seg = s; page = 0; active = {}; pending = {};
      priceMin = 0; priceMax = Infinity;
      renderTabs(); render();
      window.scrollTo({ top: 0 });
      moveTo(pageSpan().start, true);
      moveTo(pageSpan().start + 0.2);
    },
    pick: function (k, v) {
      pending[k] = (pending[k] || (active[k] || []).slice());
      var at = pending[k].indexOf(v);
      if (at === -1) pending[k].push(v); else pending[k].splice(at, 1);
      if (!pending[k].length) delete pending[k];
      freeze();
      renderFilters(filtered());
    },
    price: function (lo, hi) { priceMin = lo; priceMax = hi; freeze(); },
    discount: function (min) {
      minDiscount = (minDiscount === min ? 0 : min); maxDiscount = 0;
      freeze(); render();
    },
    /* What the pin bar calls. min < 0 means All Deals, which clears both
       edges. Clicking the pin that is already on clears them too, matching
       the pin bar on every other department page. */
    band: function (min, max) {
      var same = (minDiscount === min && maxDiscount === (max || 0));
      if (min < 0 || same) { minDiscount = 0; maxDiscount = 0; }
      else { minDiscount = min; maxDiscount = max || 0; }
      freeze(); render();
      return { min: minDiscount, max: maxDiscount };
    },
    /* How many products sit in a band, so the pins can state a true number
       instead of the one baked in at build time. */
    bandCount: function (min, max) {
      return all.filter(function (p) {
        if (!inSegment(p)) return false;
        var d = num(p.discount);
        if (d == null) return false;
        if (min >= 0 && d < min) return false;
        if (max && d > max) return false;
        return true;
      }).length;
    },
    store: function (k) { activeStore = (activeStore === k ? null : k); freeze(); render(); },
    brandQuery: function (v) {
      brandQuery = v; freeze();
      renderFilters(filtered());
      var el = document.getElementById('bq');
      if (el) { el.focus(); el.setSelectionRange(v.length, v.length); }
    },
    apply: function () {
      var a = document.getElementById('pmin'), b = document.getElementById('pmax');
      if (a && a.value !== '') priceMin = Math.max(0, parseFloat(a.value) || 0);
      if (b && b.value !== '') priceMax = parseFloat(b.value) || Infinity;
      active = {};
      Object.keys(pending).forEach(function (k) { active[k] = pending[k].slice(); });
      page = 0;              /* never land on an empty later page */
      render();
      window.scrollTo({ top: 0, behavior: 'smooth' });
    },
    reset: function () {
      active = {}; pending = {}; priceMin = 0; priceMax = Infinity;
      minDiscount = 0; maxDiscount = 0; activeStore = null; brandQuery = ''; page = 0; render();
    },
    turn: turnTo,
    toggleMotion: function () {
      frozen = !frozen;
      if (frozen) stopTour();
      document.getElementById('motion-toggle').textContent =
        frozen ? 'Start the walk' : 'Freeze the view';
      document.body.classList.toggle('walk-still', frozen);
      if (!frozen) onScroll();
    }
  };
  /* ---------- the pin bar ----------

     deals/beauty/index.html is built by scripts/build-department-hubs.py and
     then overwritten by scripts/build-showroom.py, which replaces the body
     but leaves the pin bar standing. The bar's own click handler lives in the
     hub template's inline script and begins

         var grid = document.getElementById('deals'); if (!grid) return;

     Beauty's grid is #show-grid, so that handler quit at the first line and
     all four pins rendered, took the tap, and did nothing -- under labels
     baked at build time that claimed "61 deals" on a page holding none.

     Pointing that handler at #show-grid would not have helped: it filters
     `.card[data-off]` elements and the showroom draws `.scard` with no such
     attribute. The filtering has to happen in the showroom's own pipeline,
     which already had a discount minimum; SHOW.band adds the ceiling the pin
     labels imply. So this is wiring, not a new control -- the same bands, now
     answered by the page they sit on.
  */
  function wirePins() {
    var bar = document.querySelector('.pinbar');
    if (!bar) return;
    var pins = [].slice.call(bar.querySelectorAll('.pinb'));
    if (!pins.length) return;
    var note = bar.querySelector('.pincount');

    function band(b) {
      var min = parseInt(b.getAttribute('data-min'), 10);
      var max = parseInt(b.getAttribute('data-max') || '0', 10) || 0;
      return { min: isNaN(min) ? -1 : min, max: max };
    }

    /* The labels are rewritten from the data the page actually holds. The
       numbers were already on screen; only their truth changes. */
    function relabel() {
      pins.forEach(function (b) {
        var g = band(b), n = SHOW.bandCount(g.min, g.max);
        var base = (b.getAttribute('aria-label') || '').replace(/,? *[\d,]+ deals?$/, '');
        b.setAttribute('aria-label', base + ', ' + n + ' deal' + (n === 1 ? '' : 's'));
        b.hidden = (g.min >= 0 && n === 0);
      });
    }

    bar.addEventListener('click', function (e) {
      var b = e.target.closest ? e.target.closest('.pinb') : null;
      if (!b || !pins.length) return;
      var g = band(b);
      var now = SHOW.band(g.min, g.max);
      var cleared = !now.min && !now.max;
      pins.forEach(function (x) {
        var xg = band(x);
        var on = cleared ? (xg.min < 0) : (xg.min === now.min && xg.max === now.max);
        x.classList.toggle('on', on);
        x.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
      if (note) {
        var shown = document.querySelectorAll('#show-grid .scard').length;
        note.textContent = cleared ? '' :
          shown + ' deal' + (shown === 1 ? '' : 's') + ' in this band';
      }
    });

    relabel();
  }

  window.SHOW = SHOW;

  /* ---------- start ---------- */

  makeLayers();
  moveTo(0, true);
  warm(0);

  function readJSON(url) {
    return fetch(url).then(function (r) {
      var t = r.headers.get('content-type') || '';
      if (!r.ok) throw new Error(url + ' -> HTTP ' + r.status);
      if (t.indexOf('json') === -1) {
        /* Same failure that cost an hour on 8 Dec: a filter replacing a large
           file with HTML at status 200. Say so instead of rendering empty. */
        throw new Error(url + ' served ' + (t || 'no content-type') + ' instead of JSON.' +
          ' Something between this browser and the site is replacing the file.');
      }
      return r.json();
    });
  }

  Promise.all([
    (window.EBF && EBF.fetchCatalog ? EBF.fetchCatalog() : readJSON('/data/catalog.json')),
    readJSON('/data/facets.json').catch(function () { return null; }),
    readJSON('/data/amazon-partners.json').catch(function () { return []; }),
    readJSON('/data/category-fillers.json').catch(function () { return null; })
  ]).then(function (res) {
    fillers = res[3] ? res[3].categories : null;
    var seen = {};
    all = (res[0] || []).concat(res[2] || []).filter(function (p) {
      if (!p || seen[p.id]) return false; seen[p.id] = 1; return true;
    });
    facets = res[1];
    renderTabs();
    render();
    wirePins();
  }).catch(function (e) {
    console.warn('[showroom]', e.message);
    document.getElementById('show-grid').innerHTML =
      '<div class="sempty" style="grid-column:1/-1">The deals could not be loaded in this browser. ' +
      esc(e.message) + '</div>';
  });

  window.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('resize', onScroll);
  document.addEventListener('pointerdown', function (e) {
    if (e.target.closest('.fpanel') || e.target.closest('.scard')) freeze();
  });
  if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    frozen = true;
    document.body.classList.add('walk-still');
    var mt = document.getElementById('motion-toggle');
    if (mt) mt.textContent = 'Start the walk';
  }
})();
