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
  function dealOf(card) {
    var pick = function (sel) { var n = card.querySelector(sel); return n ? n.textContent.trim() : ''; };
    var img = card.querySelector('.card-img-wrap img, .shot img');
    var link = card.matches('a[href]') ? card : card.querySelector('a[href]');
    return {
      title: pick('.card-title') || pick('.name'),
      store: pick('.ebf-store-name') || pick('.store') || pick('.card-store'),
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

  function couponPopup(code) {
    var old = d.getElementById('ebf-coupon-pop');
    if (old) old.remove();
    var desktop = hasKeyboard();
    var art = desktop
      ? '/assets/design/card/coupon-copied-desktop.jpg'
      : '/assets/design/card/coupon-copied-phone.jpg';
    var box = d.createElement('div');
    box.id = 'ebf-coupon-pop';
    box.innerHTML =
      '<div class="ebf-cp-back"></div>' +
      '<div class="ebf-cp-box" role="dialog" aria-modal="true" aria-label="Coupon copied">' +
        '<button class="ebf-cp-x" aria-label="Close">&times;</button>' +
        '<img class="ebf-cp-art" src="' + art + '" alt="Coupon copied">' +
        '<div class="ebf-cp-code"><span class="ebf-cp-label">Your code</span>' +
          '<code>' + String(code).replace(/[<>&"]/g, '') + '</code></div>' +
      '</div>';
    d.body.appendChild(box);
    function shut() { box.remove(); d.removeEventListener('keydown', esc); }
    function esc(e) { if (e.key === 'Escape') shut(); }
    box.querySelector('.ebf-cp-x').onclick = shut;
    box.querySelector('.ebf-cp-back').onclick = shut;
    d.addEventListener('keydown', esc);
    /* a celebration should not outstay its welcome */
    setTimeout(function () { if (d.body.contains(box)) shut(); }, 7000);
  }

  function copyCoupon(btn) {
    var code = btn.getAttribute('data-coupon') || '';
    if (!code) return;
    function done() {
      couponPopup(code);
      btn.classList.add('copied');
      setTimeout(function () { btn.classList.remove('copied'); }, 1800);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(code).then(done, function () { couponPopup(code); });
    } else {
      var t = d.createElement('textarea');
      t.value = code; t.style.position = 'fixed'; t.style.opacity = '0';
      d.body.appendChild(t); t.select();
      try { d.execCommand('copy'); } catch (e) {}
      d.body.removeChild(t);
      couponPopup(code);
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
    if (hit) { e.preventDefault(); e.stopPropagation(); copyCoupon(hit); return; }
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

  w.EBFCard = {
    getWishlist: getWishlist, wishIds: wishIds,
    getAlerts: function () { return read(ALERTS); },
    isMember: isMember, upsell: upsell, paint: paintNew, upgrade: upgradeAll
  };
})(window, document);
