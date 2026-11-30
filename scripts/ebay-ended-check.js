/* EBF ended-listing check — run this on any eBay page.
 *
 * WHAT IT IS
 * A bookmarklet. It reads our published eBay picks, asks eBay whether each
 * listing is still live, and reports the dead ones back to the pick inbox.
 * The next refresh then drops them from the site on its own.
 *
 * WHY IT HAS TO RUN IN A BROWSER
 * eBay blocks server-side requests -- tested again from the build container on
 * 29 Nov, still blocked -- and we have no API, because the developer account
 * was rejected. So nothing in a workflow can ask whether a listing is still
 * live. A real browser is the only thing that can see an item page, which is
 * why this is a bookmark and not a cron job.
 *
 * HOW A DEAD LISTING IS RECOGNISED
 * Three machine signals, read off real pages rather than guessed at:
 *
 *                          a live item          a listing that is gone
 *   HTTP status            200                  404
 *   og:type                ebay-objects:item    ebay-objects:ecommerce
 *   JSON-LD availability   InStock               absent
 *
 * Prose was tried first and is useless. eBay's own 404 page carries the words
 * "Buy It Now" in its recommendations, so looking for buyable-sounding text
 * marks a dead listing alive. The meta tag and the JSON-LD are also
 * language-independent, which prose never is.
 *
 * ANYTHING UNREADABLE IS UNKNOWN, AND UNKNOWN IS LEFT ALONE
 * A false "ended" hides a product that is still for sale, which is worse than
 * leaving one dead card up for another day. A network error, a 5xx, or a page
 * whose markers cannot be found all count as unknown and report nothing. If
 * eBay changes its markup this check goes quiet rather than emptying the
 * departments.
 *
 * WHAT HAPPENS TO A DEAD ROW
 * The ids go back as { ended: [...] }. The row is kept -- it is the record of
 * what was collected and when it died -- and the export view hides rows with
 * ended_at set, so promote-picks stops choosing them without having to know
 * the rule. Collecting that listing again from a live search page clears the
 * mark, because appearing in live search results is proof of life.
 *
 * ONE DEPARTMENT AT A TIME, ON PURPOSE
 * An item page is about 600KB. Checking all 1,700 picks in one run is over a
 * gigabyte of fetching and some twenty minutes, which is neither necessary nor
 * polite. A department is about 60 ids and takes under a minute.
 *
 * THE TOKEN
 * Shared with the collector bookmark: it is kept in localStorage under
 * ebfPickToken, so if you have used the collector on this machine this will
 * not ask again. The token can only add candidates and mark rows dead. It
 * cannot read the inbox, publish anything, or touch the site.
 */

(async function () {
  const ENDPOINT = 'https://ncdmhmgkurfphdrjvhin.supabase.co/functions/v1/pick-inbox';
  const PICKS = 'https://www.blackfridaydealseveryday.com/data/ebay-picks.json';
  const GAP_MS = 400;

  let token = localStorage.getItem('ebfPickToken');
  if (!token) {
    token = prompt('EBF pick-inbox token (same one the collector uses):');
    if (!token) return;
    token = token.trim();
    localStorage.setItem('ebfPickToken', token);
  }

  let picks;
  try {
    picks = await (await fetch(PICKS, { cache: 'no-store' })).json();
  } catch (e) {
    alert('Could not read the published picks: ' + e.message);
    return;
  }

  const depts = [...new Set(picks.map(p => p.category))].sort();
  const want = (prompt(
    'Which department to check?\n\n' + depts.join(', ') +
    '\n\nOr type ALL to check every one (slow: about 20 minutes).'
  ) || '').trim().toLowerCase();
  if (!want) return;

  const todo = want === 'all' ? picks : picks.filter(p => p.category === want);
  if (!todo.length) {
    alert('No published picks in "' + want + '".');
    return;
  }
  if (!confirm(todo.length + ' listings to check. This opens one eBay page each,\n'
             + 'about ' + Math.ceil(todo.length * 1.4 / 60) + ' minute(s). Go?')) return;

  async function state(id) {
    const res = await fetch('https://www.ebay.com/itm/' + id);
    if (res.status === 404) return 'ended';
    if (!res.ok) return 'unknown';
    const doc = new DOMParser().parseFromString(await res.text(), 'text/html');
    const og = doc.querySelector('meta[property="og:type"]');
    const ogv = og && og.getAttribute('content');
    if (ogv && ogv !== 'ebay-objects:item') return 'ended';
    let av = null;
    for (const s of doc.querySelectorAll('script[type="application/ld+json"]')) {
      const m = (s.textContent || '').match(/"availability"\s*:\s*"([^"]+)"/);
      if (m) { av = m[1].split('/').pop(); break; }
    }
    if (av && av !== 'InStock') return 'ended';
    if (ogv === 'ebay-objects:item' && av === 'InStock') return 'live';
    return 'unknown';
  }

  /* A small fixed banner, because this runs for a while and a silent tab
     looks broken. */
  const box = document.createElement('div');
  box.style.cssText = 'position:fixed;z-index:2147483647;right:12px;bottom:12px;'
    + 'background:#111;color:#fff;font:13px/1.4 system-ui,sans-serif;'
    + 'padding:10px 14px;border-radius:8px;box-shadow:0 4px 16px rgba(0,0,0,.4)';
  document.body.appendChild(box);

  let live = 0, unknown = 0;
  const dead = [];
  for (let i = 0; i < todo.length; i++) {
    box.textContent = `EBF check ${i + 1}/${todo.length} — live ${live}, ended ${dead.length}, unreadable ${unknown}`;
    try {
      const v = await state(todo[i].id);
      if (v === 'ended') dead.push(todo[i].id);
      else if (v === 'live') live++;
      else unknown++;
    } catch (e) {
      unknown++;
    }
    await new Promise(r => setTimeout(r, GAP_MS));
  }

  /* The inbox takes at most 500 ids a call. */
  let marked = 0, failed = '';
  for (let i = 0; i < dead.length; i += 500) {
    try {
      const res = await fetch(ENDPOINT, {
        method: 'POST',
        headers: { 'content-type': 'application/json', 'x-pick-token': token },
        body: JSON.stringify({ ended: dead.slice(i, i + 500), source: 'ebay' }),
      });
      if (res.status === 403) {
        localStorage.removeItem('ebfPickToken');
        failed = 'Token rejected. Cleared it — run this again to re-enter.';
        break;
      }
      const b = await res.json().catch(() => ({}));
      marked += Number(b.marked || 0);
      if (!res.ok) failed = 'http ' + res.status + ' ' + (b.error || '');
    } catch (e) {
      failed = e.message;
    }
  }

  box.remove();
  alert(
    'Checked ' + todo.length + ' listings in "' + want + '".\n\n'
    + 'Still live: ' + live + '\n'
    + 'Ended: ' + dead.length + (dead.length ? ' (newly marked: ' + marked + ')' : '') + '\n'
    + 'Unreadable, left alone: ' + unknown + '\n\n'
    + (failed ? 'Reporting problem: ' + failed
              : 'The next refresh will drop the ended ones from the site.')
  );
})();
