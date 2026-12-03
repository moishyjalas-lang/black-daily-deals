/* Everyday Black Friday - product type search.
 *
 * "Type blender, land on our cheapest blender." The whole index is
 * data/type-index.json, built by scripts/build-type-pages.py from the same
 * phrase dictionary the classifier uses -- so "cot bed" finds cribs and
 * "crock pot" finds slow cookers, with no second word list to keep in step.
 *
 * THE POINT OF THE have:0 ROWS
 * Types we stock nothing of are in the index deliberately. Searching for a
 * blender has to say "we do not carry blenders yet" rather than show an empty
 * page or silently find nothing, because the second one reads as a broken
 * site and the first is simply true. It also tells us what people came for
 * and we did not have.
 */
(function () {
  var box = document.getElementById('tq');
  var out = document.getElementById('tqout');
  if (!box || !out) return;

  var types = null, loading = false;

  function load(cb) {
    if (types) { cb(); return; }
    if (loading) return;
    loading = true;
    fetch('/data/type-index.json', { cache: 'no-cache' })
      .then(function (r) { return r.json(); })
      .then(function (d) { types = (d && d.types) || []; loading = false; cb(); })
      .catch(function () { loading = false; types = []; cb(); });
  }

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  }

  /* Score a type against what was typed. A whole-word hit beats a prefix hit,
   * and a longer matched phrase beats a shorter one, for the same reason the
   * classifier prefers the longest phrase: "dog bed" should not lose to "bed".
   */
  function score(t, q) {
    var best = 0;
    for (var i = 0; i < t.words.length; i++) {
      var w = t.words[i];
      if (w === q) best = Math.max(best, 1000 + w.length);
      else if (w.indexOf(q) === 0) best = Math.max(best, 500 + w.length);
      else if (w.indexOf(q) > -1) best = Math.max(best, 200 + w.length);
      else if (q.indexOf(w) > -1 && w.length > 3) best = Math.max(best, 100 + w.length);
    }
    return best;
  }

  function render(q) {
    q = (q || '').trim().toLowerCase();
    if (q.length < 2) { out.innerHTML = ''; return; }

    var hits = [];
    for (var i = 0; i < types.length; i++) {
      var sc = score(types[i], q);
      if (sc) hits.push([sc, types[i]]);
    }
    /* stocked first at equal score: a page you can open beats one you cannot */
    hits.sort(function (a, b) {
      return (b[0] - a[0]) || ((b[1].have > 0) - (a[1].have > 0));
    });

    if (!hits.length) {
      out.innerHTML = '<p class="none">Nothing here matches &ldquo;' + esc(q) +
        '&rdquo;. We may still carry it under another name &mdash; the list ' +
        'below is everything we have.</p>';
      return;
    }

    var html = '', shown = 0;
    for (var j = 0; j < hits.length && shown < 6; j++) {
      var t = hits[j][1];
      if (t.have > 0) {
        html += '<a href="' + esc(t.url) + '">' + esc(t.name) +
          '<span>' + t.have + ' tracked &middot; see our cheapest</span></a>';
      } else {
        html += '<a href="#" onclick="return false" aria-disabled="true">' +
          esc(t.name) + '<span>We do not carry this yet</span></a>';
      }
      shown++;
    }
    out.innerHTML = html;
  }

  var timer = null;
  box.addEventListener('input', function () {
    var q = box.value;
    clearTimeout(timer);
    timer = setTimeout(function () { load(function () { render(q); }); }, 90);
  });
  /* Enter goes straight to the top stocked hit, so the keyboard alone works. */
  box.addEventListener('keydown', function (e) {
    if (e.key !== 'Enter') return;
    var first = out.querySelector('a[href]:not([aria-disabled])');
    if (first && first.getAttribute('href') !== '#') {
      e.preventDefault();
      window.location.href = first.getAttribute('href');
    }
  });
})();
