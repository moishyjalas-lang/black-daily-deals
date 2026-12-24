/* Does a card ever vanish when the deal is actually fine?
 *
 * MJ, 24 Dec: "make sure that it just only goes [if] something glitch
 * happened ... don't go off the table, that would be very scary."
 *
 * That is the whole specification. Retiring a live deal is far worse than
 * showing a stale one: a stale card costs one shopper one click, an empty
 * shelf costs the shop its credibility. So every path where we do NOT have
 * proof the deal died must end in KEEP.
 *
 * These tests are mostly about the ways this could go wrong, not the way it
 * goes right, because the happy path is one line and the failure paths are
 * what will actually happen at 3am when Supabase blinks.
 */
const path = require('path');
const { verdict, safeToApply, LIMITS } = require(path.join(__dirname, '..', 'js', 'deal-swap.js'));

let pass = 0, fail = 0;
function ok(label, got, want) {
  if (got === want) { pass++; console.log('  ok    ' + label.padEnd(54) + got); }
  else { fail++; console.log('  FAIL  ' + label.padEnd(54) + 'got ' + got + ' want ' + want); }
}

const card = (price, id) => ({ id: id || 'B0TEST00001', price: price });

console.log('verdict() -- a card only goes on PROOF the deal died\n');

/* ---- the only two reasons a card may ever be retired ---- */
ok('out of stock -> retire', verdict(card(20), { price: 20, in_stock: false }), 'retire');
ok('price climbed back up -> retire', verdict(card(20), { price: 40, in_stock: true }), 'retire');

/* ---- everything else keeps, and this is the important half ---- */
ok('feed had no answer for it -> KEEP', verdict(card(20), undefined), 'keep');
ok('feed answered null -> KEEP', verdict(card(20), null), 'keep');
ok('price missing from feed -> KEEP', verdict(card(20), { in_stock: true }), 'keep');
ok('price is null -> KEEP', verdict(card(20), { price: null, in_stock: true }), 'keep');
ok('price is a string of nonsense -> KEEP', verdict(card(20), { price: 'n/a', in_stock: true }), 'keep');
ok('price is zero -> KEEP', verdict(card(20), { price: 0, in_stock: true }), 'keep');
ok('price is negative -> KEEP', verdict(card(20), { price: -5, in_stock: true }), 'keep');
ok('in_stock missing entirely -> KEEP', verdict(card(20), { price: 20 }), 'keep');
ok('in_stock is undefined -> KEEP', verdict(card(20), { price: 20, in_stock: undefined }), 'keep');
ok('card has no price of its own -> KEEP', verdict({ id: 'x' }, { price: 999, in_stock: true }), 'keep');
ok('card price unparseable -> KEEP', verdict(card('abc'), { price: 999, in_stock: true }), 'keep');
ok('same price -> keep', verdict(card(20), { price: 20, in_stock: true }), 'keep');
ok('price went DOWN -> keep', verdict(card(20), { price: 12, in_stock: true }), 'keep');

/* a small rise is ordinary price movement, not a dead deal */
ok('price up 3% -> keep (normal drift)', verdict(card(20), { price: 20.6, in_stock: true }), 'keep');
ok('price up 4.9% -> keep', verdict(card(20), { price: 20.98, in_stock: true }), 'keep');
ok('price up 20% -> retire', verdict(card(20), { price: 24, in_stock: true }), 'retire');

console.log('\nsafeToApply() -- the glitch guard, the thing MJ is afraid of\n');

const many = (n, v) => Array(n).fill(v);

/* a feed that answered for almost nobody is a broken feed, not 300 dead deals */
ok('nothing came back at all -> ABORT',
   safeToApply({ checked: 242, answered: 0, retire: 0 }), false);
ok('only 10 of 242 answered -> ABORT',
   safeToApply({ checked: 242, answered: 10, retire: 3 }), false);
ok('half answered -> ABORT (below the floor)',
   safeToApply({ checked: 242, answered: 120, retire: 2 }), false);
ok('90% answered -> allowed',
   safeToApply({ checked: 242, answered: 218, retire: 5 }), true);

/* and even with a full answer, a mass extinction is a bug somewhere */
ok('every single card looks dead -> ABORT',
   safeToApply({ checked: 242, answered: 242, retire: 242 }), false);
ok('80% look dead -> ABORT',
   safeToApply({ checked: 242, answered: 242, retire: 194 }), false);
ok('exactly at the cap -> ABORT (cap is exclusive)',
   safeToApply({ checked: 100, answered: 100, retire: 30 }), false);
ok('just under the cap -> allowed',
   safeToApply({ checked: 100, answered: 100, retire: 29 }), true);
