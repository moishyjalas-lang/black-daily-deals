/* ============================================================
   EBF card behaviour — the heart, the bell, the coupon chip.
   22 Dec 2026
   ------------------------------------------------------------
   ONE implementation, loaded on every page that shows a card.

   Why it lives here and not in shared.js: shared.js is not loaded
   on the 241 shelf pages under /deals -- they load amazon-live.js
   only. Putting the handlers in both files is exactly the doubling
   MJ called out ("you keep the old design and the old page, and
   then it doubles"), so there is one file and shared.js defers to
   it.

   Clicks are delegated from the document, not wired with inline
   onclick. That matters because a shelf card is an <a> and the
   heart is a <button> inside it: without preventDefault every tap
   on the heart would also open the affiliate link.
   ============================================================ */
(function (w, d) {
  /* LOAD ME ONCE.
     22 Dec: 274 pages carried <script src="/js/ebf-card.js"> twice --
     the hub builder emitted the tag either side of {PAGE_JS}. Both
     copies ran, so the one delegated click listener was registered
     TWICE, and every click did its work twice:

       * the heart saved the deal and then unsaved it, so on every
         shelf page the wish list silently did nothing. Measured:
         one click on /deals/pets/dog/ left 0 deals saved.
       * the bell watched and unwatched.
       * a coupon copy fired two pop-ups and burned two turns of the
         effect rotation, so three of the four effects never showed.

     Removing the tag fixes today. This guard fixes the next time,
     because the next builder to add a card to a page will reach for
     the same line. A second copy now loads and does nothing. */
  if (w.__ebfCardLoaded) return;
  w.__ebfCardLoaded = true;

  'use strict';
  var WISH = 'bdd_wishlist', ALERTS = 'bdd_alerts', PLAN = 'bdd_plan';

  function read(k) { try { return JSON.parse(localStorage.getItem(k) || '[]'); } catch (e) { return []; } }
  function write(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }

  function toast(msg, kind) {
    if (w.EBF && typeof w.EBF.showToast === 'function') { w.EBF.showToast(msg, kind || ''); return; }
    var t = d.createElement('div');
    t.className = 'ebf-toast' + (kind ? ' ' + kind : '');
    t.textContent = msg;
    d.body.appendChild(t);
    setTimeout(function () { t.classList.add('go'); }, 10);
    setTimeout(function () { t.classList.remove('go'); setTimeout(function () { t.remove(); }, 300); }, 2600);
  }

  /* ---- the wish list -------------------------------------------
     Items are objects. Before 22 Dec the heart saved bare id
     strings while profile.html read objects, so every saved deal
     showed as "Saved Deal" with no title and no price, and remove
     never worked. Old string arrays are migrated on first read so
     nobody loses what they had. */
  function getWishlist() {
    var raw = read(WISH), changed = false;
    if (!Array.isArray(raw)) return [];
    var out = [];
    for (var i = 0; i < raw.length; i++) {
      var it = raw[i];
      if (typeof it === 'string') { out.push({ id: it }); changed = true; }
      else if (it && typeof it === 'object' && it.id) { out.push(it); }
    }
    if (changed) write(WISH, out);
    return out;
  }
  function wishIds() { return getWishlist().map(function (i) { return i.id; }); }

  function cardOf(el) { return el.closest('.deal-card') || el.closest('a.card'); }
  function idOf(card) {
    return card.getAttribute('data-id') || card.getAttribute('data-asin') || '';
  }
  /* Read the deal off the card itself, so the saved list can show a
     real product later instead of the words "Saved Deal". */
  function storeName(card) {
    var el = card.querySelector('.ebf-store-name');
    if (el) {
      var t = (el.getAttribute('title') || el.textContent || '').trim();
      if (t) return t;
    }
    var alt = card.querySelector('.ebf-store-badge');
    if (alt) {
      var a = (alt.getAttribute('alt') || '').trim();
      if (a) return a;
    }
    var ds = (card.getAttribute('data-store') || '').trim();
    if (ds) return ds;
    var n = card.querySelector('.store') || card.querySelector('.card-store');
    var s = n ? n.textContent.trim() : '';
    /* Never record a discount as a shop. If all we can see is "55% off",
       we know less than nothing about the store, so say nothing. */
    return /^[\d.]+%\s*off$/i.test(s) || /^-?\d+%$/.test(s) ? '' : s;
  }

  function dealOf(card) {
    var pick = function (sel) { var n = card.querySelector(sel); return n ? n.textContent.trim() : ''; };
    var img = card.querySelector('.card-img-wrap img, .shot img');
    var link = card.matches('a[href]') ? card : card.querySelector('a[href]');
    return {
      title: pick('.card-title') || pick('.name'),
      /* storeBadge() replaces the store name with MJ's plaque and moves
         the name to the element's title, so textContent is empty by the
         time the heart is pressed. It then fell through to .store, which
         on a shelf card carries the DISCOUNT -- so a saved Amazon deal
         went onto the list with its store recorded as "55% off".
         Measured on /deals/pets/dog/ before this line changed. */
      store: storeName(card),
      /* three card shapes, three price selectors. Reading only
         .price-now left Amazon shelf cards saving with no price at
         all, so the saved page showed a title and nothing else. */
      price: pick('.price-now') || pick('.price .now') || pick('.price'),
      image: img ? img.getAttribute('src') : '',
      url: link ? link.getAttribute('href') : ''
    };
  }

  function toggleWish(btn) {
    var card = cardOf(btn); if (!card) return;
    var id = idOf(card); if (!id) return;
    var list = getWishlist();
    var at = -1;
    for (var i = 0; i < list.length; i++) { if (list[i].id === id) { at = i; break; } }
    var on;
    if (at === -1) {
      var item = dealOf(card);
      item.id = id;
      item.saved_at = new Date().toISOString();
      list.push(item); on = true;
      toast('Saved. It is on your list.', 'success');
    } else {
      list.splice(at, 1); on = false;
      toast('Removed from your list');
    }
    write(WISH, list);
    paintAll('.wish-btn', id, on);
    /* The saved page needs to know, and it cannot listen for the click:
       the delegated handler above runs in the capture phase and calls
       stopPropagation, so nothing downstream ever sees it. An event
       says what happened without anyone having to race for it. */
    try {
      d.dispatchEvent(new CustomEvent('ebf:wishlist', { detail: { id: id, saved: on } }));
    } catch (e) {}
  }

  /* ---- the bell: one free price alert, then the $8 offer -------
     MJ, 22 Dec: everyone gets one free; the second tap pops the $8
     offer. A member on the plan has no limit. */
  function isMember() { try { return !!JSON.parse(localStorage.getItem(PLAN) || 'null'); } catch (e) { return false; } }

  function toggleAlert(btn) {
    var card = cardOf(btn); if (!card) return;
    var id = idOf(card); if (!id) return;
    var list = read(ALERTS);
    var at = list.indexOf(id);
    if (at !== -1) {
      list.splice(at, 1); write(ALERTS, list);
      paintAll('.ebf-alert', id, false);
      toast('Price alert off');
      return;
    }
    if (list.length >= 1 && !isMember()) { upsell(); return; }
    list.push(id); write(ALERTS, list);
    paintAll('.ebf-alert', id, true);
    toast('Watching. We will tell you when it drops.', 'success');
  }

  /* every copy of the same deal on the page follows the tap */
  function paintAll(sel, id, on) {
    var cards = d.querySelectorAll('[data-id="' + (w.CSS && CSS.escape ? CSS.escape(id) : id) + '"]');
    for (var i = 0; i < cards.length; i++) {
      var b = cards[i].querySelector(sel);
      if (b) b.classList.toggle('active', on);
    }
  }

  /* ---- the $8 offer -------------------------------------------
     MJ picked the words on the 22 Dec call. No number is promised:
     "you'll save $8 a day" was rejected on that call because it is
     a claim we cannot back.

     He is making the headline as an image in his own lettering.
     When it lands it goes inside .ebf-up-art and the two <p>s come
     out. */
  function upsell() {
    if (d.getElementById('ebf-upsell')) return;
    var box = d.createElement('div');
    box.id = 'ebf-upsell';
    box.innerHTML =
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
    d.body.appendChild(box);
    function shut() { box.remove(); d.removeEventListener('keydown', esc); }
    function esc(e) { if (e.key === 'Escape') shut(); }
    box.querySelector('.ebf-up-x').onclick = shut;
    box.querySelector('.ebf-up-no').onclick = shut;
    box.querySelector('.ebf-up-back').onclick = shut;
    d.addEventListener('keydown', esc);
    box.querySelector('.ebf-up-go').focus();
  }

  /* ---- the coupon chip ----------------------------------------
     The chip is only ever in the markup when a code really exists,
     so there is no empty state here. */
  /* ---- the coupon-copied pop-up ------------------------------
     MJ made two: one for a computer ending in CTRL + V, one for a
     phone with the clipboard and PASTE AT CHECKOUT. Both are his
     artwork, placed whole -- nothing redrawn, nothing cropped.

     Which one shows is decided by the DEVICE, not the window
     width. A narrow browser on a desktop still has a keyboard, so
     telling that person to "paste at checkout" would be wrong.

     His banners say "your code is ready to paste" but do not carry
     the code itself, so the code goes under them as real selectable
     text. That is the one thing a shopper actually needs if the
     clipboard write failed, and it is also the only part of this
     that has to be legible on a small phone. */
  function hasKeyboard() {
    /* coarse pointer and no hover is a touch device; the UA string is
       a last resort because it lies. */
    try {
      if (w.matchMedia('(any-hover: hover) and (any-pointer: fine)').matches) return true;
      if (w.matchMedia('(any-pointer: coarse)').matches) return false;
    } catch (e) {}
    return !/Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent || '');
  }

  /* ---- one effect per copy, taking turns -----------------------
     MJ, 22 Dec: "make sure you design it like they're all going
     together in a rotation. You know what I mean? Like so it
     doesn't like everything look messy and explosive."

     So: four effects, one at a time, in order, and the position in
     that order is remembered across pages. Copy four coupons and
     you see four different things; copy the same one twice and the
     second is not the same as the first.

     All four are short on purpose -- the longest is 1.6s -- because
     this sits between a shopper and a checkout, not in front of it.
     One canvas, removed when the animation ends, so nothing is left
     running and nothing is painting when nobody is copying.

     Anyone whose device asks for less motion gets the pop-up and no
     effect at all. That is a setting a person chose, not a default
     to work around. */
  var EFFECTS = ['confetti', 'coins', 'sparkles', 'shimmer'];
  var TURN = 'ebf-effect-turn';
  /* MJ's golds, read off his own card artwork rather than picked. */
  var GOLD = ['#f0c86e', '#f4d18b', '#d4a548', '#ffe9b8', '#b8862f', '#e8b954'];

  function calm() {
    try { return w.matchMedia('(prefers-reduced-motion: reduce)').matches; }
    catch (e) { return false; }
  }

  function nextEffect() {
    var n = 0;
    try { n = parseInt(localStorage.getItem(TURN) || '0', 10) || 0; } catch (e) {}
    try { localStorage.setItem(TURN, String((n + 1) % EFFECTS.length)); } catch (e) {}
    return EFFECTS[n % EFFECTS.length];
  }

  function canvas() {
    var c = d.createElement('canvas');
    c.className = 'ebf-fx';
    c.width = w.innerWidth; c.height = w.innerHeight;
    d.body.appendChild(c);
    return c;
  }

  /* A burst of gold paper from the button that was pressed. */
  function fxConfetti(x, y) {
    var c = canvas(), g = c.getContext('2d'), bits = [], i;
    for (i = 0; i < 170; i++) {
      var a = Math.random() * Math.PI * 2, v = 5 + Math.random() * 13;
      bits.push({ x: x, y: y, vx: Math.cos(a) * v, vy: Math.sin(a) * v - 5,
                  w: 5 + Math.random() * 7, h: 3 + Math.random() * 5,
                  r: Math.random() * 6.28, vr: (Math.random() - .5) * .5,
                  c: GOLD[(Math.random() * GOLD.length) | 0] });
    }
    run(c, g, bits, 1500, function (p, t) {
      p.vy += .42; p.vx *= .99; p.x += p.vx; p.y += p.vy; p.r += p.vr;
      g.save(); g.globalAlpha = 1 - t; g.translate(p.x, p.y); g.rotate(p.r);
      g.fillStyle = p.c; g.fillRect(-p.w / 2, -p.h / 2, p.w, p.h * Math.abs(Math.cos(p.r)));
      g.restore();
    });
  }

  /* Coins pouring down the screen. MJ: it says "you just saved
     money" better than paper does. */
  function fxCoins() {
    var c = canvas(), g = c.getContext('2d'), bits = [], i;
    for (i = 0; i < 80; i++) {
      /* They start just above the fold, not a screen and a half above
         it: at 1.7s and ~11px a frame, a coin launched 800px up never
         reaches the glass, and most of the shower was invisible. */
      bits.push({ x: Math.random() * c.width, y: -30 - Math.random() * c.height * .34,
                  vy: 9 + Math.random() * 10, rad: 8 + Math.random() * 9,
                  f: Math.random() * 6.28, vf: .12 + Math.random() * .13,
                  c: GOLD[(Math.random() * GOLD.length) | 0] });
    }
    run(c, g, bits, 1700, function (p, t) {
      p.y += p.vy; p.f += p.vf;
      var squash = Math.abs(Math.cos(p.f));
      g.save(); g.globalAlpha = 1 - t * t;
      g.translate(p.x, p.y); g.scale(Math.max(squash, .12), 1);
      g.beginPath(); g.arc(0, 0, p.rad, 0, 6.2832);
      g.fillStyle = p.c; g.fill();
      g.lineWidth = 2; g.strokeStyle = 'rgba(90,60,10,.55)'; g.stroke();
      g.restore();
    });
  }

  /* Small four-point stars lifting off the button. */
  function fxSparkles(x, y) {
    var c = canvas(), g = c.getContext('2d'), bits = [], i;
    for (i = 0; i < 95; i++) {
      var a = Math.random() * Math.PI * 2, v = 2 + Math.random() * 9;
      bits.push({ x: x, y: y, vx: Math.cos(a) * v, vy: Math.sin(a) * v - 2.5,
                  s: 3 + Math.random() * 7, c: GOLD[(Math.random() * GOLD.length) | 0] });
    }
    run(c, g, bits, 1250, function (p, t) {
      p.vy += .12; p.x += p.vx; p.y += p.vy; p.vx *= .965; p.vy *= .965;
      var s = p.s * (1 - t);
      g.save(); g.globalAlpha = 1 - t; g.translate(p.x, p.y);
      g.fillStyle = p.c; g.beginPath();
      g.moveTo(0, -s); g.quadraticCurveTo(0, 0, s, 0);
      g.quadraticCurveTo(0, 0, 0, s); g.quadraticCurveTo(0, 0, -s, 0);
      g.quadraticCurveTo(0, 0, 0, -s); g.fill(); g.restore();
    });
  }

  /* Light catching gold: a sweep across the card itself, no canvas.
     The quietest of the four, which is the point of a rotation. */
  function fxShimmer(card) {
    if (!card) return fxSparkles(w.innerWidth / 2, w.innerHeight / 2);
    var sh = d.createElement('span');
    sh.className = 'ebf-shimmer';
    card.appendChild(sh);
    setTimeout(function () { sh.remove(); }, 1000);
  }

  function run(c, g, bits, ms, step) {
    var began = null;
    function frame(now) {
      if (began === null) began = now;
      var t = (now - began) / ms;
      if (t >= 1) { c.remove(); return; }
      g.clearRect(0, 0, c.width, c.height);
      for (var i = 0; i < bits.length; i++) step(bits[i], t);
      requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }

  function celebrate(btn) {
    if (calm()) return;
    var r = btn && btn.getBoundingClientRect
      ? btn.getBoundingClientRect()
      : { left: w.innerWidth / 2, top: w.innerHeight / 2, width: 0, height: 0 };
    var x = r.left + r.width / 2, y = r.top + r.height / 2;

    /* 24 Dec. MJ: "when someone presses it has a big personal effect of
       confetti WITH coins."
 
       This used to rotate: one press got confetti, the next got coins, the
       next a shimmer. Rotating was a way of keeping the page from feeling
       repetitive, but it meant the celebration he designed -- confetti and
       coins together -- was never what a shopper actually saw. Copying a
       code is the single thing this page is for, and it happens once or
       twice a visit, so it gets the whole effect every time.
 
       Sparkles and shimmer stay as the garnish on top, alternating, so
       there is still some variety inside a celebration that is always
       recognisably the same one. */
    fxConfetti(x, y);
    fxCoins();
    if (nextEffect() === 'sparkles') fxSparkles(x, y);
    else fxShimmer(cardOf(btn));
  }

  /* ---- the coupon-copied pop-up ------------------------------
     MJ made two banners: one for a computer ending in CTRL + V,
     one for a phone with the clipboard and PASTE AT CHECKOUT. Both
     are his artwork, placed whole -- nothing redrawn, nothing
     cropped.

     22 Dec, on the call: "when someone copies it to the clip where
     that message comes up, a tiny pop up for a few seconds of
     fades". So his artwork stays and the behaviour changes: it is
     small, it sits at the bottom of the screen instead of taking
     it over, there is no backdrop in the way, and it fades out on
     its own after three and a half seconds. The shopper is on
     their way to a checkout; the page under it should stay usable.

     Which banner shows is decided by the DEVICE, not the window
     width. A narrow browser on a desktop still has a keyboard, so
     telling that person to "paste at checkout" would be wrong.

     His banners say "your code is ready to paste" but do not carry
     the code itself, so the code goes under them as real selectable
     text. That is the one thing a shopper actually needs if the
     clipboard write failed. */
  /* `copied` says whether the clipboard actually took it. The popup used to
     claim "Coupon copied" either way, which is a lie on any browser that
     refuses the clipboard -- and then it closed itself after 3.5 seconds,
     before anyone could copy the code by hand. */
  function couponPopup(code, copied) {
    var old = d.getElementById('ebf-coupon-pop');
    if (old) old.remove();
    var art = hasKeyboard()
      ? '/assets/design/card/coupon-copied-desktop.jpg'
      : '/assets/design/card/coupon-copied-phone.jpg';
    var box = d.createElement('div');
    box.id = 'ebf-coupon-pop';
    box.setAttribute('role', 'status');
    box.innerHTML =
      '<div class="ebf-cp-box">' +
        '<button class="ebf-cp-x" aria-label="Close">&times;</button>' +
        '<img class="ebf-cp-art" src="' + art + '" alt="Coupon copied">' +
        '<div class="ebf-cp-code"><span class="ebf-cp-label">' +
          (copied ? 'Copied \u2014 your code' : 'Your code') + '</span>' +
          '<code>' + String(code).replace(/[<>&"]/g, '') + '</code></div>' +
        (copied ? '' :
          '<button class="ebf-cp-copy" type="button">Copy code</button>') +
      '</div>';
    d.body.appendChild(box);
    /* one frame later, so the fade-in actually runs */
    setTimeout(function () { box.classList.add('up'); }, 12);
    var timer = null;
    function shut() {
      clearTimeout(timer);
      box.classList.remove('up');
      d.removeEventListener('keydown', esc);
      setTimeout(function () { box.remove(); }, 320);
    }
    function esc(e) { if (e.key === 'Escape') shut(); }
    box.querySelector('.ebf-cp-x').onclick = shut;
    d.addEventListener('keydown', esc);

    /* A button press is a FRESH user gesture, and that is the whole point of
       this retry: a clipboard write refused during the card tap is often
       allowed from a deliberate press on a button that says "Copy code".
       The code is selectable either way, so a shopper is never stuck. */
    var again = box.querySelector('.ebf-cp-copy');
    if (again) {
      again.onclick = function () {
        clearTimeout(timer);
        var ok = writeClipboard(code);
        if (ok && ok.then) {
          ok.then(function () {
            again.textContent = 'Copied';
            again.classList.add('done');
            timer = setTimeout(shut, 1200);
          }, function () {
            again.textContent = 'Press and hold the code to copy';
            again.disabled = true;
          });
        }
      };
    }

    /* Only close itself when the copy succeeded. If it did not, the code has
       to stay on screen long enough to be read or copied by hand. */
    if (copied) timer = setTimeout(shut, 3500);
  }

  /* One place that tries the clipboard, so the chip and the popup's retry
     button behave identically. Returns the promise where there is one.

     writeText works without any prompt in a secure context DURING a user
     gesture -- there is no "allow clipboard" dialog for writing in Chrome,
     only for reading. What makes it fail is the document not being focused,
     a browser that withholds it, or a non-secure context. So the call is
     made as early in the gesture as possible and its failure is handled
     honestly rather than hidden. */
  function writeClipboard(code) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      try { return navigator.clipboard.writeText(code); }
      catch (e) { /* fall through to the textarea */ }
    }
    try {
      var ta = d.createElement('textarea');
      ta.value = code;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.top = '0';
      ta.style.opacity = '0';
      d.body.appendChild(ta);
      ta.select();
      ta.setSelectionRange(0, code.length);   /* iOS needs the range */
      var ok = d.execCommand('copy');
      d.body.removeChild(ta);
      return ok ? { then: function (f) { f(); return this; } }
                : { then: function (f, g) { if (g) g(); return this; } };
    } catch (e) {
      return { then: function (f, g) { if (g) g(); return this; } };
    }
  }

  function copyCoupon(btn) {
    var code = btn.getAttribute('data-coupon') || '';
    if (!code) return;

    /* MJ, 23 Dec: "you didn't make that when you click the coupon the whole
       confetti effect ... I tried. Nothing happened."

       He was right, and it was not the reduce-motion guard. The celebration
       used to sit inside a done() that only ran when the clipboard write
       RESOLVED:

           navigator.clipboard.writeText(code).then(done, () => couponPopup(code));

       writeText rejects with NotAllowedError whenever the page does not hold
       the clipboard -- a tab that is not focused, a browser that withholds
       it, any non-secure context. On rejection only the popup ran. Measured
       on the live site: popup yes, canvases zero, reduce-motion off. The
       effect was never reaching a shopper whose browser refused the
       clipboard, and nothing said so.

       Two rules now. The clipboard is attempted FIRST and synchronously, so
       it still sits inside the user gesture and has the best chance of being
       allowed -- putting the popup first would move focus and lose it. And
       the feedback a person gets for tapping is never hostage to a
       permission they did not grant: the celebration fires from the click
       itself, whatever the clipboard decides. */
    var attempt = writeClipboard(code);

    celebrate(btn);
    btn.classList.add('copied');
    setTimeout(function () { btn.classList.remove('copied'); }, 1800);

    if (attempt && attempt.then) {
      attempt.then(
        function () { couponPopup(code, true); },
        function () { couponPopup(code, false); }
      );
    } else {
      couponPopup(code, false);
    }
  }

  /* ---- "checked X ago" -----------------------------------------
     MJ, 22 Dec: the card "has to have a time where it was
     verified". Every product carries last_verified, so this is a
     real reading, never a decoration. Deliberately vague past a day
     because a precise clock time on a stale price reads as more
     certainty than we have. */
  function ago(iso) {
    if (!iso) return '';
    var t = Date.parse(iso);
    if (isNaN(t)) return '';
    var mins = Math.floor((Date.now() - t) / 60000);
    if (mins < 2) return 'just now';
    if (mins < 60) return mins + ' min ago';
    var hrs = Math.floor(mins / 60);
    if (hrs < 24) return hrs + (hrs === 1 ? ' hour ago' : ' hours ago');
    var days = Math.floor(hrs / 24);
    if (days === 1) return 'yesterday';
    if (days < 30) return days + ' days ago';
    return 'over a month ago';
  }
  function stampChecked(card) {
    if (card.querySelector('.ebf-checked')) return;
    var iso = card.getAttribute('data-verified');
    var when = ago(iso);
    if (!when) return;
    var body = card.querySelector('.card-body') || card.querySelector('.info');
    if (!body) return;
    var el = d.createElement('span');
    el.className = 'ebf-checked';
    el.innerHTML = 'Price checked <b>' + when + '</b>';
    try { el.title = 'We last confirmed this price at ' + new Date(iso).toLocaleString(); } catch (e) {}
    body.appendChild(el);
  }

  /* ---- MJ's store badges ---------------------------------------
     A gold plaque for every store we carry -- 36 of them, cut from
     his "Our Proud Partners" sheet. The store line shows his badge
     where there is one and falls back to plain text where there is
     not, so a store he has not drawn simply reads as its name.

     Keyed on the lowercased name because the catalogue and the live
     Amazon rows disagree on case. Inline rather than fetched: 36
     short strings cost less than a request on every page. */
  var BADGES = {
    "abelssoft int": 'abelssoft-int.png',
    "amazon": 'amazon.png',
    "anker solix": 'anker-solix.png',
    "best vet care": 'best-vet-care.png',
    "botanic choice": 'botanic-choice.png',
    "braceability": 'braceability.png',
    "budget pet care": 'budget-pet-care.png',
    "canada pet care": 'canada-pet-care.png',
    "click & grow": 'click-grow.png',
    "corel corporation": 'corel-corporation.png',
    "dhgate": 'dhgate.png',
    "diecast": 'diecast.png',
    "flowers fast": 'flowers-fast.png',
    "fragrancenet.com": 'fragrancenet-com.png',
    "fragranceshop.com": 'fragranceshop-com.png',
    "gamefly": 'gamefly.png',
    "geekbuying": 'geekbuying.png',
    "giftcards.com": 'giftcards-com.png',
    "groundluxe": 'groundluxe.png',
    "mowrator": 'mowrator.png',
    "nordpass": 'nordpass.png',
    "nordvpn": 'nordvpn.png',
    "perfumania.com": 'perfumania-com.png',
    "rexing": 'rexing.png',
    "silverrushstyle": 'silverrushstyle.png',
    "surfshark": 'surfshark.png',
    "swan & edgar": 'swan-edgar.png',
    "switchbot": 'switchbot.png',
    "tech for less": 'tech-for-less.png',
    "tenergy": 'tenergy.png',
    "torras": 'torras.png',
    "trampoline parts and supply": 'trampoline-parts-and-supply.png',
    "verb products": 'verb-products.png',
    "waterdrop": 'waterdrop.png',
    "ebay": 'ebay.png',
    "zchocolat": 'zchocolat.png'
  };
  function storeBadge(card) {
    var el = card.querySelector('.ebf-store-name');
    if (!el || el.querySelector('img')) return;
    var name = (el.textContent || '').trim();
    var file = BADGES[name.toLowerCase()];
    if (!file) return;
    el.innerHTML = '<img class="ebf-store-badge" src="/assets/design/card/stores/' +
      file + '" alt="' + name.replace(/"/g, '&quot;') + '" loading="lazy">';
    el.setAttribute('title', name);
  }

  /* ---- "REG." before the old price, and his button -------------
     22 Dec, with two more pieces of artwork: the price set as
     "$4.87  REG. $10.47" with the old price struck through, and a
     gold "See this deal" button.

     REG. is a word, not a picture, so it is set in the card's own
     type rather than pasted as an image -- that way it stays sharp
     at any size and reads to a screen reader. It is only ever added
     where there IS an old price; a card with one price says one
     price, because "REG." with nothing after it would be a claim
     about a price that does not exist.

     The button is his artwork, placed whole. It goes under the
     price because that is where a shopper looks last, and because
     the deal pages have no outbound link of their own -- until now
     the only way out was knowing the whole card was clickable,
     which is not something a shopper should have to guess. */

  /* ---- THE PRICE THAT IS TOO OLD TO SHOW -----------------------
     An emergency takeover, not a cosmetic one.

     WHAT GOES WRONG WITHOUT IT
     Live Amazon rows carry expires_at and the live_prices_fresh view
     drops them the moment they pass it, so a dead price engine stops
     serving prices rather than serving stale ones. That part works.
     But the page does not go blank when a live row disappears -- it
     falls back to the price baked into the HTML at build time, and
     that one has no expiry at all. It is drawn exactly like a live
     price, in the same gold, with no way for a shopper to tell.

     So the failover existed and it failed INTO an unmarked stale
     price. Measured on 23 Dec with everything healthy: 14 cards on
     the audio shelf were already past 24 hours. If the price engine
     or the nightly build stopped, that number only grows, silently,
     and nothing on the site would say so.

     WHY 24 HOURS AND NOT A NUMBER WE LIKED
     The Amazon Associates IP Licence, clause 2(h), is the strictest
     rule we are under: a price read from their API may be displayed
     for 24 hours. Past that we are not allowed to show it, and more
     to the point a shopper who clicks a price that moved yesterday
     has been misled by us, which is the whole thing this site is
     supposed not to do.

     WHAT TAKES OVER
     The price is not hidden -- hiding it would leave a card that
     looks broken. It is demoted: shown struck through as what it
     WAS, with the live figure to be had at the retailer. The button
     still works, the link still earns, and the card stops making a
     claim it cannot stand behind. Everything else on the card --
     his frame, the gem pill, the coupon, the store badge -- is
     untouched.

     The page also counts what it demoted and leaves it on
     window.__ebfStale, which is what scripts/check-stale-prices.py
     reads from the live site to raise the alert. The takeover is
     silent to the shopper and loud to us, which is the right way
     round. */
  var PRICE_MAX_AGE_H = 24;

  function staleGuard(card) {
    if (card.__ebfStaleChecked) return;
    card.__ebfStaleChecked = true;

    var iso = card.getAttribute('data-verified');
    if (!iso) return;                       /* no claim made, nothing to demote */
    var t = Date.parse(iso);
    if (!t || isNaN(t)) return;

    var hours = (Date.now() - t) / 3600000;
    if (hours <= PRICE_MAX_AGE_H) return;

    var now = card.querySelector('.price-now') || card.querySelector('.price .now');
    if (!now || card.querySelector('.ebf-stale')) return;

    w.__ebfStale = (w.__ebfStale || 0) + 1;

    /* struck through, and plainly labelled. .ebf-stale is what the CSS
       uses to drop the gold gradient -- a greyed-out price must not keep
       the styling that says "this is the live figure". */
    now.classList.add('ebf-stale');
    card.setAttribute('data-stale-hours', Math.round(hours));

    var note = d.createElement('span');
    note.className = 'ebf-stale-note';
    note.textContent = 'Price not confirmed today \u2014 check at the store';
    try {
      note.title = 'We last confirmed this price ' + Math.round(hours) +
                   ' hours ago. We only show a price as current for ' +
                   PRICE_MAX_AGE_H + ' hours, so this one is shown as what it was.';
    } catch (e) {}

    var body = card.querySelector('.card-body') || card.querySelector('.info') || card;
    body.appendChild(note);
  }

  function priceAndButton(card) {
    var was = card.querySelector('.price-was') || card.querySelector('.price .was');
    if (was && !was.querySelector('.ebf-reg') && !/REG/i.test(was.textContent || '')) {
      var txt = (was.textContent || '').trim();
      if (txt) {
        was.textContent = '';
        var reg = d.createElement('span');
        reg.className = 'ebf-reg';
        reg.textContent = 'REG.';
        var amt = d.createElement('span');
        amt.className = 'ebf-was-amt';
        amt.textContent = txt;
        was.appendChild(reg);
        was.appendChild(amt);
      }
    }
    if (card.querySelector('.ebf-see')) return;
    var bar = card.querySelector('.card-price') || card.querySelector('.price');
    if (!bar) return;
    var go = d.createElement('span');
    go.className = 'ebf-see';
    /* If his button ever fails to load, the card keeps a plain gold
       one rather than an empty strip with nothing to press. */
    go.innerHTML = '<img src="/assets/design/card/see-deal.webp" alt="See this deal" ' +
                   'loading="lazy" decoding="async" ' +
                   'onerror="var s=this.parentNode;s.className=\'ebf-see plain\';' +
                   's.textContent=\'See this deal\'">';
    /* MJ, 22 Dec: "I want to see the deal on top". His two pieces of
       artwork are the same height and stack: the button, then the
       price under it. So the button goes BEFORE the price, not after. */
    card.insertBefore(go, bar);
  }

  /* ---- MJ's gem discount pills ---------------------------------
     22 Dec, with the sheet: eighteen pills, 15% off to 100% off, a
     different gem at every step, each one with its own gold frame
     and its own glow. They are his artwork, cut out of his sheet and
     placed whole -- nothing redrawn, nothing cropped, nothing
     recoloured, and the caption text under each one on his sheet is
     left behind rather than coming along for the ride.

     WHICH PILL. The card knows the real discount; the pill is chosen
     by rounding DOWN to his nearest step, so a 32% deal wears his
     30% pill and never claims the 35% one. Under 15% there is no
     pill at all -- that is the site's own floor, and inventing a
     "10% OFF" pill he never drew would be worse than showing
     nothing. 100% is his, exactly, for a genuine free.

     The real figure stays in the markup for screen readers and for
     the sorting that reads data-off, so nothing downstream breaks.

     SIZE. MJ: "make sure it's not too big if it's exactly." The
     pills run about two and a half times as wide as they are tall,
     so the height is set and the width follows -- his proportions,
     never squashed to fit a box. */
  var OFF_STEPS = [100,95,90,85,80,75,70,65,60,55,50,45,40,35,30,25,20,15];

  function offStep(pct) {
    if (!isFinite(pct) || pct < 15) return 0;
    for (var i = 0; i < OFF_STEPS.length; i++) {
      if (pct >= OFF_STEPS[i]) return OFF_STEPS[i];
    }
    return 0;
  }

  /* The homepage department showcase is not a deal card -- it is a
     department tile with the shelf's best three listed under it --
     but its discount was a plain gold lozenge with "28% off"
     written in it, which is the old look sitting on the home page
     beside his cards. MJ, 22 Dec: "sometimes on the home page you
     made that it's not our card still fix that as well and
     everywhere with our design."

     So the same pill goes on those too. They carry the percentage
     in their own text and nothing else, so the number is read from
     there. */
  function showcasePills(root) {
    var tags = (root || d).querySelectorAll('.ds-save');
    for (var i = 0; i < tags.length; i++) {
      var tag = tags[i];
      if (tag.querySelector('img')) continue;
      var m = (tag.textContent || '').match(/(\d{1,3})\s*%/);
      if (!m) continue;
      var pct = parseInt(m[1], 10);
      var step = offStep(pct);
      if (!step) continue;
      tag.innerHTML = '<img class="ebf-off-pill" src="/assets/design/card/off/' +
        step + '.webp" alt="' + pct + '% off" loading="lazy" decoding="async">';
      tag.setAttribute('title', pct + '% off');
      tag.classList.add('has-pill');
    }
  }

  function offPill(card) {
    var tag = card.querySelector('.off');
    if (tag && tag.querySelector('img')) return;

    /* MJ, 22 Dec: "the stores didn't get that also the new version ...
       not only Amazon".

       He was right, and the reason was that the pill replaced an
       EXISTING tag and most cards never had one. Amazon's cards are
       built in the browser and always carry a .off; the static shelf
       cards and the home page only carry one when their builder
       happened to write it. Measured before this: Amazon 125 of 125
       cards with a pill, Geekbuying 7 of 17, Tech For Less 0 of 4,
       and nothing at all on the home page.

       So where a card has a real discount and no tag, the tag is
       made. The number is the card's own data-off, which every
       builder writes, so this never invents a discount -- a card
       with data-off of -1 has no was-price and still gets nothing. */
    if (!tag) {
      var pctAttr = parseInt(card.getAttribute('data-off') || '', 10);
      /* The home page's cards carry no data-off at all -- they are built
         by a different path and only ever had the two prices. Where the
         attribute is missing, the percentage is worked out from those two
         numbers, which is the same arithmetic the rest of the card does.
         Nothing is invented: no old price, no pill. */
      if (!isFinite(pctAttr) || pctAttr <= 0) {
        var money = function (sel) {
          var n = card.querySelector(sel);
          if (!n) return 0;
          var v = parseFloat(String(n.textContent).replace(/[^0-9.]/g, ''));
          return isFinite(v) ? v : 0;
        };
        var nowV = money('.price-now') || money('.price .now');
        var wasV = money('.price-was') || money('.price .was');
        if (nowV > 0 && wasV > nowV) pctAttr = Math.round((wasV - nowV) / wasV * 100);
      }
      if (!isFinite(pctAttr) || pctAttr < 15) return;
      var host = card.querySelector('.card-store') || card.querySelector('.store')
              || card.querySelector('.card-body') || card.querySelector('.info');
      if (!host) return;
      tag = d.createElement('span');
      tag.className = 'off';
      tag.textContent = pctAttr + '% off';
      host.appendChild(tag);
    }
    /* the number, from the attribute the card was built with, and
       only from its own words if there is no attribute */
    var pct = parseInt(card.getAttribute('data-off') || '', 10);
    if (!isFinite(pct) || pct <= 0) {
      var m = (tag.textContent || '').match(/(\d{1,3})\s*%/);
      pct = m ? parseInt(m[1], 10) : 0;
    }
    var step = offStep(pct);
    if (!step) return;
    var label = pct + '% off';
    tag.innerHTML = '<img class="ebf-off-pill" src="/assets/design/card/off/' +
      step + '.webp" alt="' + label + '" loading="lazy" decoding="async" ' +
      'onerror="this.closest(\'.off\').textContent=this.alt;' +
      'this.closest(\'.off\').classList.remove(\'has-pill\')">';
    tag.setAttribute('title', label);
    tag.classList.add('has-pill');

    /* MJ, 23 Dec: "the 50% off ... blends in you can't see it ... make
       like our percent offs a little bit on the card a little bit".

       He was right and the screenshot showed why. The pill is a dark
       sapphire gem and it was sitting inline in the store row, which is
       dark brown -- 59px wide, dark on dark, next to the Amazon badge.
       His artwork was doing nothing because of where it was, not because
       of what it is.

       So it moves onto the photo. The product shot is cream, the gem is
       deep blue and gold, and the pill now straddles the bottom edge of
       the shot -- partly on the picture, partly on the card body, which
       is literally what he asked for. It reads as pinned ON the card
       rather than printed INTO it.

       The tag element moves rather than being redrawn, so a card that
       has no .shot (the home-page tiles are built differently) simply
       keeps it where it was and nothing breaks. */
    /* Two card shapes carry a photo, and they name its wrapper
       differently: the shelf and home cards use .shot, the search and
       black-friday cards use .card-img-wrap. Checking only the first is how
       a fix ends up live on three pages out of five, which MJ has had to
       point out before. The home showcase rows (.ds-row) are a compact list
       with a thumbnail rather than a photo card, so they keep the tag
       inline -- there is no photo there to sit on. */
    var shot = card.querySelector('.shot') || card.querySelector('.card-img-wrap');
    if (shot && tag.parentNode !== shot) {
      shot.appendChild(tag);
      tag.classList.add('on-shot');
    }
  }

  /* ---- Amazon's own deal badge, and its countdown --------------
     MJ, 22 Dec: "lightning deal, limited-time badge, end time,
     percent claimed. Only what Amazon actually returns."

     What Amazon returns, settled by probe run 51165932205 rather
     than by reading a docs page: dealDetails carries a badge
     ("Ends in "), a startTime, an endTime and an accessType. Two of
     ten ASINs asked about were on a deal and carried it.

     What Amazon does NOT return, anywhere in this API: a
     percent-claimed figure. It is not here, so the card does not
     show one. A made-up "70% claimed" is the kind of thing that
     makes a deals site worthless.

     The countdown is read from Amazon's OWN end time, so it stops
     being claimed on the minute the deal stops -- not whenever our
     price cache happens to turn over. Once it is past, the whole
     strip is removed rather than showing a negative. */
  function untilText(iso) {
    var ends = Date.parse(iso);
    if (!ends || isNaN(ends)) return '';
    var left = ends - Date.now();
    if (left <= 0) return '';
    var mins = Math.floor(left / 60000);
    if (mins < 60) return mins + (mins === 1 ? ' minute' : ' minutes');
    var hrs = Math.floor(mins / 60);
    if (hrs < 24) return hrs + (hrs === 1 ? ' hour' : ' hours');
    var days = Math.floor(hrs / 24);
    return days + (days === 1 ? ' day' : ' days');
  }

  function dealBadge(card) {
    if (card.querySelector('.ebf-deal')) return;
    var badge = (card.getAttribute('data-deal-badge') || '').trim();
    var ends = (card.getAttribute('data-deal-ends') || '').trim();
    var left = ends ? untilText(ends) : '';
    if (!badge && !left) return;
    /* Amazon's badge is often "Ends in " with the time meant to follow,
       so the two are joined rather than stacked. A badge with no end
       time stands on its own; an end time with no badge gets our own
       plain wording, which claims nothing Amazon did not say. */
    /* The space matters. Amazon sends this badge as "Ends in " WITH a
       trailing space, because the time is meant to follow it -- 505 rows
       carry exactly that. But the badge is read through .trim() above, which
       strips that space, so "Ends in" + "12 hours" rendered on the live site
       as "Ends in12 hours". Joining with an explicit space fixes it without
       depending on what Amazon did or did not leave on the end. */
    var text = badge && left
             ? (/\bin$/i.test(badge) ? badge + ' ' + left
                                     : badge + ' - ends in ' + left)
             : badge ? badge
             : 'Ends in ' + left;
    var body = card.querySelector('.card-body') || card.querySelector('.info');
    if (!body) return;
    var el = d.createElement('span');
    el.className = 'ebf-deal';
    el.textContent = text;
    if (ends) {
      try { el.title = 'Amazon says this deal ends at ' + new Date(ends).toLocaleString(); } catch (e) {}
    }
    body.insertBefore(el, body.firstChild);
  }

  /* ---- the store's live coupon ---------------------------------
     MJ, 22 Dec: coupons from CJ, "automatic ... expire codes on
     their end date".

     Where the code comes from: data/store-coupons.json, written by
     scripts/import-cj-coupons.py from CJ's Link Search API. CJ's
     GraphQL endpoint has no coupon data at all -- probe run
     51154960257 asked its whole schema and found not one query and
     not one type that mentions a coupon -- so the REST endpoint is
     the only place this exists.

     A coupon belongs to a STORE, not to a product: CJ issues
     "HDAYSALE" for Budget Pet Care, and it is good on all 160 of
     their products. So it is attached here, by store name, rather
     than baked into 160 cards by six different builders.

     EXPIRY IS CHECKED HERE TOO, not only in the importer. The file
     is served from a cache and the importer runs on a schedule, so
     a shopper can be looking at a page older than the coupon on it.
     A code that fails at the checkout costs more than no code at
     all, so the end date is read again at the moment the chip would
     go on. Belt and braces, deliberately.

     Nothing is shown while the file is still loading, and nothing
     at all if it fails: no code, no chip. The chip never appears
     empty and never greys out. */
  /* Amazon's clip coupons are PER PRODUCT, not per store, and they carry no
     code: a shopper clips them on Amazon's own page at checkout. So they
     need their own file, their own lookup and their own chip -- one that
     does not pretend there is anything to copy. */
  var AMZ_COUPONS = null;                    // asin -> record
  var AMZ_BUILT = '';
  var AMZ_MAX_AGE_H = 24;

  function amazonCouponsFresh() {
    if (!AMZ_COUPONS || !AMZ_BUILT) return false;
    var b = Date.parse(AMZ_BUILT);
    if (isNaN(b)) return false;
    return (Date.now() - b) < AMZ_MAX_AGE_H * 3600 * 1000;
  }

  function amazonCoupon(card) {
    if (!amazonCouponsFresh()) return null;
    var id = card.getAttribute('data-id') || '';
    if (!id) return null;
    var c = AMZ_COUPONS[id];
    if (!c) return null;
    /* Each entry says when its SOURCE confirmed it, which is not when our
       file was written. A stale entry inside a fresh file is still stale. */
    var seen = Date.parse(c.seen || '');
    if (isNaN(seen)) return null;
    if ((Date.now() - seen) >= AMZ_MAX_AGE_H * 3600 * 1000) return null;
    return c;
  }

  /* Re-read the coupon file on an open page.

     The coupon file is rewritten every couple of hours, but a page that was
     already open went on showing the copy it fetched when it loaded -- so a
     coupon that expired at noon was still on screen at four. js/keep-fresh.js
     calls this on its hourly pass.

     It is the same loader, not a second one, so there is exactly one place
     that decides what a coupon is and when it is too old to show. */
  function reloadAmazonCoupons() {
    amzSettled = false;
    loadAmazonCoupons();
  }

  function loadAmazonCoupons() {
    try {
      var x = new XMLHttpRequest();
      x.open('GET', '/data/amazon-coupons.json', true);
      x.onreadystatechange = function () {
        if (x.readyState !== 4) return;
        if (x.status >= 200 && x.status < 300) {
          try {
            var j = JSON.parse(x.responseText);
            AMZ_COUPONS = (j && j.products) || {};
            AMZ_BUILT = (j && j.built) || '';
            if (j && j.maxAgeHours) AMZ_MAX_AGE_H = j.maxAgeHours;
          } catch (e) { AMZ_COUPONS = {}; }
        } else {
          AMZ_COUPONS = {};        /* no file yet is normal, not an error */
        }
        amzSettled = true;
        replayWaitingCards();
      };
      x.send();
    } catch (e) { AMZ_COUPONS = {}; amzSettled = true; }
  }

  /* Cards already on the page were upgraded before either coupon file
     arrived, so the ones that were waiting get another pass.
     
     BOTH files must have settled first. The first version replayed as soon
     as either arrived, and splice() empties the queue -- so whichever
     landed first consumed every waiting card while the other file was still
     in flight, and those cards got no chip from it and were never queued
     again. Measured: 0 clip chips AND 0 CJ chips, where there had been 33.
     A flag each, and the replay waits for the pair. */
  var cjSettled = false, amzSettled = false;

  function replayWaitingCards() {
    if (!cjSettled || !amzSettled) return;
    var pending = couponWait.splice(0, couponWait.length);
    for (var i = 0; i < pending.length; i++) couponChip(pending[i]);
  }

  var COUPONS = null;                        // null = not loaded yet
  var COUPON_BUILT = '';                     // when the file was written
  var couponWait = [];

  function loadCoupons() {
    if (COUPONS !== null) return;
    COUPONS = {};
    try {
      var x = new XMLHttpRequest();
      x.open('GET', '/data/store-coupons.json', true);
      x.onload = function () {
        if (x.status < 200 || x.status >= 300) {
          cjSettled = true; replayWaitingCards(); return;
        }
        try {
          var j = JSON.parse(x.responseText);
          COUPONS = (j && j.stores) || {};
          COUPON_BUILT = (j && j.built) || '';
        } catch (e) { COUPONS = {}; }
        cjSettled = true;
        replayWaitingCards();
      };
      x.send();
    } catch (e) {}
  }

  /* How old the coupon file may be before it stops being believed.
     The importer runs with the CJ refresh every three hours, so eight
     hours is nearly three missed runs -- long enough not to flicker
     on one hiccup, short enough that a code withdrawn by the shop is
     not still on a card tomorrow.

     This matters because the end date is not the only way a coupon
     dies. CJ can pull a link at any time, and then the only signal is
     that it stopped appearing in the feed -- which this file can only
     show by being rebuilt without it. If the rebuild has not happened,
     the file is a claim nobody has checked, so it is not shown.

     A shopper typing a dead code at a checkout is the one failure that
     costs more than showing nothing at all. */
  var COUPON_MAX_AGE_H = 8;

  function couponsFresh() {
    if (!COUPONS || !COUPON_BUILT) return false;
    var built = Date.parse(COUPON_BUILT);
    if (isNaN(built)) return false;
    return (Date.now() - built) < COUPON_MAX_AGE_H * 3600 * 1000;
  }

  function liveCoupon(store) {
    if (!COUPONS || !store) return null;
    if (!couponsFresh()) return null;
    var c = COUPONS[String(store).trim().toLowerCase()];
    if (!c || !c.code) return null;
    if (c.ends) {
      var ends = Date.parse(c.ends + 'Z');
      if (!isNaN(ends) && ends <= Date.now()) return null;   // it has run out
    }
    return c;
  }

  /* MJ, on the call: "if a coupon makes the price lower, why don't we just
     show the low price to attract more attention?"

     Good idea, with one rule attached: BESIDE the real price, never instead
     of it. An Amazon clip coupon can be targeted at some shoppers, capped,
     or simply gone by the time someone reaches the basket. If the card
     showed only the lower figure and a shopper could not get it, that is
     us misleading them -- which is the one thing this site is built not to
     do. So the real price stays exactly where it is, in his gold, and the
     coupon price sits under it saying plainly what it depends on. */
  function couponPrice(card, amz) {
    if (!card || card.querySelector('.ebf-coupon-price')) return;
    var now = card.querySelector('.price-now') || card.querySelector('.price .now');
    if (!now) return;
    var paid = parseFloat(String(now.textContent).replace(/[^0-9.]/g, ''));
    if (!isFinite(paid) || paid <= 0) return;

    var after = amz.live ? Number(amz.pay) : (amz.kind === 'percent')
      ? paid * (1 - amz.value / 100)
      : paid - amz.value;

    /* A coupon worth more than the item is a parse error, not a free
       product. Say nothing rather than promise nothing-to-pay. */
    if (!isFinite(after) || after <= 0 || after >= paid) return;

    var line = d.createElement('span');
    line.className = 'ebf-coupon-price';
    if(amz.live) line.setAttribute('data-ebf-live-price','');
    /* his gem again, same reason: no invented glyphs */
    line.innerHTML =
      '<img class="ebf-clip-gem sm" src="/assets/design/card/chip-coupon.png" ' +
      'alt="" width="64" height="64" loading="lazy" decoding="async" ' +
      'onerror="this.remove()"><span></span>';
    line.querySelector('span').textContent = amz.live ? 'You pay $'+after.toFixed(2)+' after coupon' : '$' + after.toFixed(2) + ' with coupon';
    line.setAttribute('title',
      'Clip the coupon on Amazon to pay this. Coupons can be limited or ' +
      'withdrawn, so the price above is what you pay without it.');
    /* Appended to the CARD, not into .price. That row is flex with
       flex-wrap:nowrap, so a child cannot break onto a second line there --
       the first attempt sat beside REG. and ran 150px past the card's right
       edge. As the card's own last child it is a plain block under the
       price, which is where a conditional price belongs. */
    card.appendChild(line);
  }

  function couponChip(card) {
    if (!card || card.querySelector('.ebf-coupon')) return;
    var strip = card.querySelector('.ebf-strip');
    if (!strip) return;
    var el = card.querySelector('.ebf-store-name');
    var store = el ? (el.getAttribute('title') || el.textContent || '').trim() : '';
    if (!store) return;
    if (!cjSettled || !amzSettled) {
      /* one of the two files is still in flight; come back to this card */
      if (couponWait.length < 400) couponWait.push(card);
      return;
    }
    /* A product coupon beats a store-wide one: it is this item's own offer
       and it is the larger saving nine times in ten. */
    var amz = amazonCoupon(card);
    try { var liveOffer=card.getAttribute('data-ebf-live-offer'); if(liveOffer) amz=JSON.parse(liveOffer); } catch(e) {}
    if (amz) {
      /* The chip celebrates. It is NOT a link and NOT a copy button.

         MJ, 29 Dec: "there isn't even a coupon to copy over there. The
         whole effect is gone."

         He was right, and it was not a regression. An Amazon clip coupon
         carries NO CODE -- zero of 39 entries have one, because the
         coupon is a tick-box on Amazon's own product page. So the chip
         was built as a plain span: honest, and completely dead to the
         touch. His confetti fired on store codes and on none of the
         Amazon items.

         Two things it must NOT become:

         A copy button -- there is no code, and his copied-banner artwork
         says in his own lettering that a code is ready to paste. Showing
         it would print a lie in his own design.

         An <a> -- the CARD is already an <a> to the product on Amazon.
         An anchor inside an anchor is invalid, and browsers unpick the
         nesting in ways that break both. The first build of this fix did
         exactly that and the chip silently stayed a span, because it
         looked for an anchor INSIDE a card that was itself the anchor.

         So it stays a span and gains one thing: a press fires his full
         celebration, then the click carries on up to the card, which
         already opens the Amazon page where the tick-box is. Something
         happens when you press it, it goes where it should, and nothing
         is promised that cannot be delivered. */
      var tag = d.createElement('span');
      tag.className = 'ebf-coupon ebf-coupon-clip';
      if(amz.live) tag.setAttribute('data-ebf-live-chip','');
      tag.addEventListener('click', function () {
        /* No preventDefault and no stopPropagation: the click must keep
           travelling to the card so the shopper still reaches Amazon. */
        try { celebrate(tag); } catch (err) {}
      });
      tag.setAttribute('title', amz.text + ' \u2014 tick the coupon box on Amazon');
      /* Never a COPY button: there is no code, so a control offering to
         copy would promise an action it cannot perform.

         The SHORT form is shown, not the source's sentence. "Apply $4.50
         coupon" ran past the right edge of the card on the first build --
         the strip is narrow and the chip cannot wrap without pushing the
         heart and bell out of line. The scissors already says "clip", so
         the words only need to carry the amount. The full wording stays in
         the title for anyone who hovers. */
      /* $4.50, not $4.5. A price missing its trailing zero reads as a typo
         on a card whose whole job is quoting money accurately. */
      /* MJ's own coupon gem, not a drawn stand-in. The first build used a
         scissors character, which is exactly the placeholder he has told me
         never to use -- his artwork or nothing. chip-coupon.png is the round
         gem from his coupon pill; the amount sits beside it. */
      var amount = (amz.kind === 'percent')
        ? (Math.round(amz.value * 10) / 10) + '%'
        : '$' + Number(amz.value).toFixed(2);
      tag.innerHTML =
        '<img class="ebf-clip-gem" src="/assets/design/card/chip-coupon.png" ' +
        'alt="" width="64" height="64" loading="lazy" decoding="async" ' +
        'onerror="this.remove()">' +
        '<span class="ebf-clip-amt"></span>';
      tag.querySelector('.ebf-clip-amt').textContent = amount + ' coupon';
      strip.appendChild(tag);
      couponPrice(card, amz);
      return;
    }

    var c = liveCoupon(store);
    if (!c) return;
    var btn = d.createElement('button');
    btn.type = 'button';
    btn.className = 'ebf-coupon';
    btn.setAttribute('data-coupon', c.code);
    btn.setAttribute('title', (c.title || 'Coupon') + ' - copy this code');
    /* The picture's alt already names the code, but a button should say
       what it DOES, not what is on it. */
    btn.setAttribute('aria-label', 'Copy coupon code ' + c.code);
    btn.innerHTML = '<img src="/assets/design/card/coupon-pill.png" alt="Coupon ' +
      String(c.code).replace(/[<>&"]/g, '') + '" width="100" height="30">';
    strip.insertBefore(btn, strip.firstChild);
  }

  /* ---- bring the other card types into the same shape ----------
     Besides .deal-card and a.card the site builds .bf-card on Black
     Friday and .amz-card on search. Their inner classes are renamed
     to the standard ones here and the SAME upgrade runs over them.
     A new card type needs one line in this table. */
  var FAMILIES = [
    /* 'bf-prices' is PLURAL in the markup. This table said 'bf-price'
       for weeks, so the wrapper was never renamed while its child WAS:
       the .was ended up inside .bf-prices, the rule 'a.card .price .was'
       could not match it, and it fell back to the browser's default link
       colour -- rgb(0,0,238). That is the blue MJ kept reporting, on 12
       of 26 cards on the home page. 'bf-now' was missing for the same
       reason. Both spellings are kept so either markup normalises. */
    { sel: '.bf-card',  map: { 'bf-shot':'shot', 'bf-off':'off', 'bf-info':'info',
                               'bf-name':'name', 'bf-store':'store',
                               'bf-prices':'price', 'bf-price':'price',
                               'bf-now':'now', 'bf-was':'was' } },
    { sel: '.amz-card', map: { 'amz-badge':'off', 'amz-name':'name', 'amz-store':'store',
                               'amz-price':'price', 'amz-was':'was' } }
  ];
  function normalise(root) {
    for (var f = 0; f < FAMILIES.length; f++) {
      var fam = FAMILIES[f];
      var cards = (root || d).querySelectorAll(fam.sel);
      for (var i = 0; i < cards.length; i++) {
        var c = cards[i];
        if (c.classList.contains('card')) continue;
        for (var from in fam.map) {
          var kids = c.querySelectorAll('.' + from);
          for (var k = 0; k < kids.length; k++) {
            kids[k].classList.remove(from);
            kids[k].classList.add(fam.map[from]);
          }
        }
        c.classList.add('card');
      }
    }
  }

  /* ---- upgrade a card built before this file --------------------
     The shelf pages carry static cards baked in at build time. Any
     card without the strip is brought up to the EBF structure here,
     at load, so all 241 pages are covered without regenerating them
     and the next build cannot reintroduce the split.

     Additive and idempotent: it moves nodes that already exist and
     never invents a price, a discount or a coupon. */
  function upgrade(card) {
    if (!card || card.querySelector('.ebf-strip')) return;

    if (!card.getAttribute('data-id')) {
      var href = card.getAttribute('href') || '';
      var slug = href.split('/').filter(Boolean).pop() || '';
      if (slug) card.setAttribute('data-id', slug.replace(/\.html$/, ''));
    }

    var shot = card.querySelector('.shot') || card.querySelector('.card-img-wrap');
    var off = card.querySelector('.shot .off') || card.querySelector('.info > .off');
    var store = card.querySelector('.store') || card.querySelector('.card-store');
    if (store && !store.querySelector('.ebf-store-name')) {
      var nm = d.createElement('span');
      nm.className = 'ebf-store-name';
      while (store.firstChild && store.firstChild.nodeType === 3) nm.appendChild(store.firstChild);
      if (!nm.textContent.trim() && store.childNodes.length) nm.textContent = store.textContent.trim();
      store.insertBefore(nm, store.firstChild);
    }
    if (off && store) store.appendChild(off);

    var price = card.querySelector('.price');
    if (price && !price.querySelector('.now')) {
      for (var i = 0; i < price.childNodes.length; i++) {
        var n = price.childNodes[i];
        if (n.nodeType === 3 && n.textContent.trim()) {
          var sp = d.createElement('span');
          sp.className = 'now';
          sp.textContent = n.textContent.trim();
          price.replaceChild(sp, n);
          break;
        }
      }
    }

    var strip = d.createElement('div');
    strip.className = 'ebf-strip';
    strip.innerHTML =
      '<span class="ebf-sp"></span>' +
      '<button type="button" class="wish-btn" aria-label="Save this deal" title="Save this deal">' +
        '<img src="/assets/design/card/icon-heart.png" alt="" width="25" height="22" loading="lazy" decoding="async"></button>' +
      '<button type="button" class="ebf-alert" aria-label="Alert me when the price drops" title="Alert me when the price drops">' +
        '<img src="/assets/design/card/icon-bell.png" alt="" width="17" height="27" loading="lazy" decoding="async"></button>';
    if (shot && shot.nextSibling) card.insertBefore(strip, shot.nextSibling);
    else if (shot) card.appendChild(strip);
    else card.insertBefore(strip, card.firstChild);

    if (price && price.parentElement !== card) card.appendChild(price);
  }

  function upgradeAll(root) {
    normalise(root);
    showcasePills(root);
    var cards = (root || d).querySelectorAll('a.card, .deal-card, .bf-card, .amz-card');
    for (var i = 0; i < cards.length; i++) {
      upgrade(cards[i]);
      stampChecked(cards[i]);
      storeBadge(cards[i]);
      couponChip(cards[i]);
      dealBadge(cards[i]);
      offPill(cards[i]);
      priceAndButton(cards[i]);
      staleGuard(cards[i]);
    }
  }

  /* ---- one delegated listener for the whole page --------------- */
  d.addEventListener('click', function (e) {
    var el = e.target;
    if (!el || !el.closest) return;
    var hit = el.closest('.wish-btn');
    if (hit) { e.preventDefault(); e.stopPropagation(); toggleWish(hit); return; }
    hit = el.closest('.ebf-alert');
    if (hit) { e.preventDefault(); e.stopPropagation(); toggleAlert(hit); return; }
    hit = el.closest('.ebf-coupon');
    if (hit) {
      /* ONLY hijack the click if there is something to copy.
         ------------------------------------------------------------------
         MJ, 24 Dec: "I copied it, nothing popped up, nothing came up. I'm
         clicking the coupon."
 
         He was clicking an Amazon CLIP coupon. Those carry no code -- you
         tick them on Amazon's own page -- so the chip is deliberately a
         <span> and not a button. But it still wears .ebf-coupon, so this
         handler caught it, called preventDefault() and stopPropagation(),
         and only THEN discovered there was nothing to copy and returned in
         silence.
 
         So the click did worse than nothing: it cancelled the card's own
         link to Amazon, which is the one place the coupon can actually be
         clipped. Eight of the twelve coupons on /coupons/ are this kind, so
         he was twice as likely to hit a dead one as a working one.
 
         Now the click is only swallowed when a code exists. With no code it
         falls through to the card's link and the shopper lands on the
         product page, which is exactly where they need to be. */
      if (hit.getAttribute('data-coupon')) {
        e.preventDefault(); e.stopPropagation(); copyCoupon(hit);
      }
      return;
    }
  }, true);

  /* Cards arrive after this file runs (Amazon rows land async), so
     the saved and watching states are painted whenever new ones
     appear rather than once at load. */
  function paintNew(root) {
    var saved = wishIds(), watching = read(ALERTS);
    var cards = (root || d).querySelectorAll('.deal-card[data-id], a.card[data-id]');
    for (var i = 0; i < cards.length; i++) {
      var id = idOf(cards[i]);
      var h = cards[i].querySelector('.wish-btn');
      var b = cards[i].querySelector('.ebf-alert');
      if (h) h.classList.toggle('active', saved.indexOf(id) !== -1);
      if (b) b.classList.toggle('active', watching.indexOf(id) !== -1);
    }
  }
  d.addEventListener('DOMContentLoaded', function () {
    loadCoupons();
    loadAmazonCoupons();
    upgradeAll();
    paintNew();
    new MutationObserver(function (muts) {
      for (var i = 0; i < muts.length; i++) {
        for (var j = 0; j < muts[i].addedNodes.length; j++) {
          var n = muts[i].addedNodes[j];
          if (n.nodeType === 1) { upgradeAll(n.parentNode || d); paintNew(n.parentNode || d); }
        }
      }
    }).observe(d.body, { childList: true, subtree: true });
  });

  /* ONE CARD BUILDER.
     ------------------------------------------------------------------
     D5 on the checklist: the home page built .bf-card markup inline,
     search.html built .card-img-wrap/.card-body, the shelves built a
     third shape, and a change to one never reached the other two. That
     is the doubling MJ called out on 22 Dec.

     js/everyday.js was written against the shelf shape and kept its own
     copy of this function. Building the /coupons/ page on 24 Dec would
     have made a third copy, so the function moved here instead and both
     callers use it. Anything that needs a card from a data row calls
     EBFCard.make(row) and gets the same element the shelves use.

     row: {title, url, image, price, original_price, discount, store}
     opts.note: a short line under the price (the coupon pages use it for
     "Apply 10% coupon", which is a tick box on Amazon, not a code).

     Feed text goes in with textContent, never innerHTML. A title is a
     merchant's string and it only takes one with a tag in it. */
  function makeCard(row, opts) {
    opts = opts || {};
    var a = document.createElement('a');
    a.className = 'card';
    a.href = row.url || row.affiliate_url || '#';
    a.target = '_blank';
    a.rel = 'sponsored nofollow noopener';
    if (row.id) a.setAttribute('data-id', row.id);
    if (row.discount) a.setAttribute('data-off', row.discount);
    if (row.price) a.setAttribute('data-price', row.price);
    if (row.store) a.setAttribute('data-store', row.store);

    var shot = '';
    if (row.image) {
      /* a dead photograph hides its whole card rather than showing a
         broken-image box -- see the 9 Geekbuying rows found on 24 Dec */
      shot = '<div class="shot"><img src="' + String(row.image).replace(/"/g, '&quot;') +
             '" alt="" loading="lazy" onerror="this.closest(\'.card\').style.display=\'none\'">' +
             (row.discount ? '<span class="off">' + row.discount + '% off</span>' : '') +
             '</div>';
    }
    var was = (row.original_price && Number(row.original_price) > Number(row.price))
      ? '<span class="was">' + cardMoney(row.original_price) + '</span>' : '';

    a.innerHTML = shot +
      '<div class="info">' +
        '<div class="name"></div>' +
        '<div class="store"></div>' +
      '</div>' +
      '<div class="price"><span class="now">' + cardMoney(row.price) + '</span>' + was + '</div>' +
      (opts.note ? '<div class="cp-note-line"></div>' : '');
    a.querySelector('.name').textContent = row.title || '';
    a.querySelector('.store').textContent = row.store || '';
    if (opts.note) a.querySelector('.cp-note-line').textContent = opts.note;
    return a;
  }

  function cardMoney(n) {
    var v = Number(n);
    return isFinite(v) ? '$' + v.toFixed(2) : '';
  }

  /* ------------------------------------------------------------------
     THE LIVE CARD -- one builder for every card drawn from the database.

     Until 30 Dec 2026 this lived inside js/amazon-live.js, so only the
     shelves could draw MJ's EBF card (photo, heart-and-bell strip, store
     line with the discount tag, gem corners). The homepage could not, and
     had its cards baked into index.html by a nightly build instead. Moved
     here so the shelves and the homepage draw the identical card from one
     place; js/amazon-live.js now calls this.

     row is a deals_live / live_prices_fresh row:
       {store, external_id, title, image_url, affiliate_url, price,
        original_price, fetched_at, deal_badge, deal_ends, coupon_label}
     Titles go in with textContent: they are somebody else's string. */
  function liveMoney(n) {
    return '$' + Number(n).toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  }
  /* EBF scanner v7.3 */
  // Refresh only cards near the viewport. Never retain an unconfirmed live offer.
  var liveCouponCards=new Set(), couponRefreshTimer=0, couponRefreshing=false;
  function registerLiveCouponCard(card) {
    liveCouponCards.add(card);
    clearTimeout(couponRefreshTimer);
    couponRefreshTimer=setTimeout(refreshLiveCoupons,150);
  }
  async function refreshLiveCoupons() {
    if(couponRefreshing) return;
    couponRefreshing=true;
    var cards=Array.from(liveCouponCards).filter(function(c){
      if(!c.isConnected) { liveCouponCards.delete(c); return false; } return true;
    });
    var cfg=w.EBF_SUPABASE||{}, base=cfg.url||'https://ncdmhmgkurfphdrjvhin.supabase.co';
    var key=cfg.publishableKey||'sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j';
    function clearOffer(c) {
      c.removeAttribute('data-ebf-live-offer');
      c.querySelectorAll('[data-ebf-live-chip],[data-ebf-live-price]').forEach(function(n){n.remove()});
    }
    try {
      for(var i=0;i<cards.length;i+=100) {
        var group=cards.slice(i,i+100), ids=group.map(function(c){return c.getAttribute('data-id')})
          .filter(function(id){return /^[A-Z0-9]{10}$/.test(id||'')});
        if(!ids.length) continue;
        var q=new URLSearchParams({store:'eq.Amazon',external_id:'in.('+ids.join(',')+')',
          select:'external_id,coupon_kind,coupon_value,coupon_label,pay_after_coupon'});
        var r=await fetch(base+'/rest/v1/deals_live?'+q,{headers:{apikey:key},cache:'no-store',
          signal:AbortSignal.timeout(15000)});
        if(!r.ok) throw Error('Coupon refresh failed');
        var rows=await r.json(), map=new Map(rows.map(function(x){return [x.external_id,x]}));
        group.forEach(function(c) {
          var row=map.get(c.getAttribute('data-id')); clearOffer(c);
          if(!row||!row.coupon_label||!['money','percent'].includes(row.coupon_kind)||
            !(Number(row.coupon_value)>0)||!(Number(row.pay_after_coupon)>0)) return;
          var old=c.querySelector('.ebf-coupon-clip'); if(old) old.remove();
          var oldPrice=c.querySelector('.ebf-coupon-price'); if(oldPrice) oldPrice.remove();
          c.setAttribute('data-ebf-live-offer',JSON.stringify({kind:row.coupon_kind,value:Number(row.coupon_value),
            text:row.coupon_label,pay:Number(row.pay_after_coupon),live:true}));
          couponChip(c);
        });
      }
    } catch(e) { cards.forEach(clearOffer); }
    finally { couponRefreshing=false; }
  }
  setInterval(refreshLiveCoupons,300000);

  function liveCard(row) {
    var p = Number(row.price), o = Number(row.original_price);
    var off = (p && o && o > p) ? Math.round((o - p) / o * 100) : -1;
    var store = row.store || 'Amazon';
    var a = document.createElement('a');
    a.className = 'card';
    a.setAttribute('data-off', String(off));
    if (p) a.setAttribute('data-price', p.toFixed(2));
    a.setAttribute('data-store', store);
    if (store === 'Amazon') a.setAttribute('data-amazon', '1');
    a.href = row.affiliate_url ||
      (store === 'Amazon' ? 'https://www.amazon.com/dp/' + row.external_id : '#');
    a.target = '_blank';
    a.rel = 'sponsored nofollow noopener';
    a.setAttribute('data-id', row.external_id || '');
    if (row.fetched_at) a.setAttribute('data-verified', row.fetched_at);
    if (row.deal_badge) a.setAttribute('data-deal-badge', row.deal_badge);
    if (row.deal_ends) a.setAttribute('data-deal-ends', row.deal_ends);
    if (row.coupon_label) a.setAttribute('data-coupon', row.coupon_label);
    if(store==='Amazon' && /^[A-Z0-9]{10}$/.test(row.external_id||'')) registerLiveCouponCard(a);

    var gems = '<i class="ebf-gem tl"></i><i class="ebf-gem tr"></i>' +
               '<i class="ebf-gem bl"></i><i class="ebf-gem br"></i>';
    var shot = '';
    if (row.image_url) {
      shot = '<div class="shot"><img src="' + String(row.image_url).replace(/"/g, '&quot;') +
             '" alt="" loading="lazy" onerror="this.closest(\'.card\').style.display=\'none\'"></div>';
    }
    var strip =
      '<div class="ebf-strip"><span class="ebf-sp"></span>' +
        '<button type="button" class="wish-btn" aria-label="Save this deal" title="Save this deal">' +
          '<img src="/assets/design/card/icon-heart.png" alt="" width="25" height="22" loading="lazy" decoding="async"></button>' +
        '<button type="button" class="ebf-alert" aria-label="Alert me when the price drops" title="Alert me when the price drops">' +
          '<img src="/assets/design/card/icon-bell.png" alt="" width="17" height="27" loading="lazy" decoding="async"></button>' +
      '</div>';
    a.innerHTML = shot + strip +
      '<div class="info">' +
        '<div class="name"></div>' +
        '<div class="store"><span class="ebf-store-name"></span>' +
          (off >= 0 ? '<span class="off">' + off + '% off</span>' : '') +
        '</div>' +
      '</div>' +
      '<div class="price"><span class="now">' + (p ? liveMoney(p) : '') + '</span>' +
        (off >= 0 ? '<span class="was">' + liveMoney(o) + '</span>' : '') +
      '</div>' +
      (row.coupon_label ? '<div class="cp-note-line"></div>' : '') + gems;
    a.querySelector('.name').textContent = row.title || row.external_id || '';
    a.querySelector('.ebf-store-name').textContent = store;
    if (row.coupon_label) a.querySelector('.cp-note-line').textContent = row.coupon_label;
    if (!shot) a.classList.add('noshot');
    return a;
  }

  w.EBFCard = {
    getWishlist: getWishlist, wishIds: wishIds,
    getAlerts: function () { return read(ALERTS); },
    isMember: isMember, upsell: upsell, paint: paintNew, upgrade: upgradeAll,
    reloadCoupons: reloadAmazonCoupons,
    make: makeCard,
    live: liveCard
  };
})(window, document);
