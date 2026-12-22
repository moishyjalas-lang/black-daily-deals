/* JOB 11 -- the sliding department strip.
 *
 * MJ: "All departments stay, but in one strip that slides left to right,
 * with gold arrows so it is obvious on a computer. Replaces the stack of
 * rows eating the whole page."
 *
 * The strip itself is CSS: one grid row that scrolls sideways with
 * scroll-snap. That works with no script at all -- a trackpad, a touchscreen,
 * a scrollbar and the keyboard all scroll it already. This file adds only the
 * arrows, and only the part of them that needs to know where the strip is:
 * they start hidden and appear when there is somewhere to go.
 *
 * WHY HIDDEN FIRST. An arrow pointing at nothing is worse than no arrow. The
 * markup ships them with the `hidden` attribute, so a visitor whose
 * JavaScript never arrives sees a strip that still scrolls and no dead
 * controls, rather than two gold buttons that do nothing.
 *
 * On a touch device the arrows are display:none in CSS -- a thumb already
 * swipes -- so this sets state nothing can see, which is harmless and keeps
 * the logic in one place.
 */
(function () {
  'use strict';

  function setUp(strip) {
    var grid = strip.querySelector('.ds-grid');
    var prev = strip.querySelector('.ds-prev');
    var next = strip.querySelector('.ds-next');
    if (!grid || !prev || !next) return;

    // A whole card plus its gap, so a tap moves by one department rather
    // than an arbitrary number of pixels. Measured from the real card
    // because the width changes at every breakpoint; 288 is only the
    // fallback for the impossible case of a strip with no cards in it.
    function step() {
      var card = grid.querySelector('.ds-card');
      if (!card) return 288;
      var gap = parseFloat(getComputedStyle(grid).columnGap) || 18;
      return Math.round(card.getBoundingClientRect().width + gap);
    }

    function update() {
      // The slack is the strip's own left padding plus 2px, and both halves
      // are needed. The padding is there to stop the gold glow and the focus
      // ring being clipped, and scroll-snap settles the first card against
      // it, so a strip sitting at its true start reports scrollLeft of 4,
      // not 0 -- measured, after a first version using a flat 2px left the
      // back arrow showing on a strip that could not go back. The 2px on top
      // is for sub-pixel widths, which stop scrollLeft landing exactly on
      // the maximum and would otherwise leave the forward arrow on forever.
      var pad = parseFloat(getComputedStyle(grid).paddingLeft) || 0;
      var slack = pad + 2;
      var max = grid.scrollWidth - grid.clientWidth;
      var atStart = grid.scrollLeft <= slack;
      var atEnd = grid.scrollLeft >= max - slack;
      var noRoom = max <= slack;    // everything fits: no arrows at all
      prev.hidden = noRoom || atStart;
      next.hidden = noRoom || atEnd;
    }

    function go(dir) {
      grid.scrollBy({ left: dir * step(), behavior: 'smooth' });
    }

    prev.addEventListener('click', function () { go(-1); });
    next.addEventListener('click', function () { go(1); });
    grid.addEventListener('scroll', update, { passive: true });
    window.addEventListener('resize', update);

    // Left and right move the strip once it has focus, which is what the
    // tabindex on the grid is for. Other keys are left alone so Tab, Home
    // and the rest behave normally.
    grid.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowLeft') { go(-1); e.preventDefault(); }
      else if (e.key === 'ArrowRight') { go(1); e.preventDefault(); }
    });

    // Cards carry lazy images, so the scrollable width grows as they load
    // and a single measurement taken now would be wrong.
    if (typeof ResizeObserver === 'function') {
      new ResizeObserver(update).observe(grid);
    } else {
      window.addEventListener('load', update);
    }

    update();
  }

  function init() {
    var strips = document.querySelectorAll('.ds-strip');
    for (var i = 0; i < strips.length; i++) setUp(strips[i]);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