ok('a handful dead, which is normal -> allowed',
   safeToApply({ checked: 242, answered: 240, retire: 6 }), true);

/* degenerate inputs must never say "go ahead" */
ok('no cards at all -> abort', safeToApply({ checked: 0, answered: 0, retire: 0 }), false);
ok('nonsense counts -> abort', safeToApply({ checked: -1, answered: 5, retire: 1 }), false);
ok('retire exceeds answered -> abort', safeToApply({ checked: 10, answered: 5, retire: 9 }), false);
ok('missing object -> abort', safeToApply(undefined), false);

console.log('\nthe limits in force: ' + JSON.stringify(LIMITS));
/* no exit here: the run() scenarios below are async and report at the end */

/* ===========================================================================
 * run() against a fake page -- the failure modes, not the happy path.
 * Every one of these answers the same question: can a working deal vanish?
 * =========================================================================== */
const { run } = require(path.join(__dirname, '..', 'js', 'deal-swap.js'));

function fakeCard(id, price, store) {
  const attrs = { 'data-id': id, 'data-price': String(price), 'data-store': store || 'Amazon' };
  return {
    style: {}, _attrs: attrs,
    getAttribute: k => (k in attrs ? attrs[k] : null),
    setAttribute: (k, v) => { attrs[k] = v; },
    get hidden() { return this.style.display === 'none'; }
  };
}
function fakePage(n, store) {
  const cards = [];
    /* A real ASIN is exactly 10 characters -- B0HVZG6LSF. The first version of
     this helper made 11-character ids and every card was correctly ignored,
     which is why the only failing test was the one that should have worked. */
  for (let i = 0; i < n; i++) cards.push(fakeCard('B0TEST' + String(i).padStart(4, '0'), 20, store));
  return { cards, querySelectorAll: () => cards };
}
const hiddenCount = page => page.cards.filter(c => c.hidden).length;

function scenario(label, n, feedFn, expectHidden, done) {
  const page = fakePage(n);
  run({ document: page, feed: { byIds: feedFn }, timeoutMs: 50 });
  setTimeout(() => {
    ok(label, hiddenCount(page), expectHidden);
    done();
  }, 120);
}

const allHealthy = ids => Promise.resolve(
  Object.fromEntries(ids.map(i => [i, { price: 20, in_stock: true }])));
const threeDead = ids => Promise.resolve(
  Object.fromEntries(ids.map((i, k) => [i, { price: 20, in_stock: k >= 3 }])));
const everythingDead = ids => Promise.resolve(
  Object.fromEntries(ids.map(i => [i, { price: 20, in_stock: false }])));

const steps = [
  d => { console.log('\nrun() on a fake page -- can a live deal ever vanish?\n');
         scenario('all healthy -> nothing hidden', 40, allHealthy, 0, d); },
  d => scenario('3 genuinely dead of 40 -> exactly 3 hidden', 40, threeDead, 3, d),
  d => scenario('FEED RETURNS NOTHING -> nothing hidden', 40, () => Promise.resolve({}), 0, d),
  d => scenario('feed returns null -> nothing hidden', 40, () => Promise.resolve(null), 0, d),
  d => scenario('EVERYTHING looks dead -> nothing hidden (glitch)', 40, everythingDead, 0, d),
  d => scenario('feed rejects -> nothing hidden', 40, () => Promise.reject(new Error('down')), 0, d),
  d => scenario('feed never settles -> nothing hidden', 40, () => new Promise(() => {}), 0, d),
  d => scenario('feed answers only 5 of 40 -> nothing hidden', 40,
                ids => Promise.resolve(Object.fromEntries(
                  ids.slice(0, 5).map(i => [i, { price: 99, in_stock: false }]))), 0, d),
  d => { /* a shelf of other stores must never be touched by Amazon's feed */
         const page = fakePage(40, 'Rexing');
         run({ document: page, feed: { byIds: allHealthy }, timeoutMs: 50 });
         setTimeout(() => { ok('non-Amazon cards are never judged', hiddenCount(page), 0); d(); }, 120); },
  d => { /* too few cards to be sure of anything */
         const page = fakePage(4);
         run({ document: page, feed: { byIds: everythingDead }, timeoutMs: 50 });
         setTimeout(() => { ok('tiny shelf -> left alone', hiddenCount(page), 0); d(); }, 120); },
  d => { /* no feed on the page at all */
         const page = fakePage(40);
         run({ document: page, feed: null });
         setTimeout(() => { ok('no feed available -> nothing hidden', hiddenCount(page), 0); d(); }, 60); },
  d => { console.log('\n' + pass + ' passed, ' + fail + ' failed');
         process.exit(fail ? 1 : 0); }
];
(function next(i) { steps[i](() => next(i + 1)); })(0);
