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
  function copyCoupon(btn) {
    var code = btn.getAttribute('data-coupon') || '';
    if (!code) return;
    function done() {
      toast('Coupon copied: ' + code, 'success');
      btn.classList.add('copied');
      setTimeout(function () { btn.classList.remove('copied'); }, 1800);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(code).then(done, function () { toast('Coupon code: ' + code); });
    } else {
      var t = d.createElement('textarea');
      t.value = code; t.style.position = 'fixed'; t.style.opacity = '0';
      d.body.appendChild(t); t.select();
      try { d.execCommand('copy'); done(); } catch (e) { toast('Coupon code: ' + code); }
      d.body.removeChild(t);
    }
  }

  /* ---- "checked X ago" -----------------------------------------
     MJ, 22 Dec: the card "has to have a time where it was
     verified". Every product in the catalogue carries
     last_verified, so this is a real reading of when the price was
     last confirmed, never a decoration.

     It is deliberately vague past a day ("yesterday", "3 days
     ago") because a precise clock time on a stale price reads as
     more certainty than we have. */
  function ago(iso) {
    if (!iso) return '';
    var t = Date.parse(iso);
    if (isNaN(t)) return '';
    var mins = Math.floor((Date.now() - t) / 60000);
    if (mins < 0) return 'just now';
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
    el.title = 'We last confirmed this price at ' + new Date(iso).toLocaleString();
    body.appendChild(el);
  }

  /* ---- upgrade a card that was built before this file ----------
     The 241 shelf pages under /deals carry static cards baked into
     the HTML at build time. On one audio shelf that was 31 old
     cards sitting next to 129 new ones -- the exact doubling MJ
     called out. Rather than regenerate 241 pages (and leave the
     next build to re-introduce it), any card that lacks the gems is
     brought up to the EBF structure here, at load.

     This is additive and idempotent: it moves nodes that already
     exist, it never invents a price, a discount or a coupon. */
  /* ---- bring the other card types into the same shape ----------
     MJ, 22 Dec: "everywhere where there's a card that I have inside
     it has to have that design immediately."

     Besides .deal-card and a.card the site still built two more
     product cards with their own class prefixes: .bf-card on the
     Black Friday page and .amz-card on search. Rather than style
     each one separately -- which is how the site ended up with
     three looks in the first place -- their inner classes are
     renamed to the standard ones here, and then the SAME upgrade
     runs over them. One implementation, four card types.

     A new card type only needs a line in this table. */
  var FAMILIES = [
    { sel: '.bf-card',  map: { 'bf-shot':'shot', 'bf-off':'off', 'bf-info':'info',
                               'bf-name':'name', 'bf-store':'store', 'bf-price':'price',
                               'bf-was':'was' } },
    { sel: '.amz-card', map: { 'amz-badge':'off', 'amz-name':'name', 'amz-store':'store',
                               'amz-price':'price', 'amz-was':'was' } }
  ];
  function normalise(root) {
    for (var f = 0; f < FAMILIES.length; f++) {
      var fam = FAMILIES[f];
      var cards = (root || d).querySelectorAll(fam.sel);
      for (var i = 0; i < cards.length; i++) {
        var c = cards[i];
        if (c.classList.contains('card')) continue;   /* already done */
        for (var from in fam.map) {
          var kids = c.querySelectorAll('.' + from);
          for (var k = 0; k < kids.length; k++) {
            kids[k].classList.remove(from);
            kids[k].classList.add(fam.map[from]);
          }
        }
        /* the Amazon partner card carries no photo and no price by
           design -- the Associates licence forbids storing either --
           so it keeps its note and simply has no .shot. */
        c.classList.add('card');
      }
    }
  }

  var GEMS = ['tl', 'tr', 'bl', 'br'];
  function upgrade(card) {
    if (!card || card.querySelector('.ebf-gem')) return;

    /* an id, so the heart knows which deal it belongs to */
    if (!card.getAttribute('data-id')) {
      var href = card.getAttribute('href') || '';
      var slug = href.split('/').filter(Boolean).pop() || '';
      if (slug) card.setAttribute('data-id', slug.replace(/\.html$/, ''));
    }

    /* the discount comes OFF the photo and onto the store line */
    var shot = card.querySelector('.shot');
    var off = card.querySelector('.shot .off') || card.querySelector('.info > .off');
    var store = card.querySelector('.store');
    if (store && !store.querySelector('.ebf-store-name')) {
      var name = d.createElement('span');
      name.className = 'ebf-store-name';
      while (store.firstChild && store.firstChild.nodeType === 3) name.appendChild(store.firstChild);
      if (!name.textContent.trim() && store.childNodes.length) name.textContent = store.textContent.trim();
      store.insertBefore(name, store.firstChild);
    }
    if (off && store) store.appendChild(off);

    /* the price's bare text node becomes .now so it can be styled */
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

    /* the control strip, under the photo */
    if (!card.querySelector('.ebf-strip')) {
      var strip = d.createElement('div');
      strip.className = 'ebf-strip';
      strip.innerHTML =
        '<span class="ebf-sp"></span>' +
        '<button type="button" class="wish-btn" aria-label="Save this deal" title="Save this deal">' +
          '<img src="/assets/design/card/icon-heart.png" alt="" width="25" height="22"></button>' +
        '<button type="button" class="ebf-alert" aria-label="Alert me when the price drops" title="Alert me when the price drops">' +
          '<img src="/assets/design/card/icon-bell.png" alt="" width="17" height="27"></button>';
      if (shot && shot.nextSibling) card.insertBefore(strip, shot.nextSibling);
      else if (shot) card.appendChild(strip);
      else card.insertBefore(strip, card.firstChild);
    }

    /* the price bar sits last, as it does in his design */
    if (price && price.parentElement !== card) card.appendChild(price);

    for (var g = 0; g < GEMS.length; g++) {
      var gem = d.createElement('i');
      gem.className = 'ebf-gem ' + GEMS[g];
      card.appendChild(gem);
    }
  }
  function upgradeAll(root) {
    normalise(root);
    var cards = (root || d).querySelectorAll('a.card, .deal-card, .bf-card, .amz-card');
    for (var i = 0; i < cards.length; i++) { upgrade(cards[i]); stampChecked(cards[i]); }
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
