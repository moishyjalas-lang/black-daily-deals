/* THE DEAL SCORE -- job 4 of the twelve.
 *
 * MJ: "Each item scores on percent off, dollars saved and star rating. Best
 * sits on top of its shelf."
 *
 * Until now every shelf ordered on percent off alone, which gets the wrong
 * answer in the exact case MJ named: a 70%-off $4 phone case outranked a
 * 35%-off $600 television that saves $210. The case is a better percentage
 * and a worse deal, and a shopper who opens Televisions wants the
 * television.
 *
 * STAR RATING IS NOT IN THE SCORE, AND NOT BY CHOICE
 *
 * We do not have it. There is no rating field in products.json, no rating
 * column in live_prices, and PA-API v5 does not return a star rating at all
 * -- Amazon took StarRating out and leaves only an iframe URL for reviews,
 * which is a link, not a number. CJ and Rakuten's feeds do not carry one
 * either. So the third signal is absent at the source. The honest move is to
 * score on the two we really have and say so, rather than invent a number or
 * quietly pretend the job is whole. If a feed ever starts sending ratings,
 * this is the one place to add it.
 *
 * THE FORMULA
 *
 *     score = percentOff * sqrt(dollarsSaved)
 *
 * The square root is the whole trick. Percent off alone lets a trinket win;
 * dollars saved alone lets anything expensive win, so a 10%-off $2,000
 * laptop would head every shelf. Taking the root of the dollars keeps real
 * money in the ranking while stopping it from swamping a genuinely steep
 * discount. Worked through on MJ's own example:
 *
 *     70% off, $4 phone case   -> saves $9.33  -> 70 * 3.05 =  213
 *     35% off, $600 television -> saves $323   -> 35 * 17.97 = 629   wins
 *     90% off, saves $2                        -> 90 * 1.41 =  127   loses
 *     80% off, saves $80                       -> 80 * 8.94 =  715   wins
 *     10% off, saves $2000                     -> 10 * 44.7 =  447
 *
 * That last pair is the test of the shape: a steep discount on a real saving
 * beats a token discount on a huge one, which is the way round a deals site
 * should rank.
 *
 * WHY IT DERIVES THE SAVING RATHER THAN READING IT
 *
 * Cards carry data-off and data-price. The saving is implied by those two:
 *
 *     saved = price * off / (100 - off)
 *
 * Static cards built by the site and live Amazon cards injected by
 * amazon-live.js both have them, and nothing else does. Deriving from the
 * same two numbers everywhere means every card on a shelf is scored the same
 * way; reading an exact saving where we happen to have one and deriving it
 * elsewhere would rank two cards by two different rules on the same shelf.
 * data-off is a whole number, so the saving is close rather than exact --
 * which is fine for ordering and would not be fine for display, so this is
 * never shown to anyone.
 */
(function (root) {
  'use strict';

  // A card with no discount sorts below every real deal but stays on the
  // page: the 15% floor decides what may appear, not this file.
  var NO_DEAL = -1;

  function scoreParts(offPercent, price) {
    var off = Number(offPercent), p = Number(price);
    if (!isFinite(off) || !isFinite(p) || off <= 0 || off >= 100 || p <= 0) {
      return { score: NO_DEAL, saved: 0, off: off > 0 ? off : 0 };
    }
    var saved = p * off / (100 - off);
    return { score: off * Math.sqrt(saved), saved: saved, off: off };
  }

  function score(offPercent, price) {
    return scoreParts(offPercent, price).score;
  }

  function scoreCard(el) {
    if (!el || !el.getAttribute) return NO_DEAL;
    return score(el.getAttribute('data-off'), el.getAttribute('data-price'));
  }

  /* Order one grid, best first. Returns how many cards it ranked.
   *
   * Ties keep the order they were already in. That matters more than it
   * sounds: the grid is re-sorted again every time Amazon's cards land, and
   * an unstable sort would shuffle equal-scoring cards on each pass, so a
   * shelf would quietly rearrange itself under a shopper mid-scroll.
   * Array.prototype.sort is stable in every browser we serve.
   */
  function sortGrid(grid) {
    if (!grid) return 0;
    var cards = [].slice.call(grid.children).filter(function (el) {
      return el.classList && el.classList.contains('card');
    });
    if (cards.length < 2) return cards.length;

    var scored = cards.map(function (el, i) {
      return { el: el, s: scoreCard(el), i: i };
    });
    scored.sort(function (a, b) {
      return (b.s - a.s) || (a.i - b.i);
    });

    /* Best-first still, but which of the near-equal cards leads moves
       with the hour. This has to happen HERE, after the score sort,
       because this sort is the last word on order -- rotating anything
       earlier is undone the moment this runs. Tried that first: the
       shelf came back 76, 89, 66, 40 because the score put it all back.

       It is stable within an hour, so the repeated sorts the comment
       above warns about still land on the same order and a shelf does
       not rearrange under a shopper mid-scroll. */
    if (window.EBFRotate && window.EBFRotate.byHourScored) {
      scored = window.EBFRotate.byHourScored(scored, function (x) {
        return x.s;
      });
    }

    var frag = document.createDocumentFragment();
    scored.forEach(function (x) { frag.appendChild(x.el); });
    grid.appendChild(frag);
    return cards.length;
  }

  function sortAllGrids() {
    var n = 0, g = document.getElementById('deals');
    if (g) n += sortGrid(g);
    return n;
  }

  root.EBFScore = {
    score: score,
    scoreParts: scoreParts,
    scoreCard: scoreCard,
    sortGrid: sortGrid,
    sortAllGrids: sortAllGrids,
    NO_DEAL: NO_DEAL
  };

  // Order the shelf as built, before Amazon arrives. Without this a shelf
  // with no Amazon items on it never got ordered at all, because the only
  // re-order on the site lived inside amazon-live.js and ran after its
  // fetch. amazon-live.js calls sortGrid again once its cards are in.
  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', sortAllGrids);
    } else {
      sortAllGrids();
    }
  }
})(typeof window !== 'undefined' ? window : this);
