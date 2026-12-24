/* Confetti for the coupons page: a slow fall always, a burst on copy.
 * ---------------------------------------------------------------------------
 * MJ, 24 Dec: "confetti always falling from the roof of our page, not too
 * much, the burst comes when we click on, and colorful letters like what I
 * like, my colorful energy."
 *
 * Two different things, deliberately:
 *
 *   THE FALL   a handful of pieces drifting down, forever. "Not too much" is
 *              the whole brief -- this is background, and background that
 *              demands attention is a bug. AMBIENT caps it low on purpose.
 *
 *   THE BURST  fired from the coupon that was just clicked, outward and fast,
 *              gone in about a second and a half. That is the reward.
 *
 * ONE CANVAS, NOT HUNDREDS OF DIVS. A div per piece means the browser
 * recalculating layout for every one on every frame. A single canvas draws
 * them all in one pass and never touches layout, which is what keeps this
 * honest on a phone.
 *
 * IT STOPS WHEN IT SHOULD. The loop pauses when the tab is hidden -- nobody
 * needs confetti animating in a background tab eating battery -- and it never
 * starts at all for a visitor who has asked for reduced motion, because
 * "colorful energy" must never mean "makes someone ill".
 */
(function () {
  'use strict';

  var reduce = window.matchMedia &&
               window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (reduce) return;

  /* MJ's palette: his golds, plus the rainbow off the coupon gem. */
  var COLOURS = ['#f4d18b', '#e6b65a', '#edaa40', '#fff3d2',
                 '#ff5fa2', '#4fd6ff', '#7cf07c', '#c084fc', '#ff8a3d'];

  /* 24 Dec. MJ: "so subtly raining always, lightly, but it's raining a lot
     more than you have now, and then when someone presses it has a big
     personal effect of confetti with coins."

     Two different jobs, so two different numbers. The rain is background
     and must never pull the eye off a price, but at 18 pieces across a
     whole page it read as a few stray specks rather than weather. The
     burst is the reward for doing the thing the page exists for, and it
     is allowed to be loud. */
  var AMBIENT = 46;        // drifting at any moment -- rain, not a blizzard
  var BURST = 120;         // pieces per copy
  var COIN_SHARE = 0.34;   // about a third of a burst is coins
  var canvas, ctx, pieces = [], running = false, w = 0, h = 0;

  /* A coin is a confetti piece that is drawn as a spinning disc instead of
     a rectangle, and is heavier, so it arcs rather than flutters. Coins
     only appear in a burst -- money raining on the page all day would be
     a casino, and MJ asked for rain, not a jackpot. */
  function make(x, y, burst, coin) {
    var a = Math.random() * Math.PI * 2;
    var speed = burst ? 3 + Math.random() * 7 : 0;
    return {
      x: x, y: y,
      vx: burst ? Math.cos(a) * speed : (Math.random() - 0.5) * 0.5,
      vy: burst ? Math.sin(a) * speed - 2.4 : 0.6 + Math.random() * 0.9,
      size: coin ? 9 + Math.random() * 7
                 : (burst ? 5 + Math.random() * 6 : 4 + Math.random() * 4),
      spin: (Math.random() - 0.5) * (coin ? 0.34 : 0.25),
      angle: Math.random() * Math.PI,
      colour: coin ? null : COLOURS[(Math.random() * COLOURS.length) | 0],
      coin: !!coin,
      grav: coin ? 0.23 : 0.16,     // coins are heavier and drop sooner
      life: burst ? 1 : 0,          // 1 = fades and dies, 0 = recycles forever
      age: 0
    };
  }

  function resize() {
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    w = canvas.clientWidth; h = canvas.clientHeight;
    canvas.width = w * dpr; canvas.height = h * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  function frame() {
    if (!running) return;
    ctx.clearRect(0, 0, w, h);
    for (var i = pieces.length - 1; i >= 0; i--) {
      var p = pieces[i];
      p.age++;
      if (p.life) { p.vy += p.grav; p.vx *= 0.99; } // burst pieces fall off
      p.x += p.vx; p.y += p.vy; p.angle += p.spin;

      if (p.life && (p.age > 110 || p.y > h + 40)) { pieces.splice(i, 1); continue; }
      if (!p.life && p.y > h + 20) {                 // ambient wraps round
        p.y = -20; p.x = Math.random() * w;
      }
      ctx.save();
      ctx.translate(p.x, p.y);
      ctx.rotate(p.angle);
      ctx.globalAlpha = p.life ? Math.max(0, 1 - p.age / 110) : 0.75;
      if (p.coin) {
        /* Spun about its vertical axis: the width squashes to a sliver and
           opens out again, which reads as a coin turning over rather than
           a yellow dot. The rim is drawn darker so the face has an edge. */
        var squash = Math.abs(Math.cos(p.angle));
        var rx = Math.max(0.8, (p.size / 2) * squash), ry = p.size / 2;
        ctx.beginPath();
        ctx.ellipse(0, 0, rx, ry, 0, 0, Math.PI * 2);
        var g = ctx.createLinearGradient(0, -ry, 0, ry);
        g.addColorStop(0, '#fff3d2');
        g.addColorStop(0.45, '#f0c457');
        g.addColorStop(1, '#b8832c');
        ctx.fillStyle = g;
        ctx.fill();
        ctx.lineWidth = Math.max(0.7, p.size * 0.085);
        ctx.strokeStyle = '#8e6418';
        ctx.stroke();
      } else {
        ctx.fillStyle = p.colour;
        ctx.fillRect(-p.size / 2, -p.size / 4, p.size, p.size / 2);
      }
      ctx.restore();
    }
    requestAnimationFrame(frame);
  }

  function start() {
    canvas = document.getElementById('ebf-confetti');
    if (!canvas || !canvas.getContext) return;
    ctx = canvas.getContext('2d');
    resize();
    window.addEventListener('resize', resize);
    for (var i = 0; i < AMBIENT; i++) {
      var p = make(Math.random() * w, Math.random() * h, false);
      pieces.push(p);
    }
    running = true;
    requestAnimationFrame(frame);

    document.addEventListener('visibilitychange', function () {
      if (document.hidden) { running = false; }
      else if (!running) { running = true; requestAnimationFrame(frame); }
    });
  }

  /* Fired from the element that was clicked, so the reward comes from the
     thing the shopper touched rather than from nowhere. */
  window.EBFConfetti = {
    burst: function (fromEl) {
      if (!canvas || !ctx) return;
      var x = w / 2, y = h / 3;
      if (fromEl && fromEl.getBoundingClientRect) {
        var r = fromEl.getBoundingClientRect();
        x = r.left + r.width / 2;
        y = r.top + r.height / 2;
      }
      for (var i = 0; i < BURST; i++) {
        pieces.push(make(x, y, true, Math.random() < COIN_SHARE));
      }
      if (!running) { running = true; requestAnimationFrame(frame); }
    }
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else { start(); }

  /* The page's own copy buttons announce themselves here. ebf-card.js owns
     the clipboard and MJ's "COUPON COPIED" banner; this only adds the burst,
     so there is one copy implementation on the site, not two. */
  document.addEventListener('click', function (e) {
    var hit = e.target.closest && e.target.closest('.ebf-coupon');
    if (hit && window.EBFConfetti) window.EBFConfetti.burst(hit);
  }, true);
})();
