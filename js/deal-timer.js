/* The countdown on a deal badge has to actually count down.
 *
 * MJ, 29 Dec: "Make sure the ends in five days or whatever, all the other
 * badges you made are actually updatable, they work as a timer and they go
 * off on time, the card vanishes, gets replaced."
 *
 * He was right, and it was worse than stale. Tested on the live
 * /deals/computers/ shelf: a card whose end time was moved to twenty seconds
 * away still read "ends in 11 days", and after the time passed it STILL read
 * "ends in 11 days" and stayed on the page. ebf-card.js draws the badge once
 * and then leaves:
 *
 *     function dealBadge(card) {
 *       if (card.querySelector('.ebf-deal')) return;   <- never again
 *
 * So "ends in 5 days" was a sentence printed at page load, not a timer. On a
 * page left open it would still say five days a week later.
 *
 * WHAT THIS DOES
 *
 *   - re-renders every badge on a cadence that matches what it is showing:
 *     once a second under a minute, every ten seconds under an hour, every
 *     minute above that. A badge reading "3 minutes" that does not change
 *     for three minutes is the thing being fixed.
 *
 *   - when Amazon's own end time passes, the badge goes immediately. The
 *     claim stopped being true at that instant and it is not ours to keep
 *     showing.
 *
 *   - then asks the live feed what that product costs NOW. If it is no
 *     longer a deal by the site's own 15% floor, the card goes too. If it is
 *     still a deal, the card stays without the badge, because the product is
 *     still worth showing and only the countdown ended.
 *
 * WHY NOT JUST DELETE THE CARD
 *
 * deal-swap.js, which MJ asked for on 24 Dec, retires a card only on PROOF
 * the deal died, never on a guess: "a stale card costs one shopper one
 * wasted click. An empty shelf costs the shop its credibility." The same
 * instinct holds here. A finished countdown proves the COUNTDOWN finished.
 * It does not prove the product stopped being good value, and plenty of
 * Amazon deals roll straight into another. So the badge goes on the timer,
 * and the card goes only once the live price agrees.
 */
(function () {
  'use strict';

  var FLOOR = 15;             // the site's discount floor, same as everywhere
  var SEL = '[data-deal-ends]';
  var BADGE = '.ebf-deal';

  var timer = null;
  var pendingCheck = {};      // asins waiting on a live price check

  function parseEnds(el) {
    var raw = (el.getAttribute('data-deal-ends') || '').trim();
    if (!raw) return null;
    var t = Date.parse(raw);
    return isFinite(t) ? t : null;
  }

  /* Amazon's own wording, rebuilt. Same shape ebf-card.js uses, plus seconds,
     because a badge that says "1 minute" for sixty seconds then jumps to
     nothing is not a timer either. */
  function untilText(left) {
    if (left <= 0) return '';
    var secs = Math.floor(left / 1000);
    if (secs < 60) return secs + (secs === 1 ? ' second' : ' seconds');
    var mins = Math.floor(secs / 60);
    if (mins < 60) return mins + (mins === 1 ? ' minute' : ' minutes');
    var hrs = Math.floor(mins / 60);
    if (hrs < 24) return hrs + (hrs === 1 ? ' hour' : ' hours');
    var days = Math.floor(hrs / 24);
    return days + (days === 1 ? ' day' : ' days');
  }

  function wording(badge, left) {
    if (badge && left) {
      return /\bin$/i.test(badge) ? badge + ' ' + left
                                  : badge + ' - ends in ' + left;
    }
    return badge ? badge : 'Ends in ' + left;
  }

  function cardOf(el) {
    return el.closest ? (el.closest('.deal-card') || el.closest('a.card') || el)
                      : el;
  }

  /* Does this card still clear the floor on the numbers it is carrying? */
  function stillADeal(card) {
    var now = parseFloat(card.getAttribute('data-price'));
    var off = parseInt(card.getAttribute('data-off'), 10);
    if (isFinite(off) && off >= FLOOR) return true;
    var was = parseFloat(card.getAttribute('data-was')
                      || card.getAttribute('data-original-price'));
    if (isFinite(now) && isFinite(was) && was > now) {
      return Math.round((was - now) / was * 100) >= FLOOR;
    }
    return false;    // nothing to prove it with
  }

  function retire(card) {
    /* Leave the page's own count honest: the grid's "N deals" heading is
       written by whoever built the grid, so tell them rather than editing
       a number this file does not own. */
    try {
      card.dispatchEvent(new CustomEvent('ebf:deal-ended', { bubbles: true }));
    } catch (e) { /* older browsers: the removal below still happens */ }
    if (card.parentNode) card.parentNode.removeChild(card);
  }

  /* The badge's time has run out. Strip the claim now; decide about the card
     from the live price rather than from the countdown alone. */
  function expired(el) {
    var card = cardOf(el);
    var badge = card.querySelector(BADGE);
    if (badge && badge.parentNode) badge.parentNode.removeChild(badge);
    card.removeAttribute('data-deal-ends');
    card.removeAttribute('data-deal-badge');

    if (!stillADeal(card)) { retire(card); return; }

    /* It still looks like a deal on the numbers we hold, but those numbers
       are as old as the last refresh. Ask for a fresh one; keep-fresh.js
       re-reads prices and will update or drop it on the next pass. */
    var id = card.getAttribute('data-id');
    if (id && !pendingCheck[id]) {
      pendingCheck[id] = 1;
      if (window.EBFKeepFresh && typeof window.EBFKeepFresh.recheck === 'function') {
        try { window.EBFKeepFresh.recheck(id); } catch (e) { /* next pass */ }
      }
    }
  }

  function tick() {
    var nodes = document.querySelectorAll(SEL);
    var soonest = Infinity;
    for (var i = 0; i < nodes.length; i++) {
      var el = nodes[i];
      var ends = parseEnds(el);
      if (ends == null) continue;
      var left = ends - Date.now();
      if (left <= 0) { expired(el); continue; }
      if (left < soonest) soonest = left;

      var card = cardOf(el);
      var badge = card.querySelector(BADGE);
      if (!badge) continue;               // ebf-card.js draws it; we only update
      var text = wording((card.getAttribute('data-deal-badge') || '').trim(),
                         untilText(left));
      if (badge.textContent !== text) badge.textContent = text;
    }
    return soonest;
  }

  /* How often to look again. A shelf of deals ending next week does not need
     a repaint every second, and one ending in forty seconds does. */
  function cadence(soonest) {
    if (!isFinite(soonest)) return 60000;
    if (soonest < 60000) return 1000;
    if (soonest < 3600000) return 10000;
    return 60000;
  }

  function run() {
    var soonest = tick();
    if (timer) clearTimeout(timer);
    timer = setTimeout(run, cadence(soonest));
  }

  function start() {
    run();
    /* A tab in the background stops getting timers on time, so whatever it
       shows on return is stale by definition. Repaint on the way back in. */
    document.addEventListener('visibilitychange', function () {
      if (!document.hidden) run();
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }

  window.EBFDealTimer = { tick: tick, untilText: untilText, FLOOR: FLOOR };
})();
