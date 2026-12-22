/* JOB 5 -- the rest of the shelf, forty at a time.
 *
 * MJ: "Today every page carries the whole product list into the browser.
 * Instead each page asks for its own slice, forty at a time, and loads more as
 * you scroll." Done when: "a shelf with thousands of deals opens as fast as
 * one with forty."
 *
 * WHAT WAS ACTUALLY BROKEN, which was worse than slow
 *
 * The builder cut every shelf at MAX_CARDS = 48 and threw the rest away
 * before any card was built. On most shelves that is invisible because they
 * hold fewer than 48. On nine of them it was not: 926 products could not be
 * reached from their own shelf at all, and Beauty/Fragrance hid 433 of its
 * 493. Those products have deal pages and sit in the sitemap, so Google could
 * reach them while a shopper browsing the shelf could not.
 *
 * THE SHAPE
 *
 * The first 48 stay inline in the HTML. That is deliberate and it is what
 * answers the "opens as fast as one with forty" test: first paint carries one
 * page of cards however large the shelf is, the markup stays crawlable, and a
 * visitor with no JavaScript still gets a working shelf rather than an empty
 * grid. Everything after that is fetched in pages of 40 from
 * <this page>/more/page-N.json as the shopper nears the bottom.
 *
 * Bounded on purpose: one file of 432 cards would move the weight rather than
 * remove it.
 *
 * The cards arrive as HTML built by the same code that wrote the inline ones,
 * so an appended card is identical to a baked one -- same classes, same
 * data-off and data-price, so the filters and the deal score treat them alike.
 * They are built from our own catalogue, never from Amazon: Amazon rows are
 * read live by amazon-live.js and never written to this repository.
 */
(function () {
  'use strict';

  var grid = document.getElementById('deals');
  if (!grid) return;

  // Written by the builder. Absent means this shelf has no overflow, so there
  // is nothing to fetch and no request is made.
  var total = parseInt(document.body.getAttribute('data-more') || '0', 10);
  if (!total) return;

  var base = location.pathname.replace(/\/?$/, '/') + 'more/';
  var page = 0;          // pages already appended
  var pages = null;      // how many there are, from more.json
  var busy = false;
  var done = false;

  function note(text) {
    var el = document.getElementById('shelf-more-note');
    if (!el) {
      el = document.createElement('p');
      el.id = 'shelf-more-note';
      el.style.cssText = 'margin:18px 0 0;color:#9d9280;font-size:14px;' +
                         'text-align:center;';
      grid.parentNode.insertBefore(el, grid.nextSibling);
    }
    el.textContent = text;
  }

  function get(url) {
    return fetch(url, { headers: { accept: 'application/json' } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; });
  }

  function append(cards) {
    // The cards are our own markup from our own build, not third-party
    // content, so a template parse is the right tool. Still parsed rather
    // than concatenated into the grid's innerHTML, which would re-create
    // every existing card and throw away the Amazon ones already appended.
    var box = document.createElement('div');
    box.innerHTML = cards.join('');
    var frag = document.createDocumentFragment();
    var added = 0;
    while (box.firstElementChild) {
      var el = box.firstElementChild;
      box.removeChild(el);
      if (el.classList && el.classList.contains('card')) {
        frag.appendChild(el);
        added++;
      }
    }
    grid.appendChild(frag);

    // Rank the whole grid again so the new cards land where their deal earns
    // rather than in a block at the bottom, and tell the filter rail to look
    // again -- without it the first filter tap would hide every new card.
    if (window.EBFScore) window.EBFScore.sortGrid(grid);
    document.dispatchEvent(new CustomEvent('ebf:cards-added'));
    return added;
  }

  function next() {
    if (busy || done) return;
    busy = true;

    var start = pages === null
      ? get(base + 'more.json').then(function (doc) {
          pages = (doc && doc.pages) || 0;
          return pages;
        })
      : Promise.resolve(pages);

    start.then(function (n) {
      if (!n || page >= n) {
        done = true; busy = false;
        note('That is every deal on this shelf.');
        return;
      }
      return get(base + 'page-' + (page + 1) + '.json').then(function (doc) {
        if (!doc || !doc.cards || !doc.cards.length) {
          // A missing page is not worth retrying: the build writes them in
          // one go, so page N absent means the shelf shrank since this HTML
          // was served. Stop quietly rather than looping on 404s.
          done = true; busy = false;
          return;
        }
        page++;
        append(doc.cards);
        busy = false;
        if (page >= pages) {
          done = true;
          note('That is every deal on this shelf.');
        }
      });
    }).catch(function () { busy = false; });
  }

  // A sentinel below the grid, so loading is tied to approaching the end
  // rather than to a scroll handler firing on every pixel.
  var mark = document.createElement('div');
  mark.setAttribute('aria-hidden', 'true');
  mark.style.cssText = 'height:1px;';
  grid.parentNode.insertBefore(mark, grid.nextSibling);

  // Near the end, by position: true when the sentinel is inside the trigger
  // band AND when it is already above the viewport. That second case is not
  // hypothetical -- a jump to the bottom (End key, an anchor link, a restored
  // scroll position) moves past the sentinel without ever rendering a frame
  // in which it intersects, so an observer alone reports nothing and the
  // shelf silently stops at its first page. Measured exactly that way: after
  // scrollTo(bottom) the sentinel sat at top -1516 and nothing had loaded.
  function near() {
    var box = mark.getBoundingClientRect();
    return box.top - 600 < window.innerHeight;
  }

  function check() { if (near()) next(); }

  // The observer is the efficient path for ordinary scrolling.
  if (typeof IntersectionObserver === 'function') {
    new IntersectionObserver(function (entries) {
      for (var i = 0; i < entries.length; i++) {
        if (entries[i].isIntersecting) next();
      }
    }, { rootMargin: '600px 0px' }).observe(mark);
  }

  // And a throttled position check alongside it, which catches the jumps the
  // observer cannot see and is the whole mechanism on browsers without one.
  var waiting = false;
  window.addEventListener('scroll', function () {
    if (waiting || done) return;
    waiting = true;
    setTimeout(function () { waiting = false; check(); }, 150);
  }, { passive: true });

  // A shelf whose first page does not fill the window needs no scroll at all.
  check();
})();
