/* Every page shows a different set each hour, without hiding a better deal.
 *
 * MJ, 29 Dec: "If you can make it that you change every single hour the deals
 * automatic system also in glitch prices everywhere that would be amazing."
 *
 * THE PROBLEM WITH THE OBVIOUS VERSION
 *
 * The obvious way to make a page look different every hour is to shuffle it.
 * That is the one thing we must not do. The pages are sorted best-first on
 * purpose: a shopper who lands on a shelf should see the biggest genuine
 * saving at the top, not a 20% deal because the clock said so. Shuffling
 * would make the site look busier and serve people worse.
 *
 * WHAT THIS DOES INSTEAD
 *
 * It rotates WITHIN bands of near-equal value, and never across them.
 *
 * A 54% deal and a 51% deal are the same offer as far as a shopper is
 * concerned. Which of them leads is arbitrary, so it may as well change. A
 * 54% deal and a 20% deal are not the same, and their order never changes.
 *
 * So the list is cut into 5-point bands, the bands stay in descending order
 * for ever, and inside each band the starting point moves with the hour.
 *
 * Measured on the live catalogue, 29 Dec, Amazon products 15%+ off and in
 * stock:
 *
 *     85-89%     17 products        the very top barely moves, correctly:
 *     80-84%      7                 those really are the best deals
 *     75-79%     28
 *     70-74%     32
 *     65-69%     42
 *     60-64%    142
 *     55-59%    186
 *     50-54%    543                 from here down a page looks new every
 *     45-49%    426                 hour, because there is real depth to
 *     40-44%  1,053                 rotate through
 *     35-39%  1,113
 *     30-34%  2,026
 *     25-29%  2,662
 *
 * WHAT IT WILL NOT DO
 *
 * Nothing is dropped. Every row that goes in comes out, so a caller that
 * slices afterwards still sees the whole list in a sensible order, and the
 * "show more" button still reveals everything. If anything about the input
 * is not what it expects, it hands the list straight back untouched.
 */
(function () {
  'use strict';

  /* Five points. Wide enough that a band has depth to rotate through, narrow
     enough that nothing visibly worse is ever promoted above something
     better. */
  var BAND = 5;

  /* The hour, in UTC, as a whole number. UTC and not local time so that two
     shoppers in different places see the same page -- the alternative is a
     shop whose shelves depend on where you are standing, which is a strange
     thing to explain and a worse thing to debug. */
  function hourStamp(now) {
    var d = now || new Date();
    return Math.floor(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(),
                               d.getUTCDate(), d.getUTCHours()) / 3600000);
  }

  function discountOf(row) {
    if (!row || typeof row !== 'object') return null;
    var d = row.discount;
    if (d == null) d = row.off;
    d = parseInt(d, 10);
    return isFinite(d) ? d : null;
  }

  /* Reorder a best-first list so the hour decides which of the equally good
     deals leads. Returns a NEW array; the input is left alone. */
  function byHour(rows, opts) {
    if (!Array.isArray(rows) || rows.length < 2) return rows;
    var o = opts || {};
    var pick = typeof o.discountOf === 'function' ? o.discountOf : discountOf;
    var stamp = typeof o.hour === 'number' ? o.hour : hourStamp(o.now);
    var band = o.band > 0 ? o.band : BAND;

    // group into bands, keeping the order they arrived in
    var bands = [];
    var index = {};
    var unknown = [];
    for (var i = 0; i < rows.length; i++) {
      var d = pick(rows[i]);
      if (d == null) { unknown.push(rows[i]); continue; }
      var key = Math.floor(d / band);
      if (!(key in index)) {
        index[key] = bands.length;
        bands.push({ key: key, rows: [] });
      }
      bands[index[key]].rows.push(rows[i]);
    }
    if (!bands.length) return rows;

    // best band first, always
    bands.sort(function (a, b) { return b.key - a.key; });

    var out = [];
    for (var b = 0; b < bands.length; b++) {
      var group = bands[b].rows;
      var n = group.length;
      if (n < 2) { out.push.apply(out, group); continue; }
      /* Offset each band by a different amount, or every band would move in
         step and the page would read as one block sliding sideways. */
      var start = ((stamp + bands[b].key) % n + n) % n;
      for (var k = 0; k < n; k++) out.push(group[(start + k) % n]);
    }
    // rows we could not score keep their place at the end, never promoted
    out.push.apply(out, unknown);
    return out;
  }

  /* The same idea for a continuous score rather than a whole-number percent.
   *
   * The shelves are not finally ordered by discount at all -- deal-score.js
   * re-sorts every grid by MJ's own rule, percentOff * sqrt(dollarsSaved),
   * so "60% off a $10 thing" sits below "35% off a $600 television". Rotating
   * on discount before that sort runs achieves nothing, because the sort puts
   * it all back.
   *
   * Exact ties in a score like that are rare, so a band here is proportional:
   * everything within NEAR of the band leader counts as the same offer. 0.85
   * means a card scoring 85 is interchangeable with one scoring 100, and one
   * scoring 84 is not.
   */
  var NEAR = 0.85;

  function byHourScored(items, scoreOf, opts) {
    if (!Array.isArray(items) || items.length < 2) return items;
    var o = opts || {};
    var stamp = typeof o.hour === 'number' ? o.hour : hourStamp(o.now);
    var near = o.near > 0 && o.near < 1 ? o.near : NEAR;

    // assumed already in descending score order
    var out = [];
    var i = 0;
    var bandIndex = 0;
    while (i < items.length) {
      var lead = scoreOf(items[i]);
      var j = i + 1;
      // a band runs until a score drops below `near` of the one that opened it
      if (isFinite(lead) && lead > 0) {
        while (j < items.length) {
          var s = scoreOf(items[j]);
          if (!isFinite(s) || s < lead * near) break;
          j++;
        }
      }
      var group = items.slice(i, j);
      var n = group.length;
      if (n < 2) {
        out.push.apply(out, group);
      } else {
        var start = ((stamp + bandIndex) % n + n) % n;
        for (var k = 0; k < n; k++) out.push(group[(start + k) % n]);
      }
      bandIndex++;
      i = j;
    }
    return out;
  }

  window.EBFRotate = {
    byHour: byHour,
    hourStamp: hourStamp,
    byHourScored: byHourScored,
    BAND: BAND,
    NEAR: NEAR
  };
})();
