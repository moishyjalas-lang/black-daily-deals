import {freshScannerDeal,refreshWatcherPicks} from "./fresh-scanner.ts";
/* EBF scanner v7.3 */
/* Everyday Black Friday — deal-watcher sweep.
 *
 * Runs every 15 minutes. In order:
 *   1. (feed price history now runs on its own: cron ebf-feed-history)
 *   2. read every live deal from deals_live -- the ONE product table the
 *      homepage, shelves, glitch page and posts all read
 *   3. match deals against people's watchers
 *   4. push instant matches to the browser; everything else is claimed
 *      'pending' for watcher-alerts to email on the watcher's own cadence
 *
 * 30 Dec 2026 rebuild. Until today this job read data/catalog.json from the
 * site (feed only), pushed 5,000+ rows back through the API every run, and
 * then read Amazon from a second table with its own copy of the rules. Two
 * sources, two sets of rules, and neither was the one the site shows. Now an
 * alert can only ever name a deal the site itself is showing: in stock, 15%
 * off or more, proven if over 70%, fresh, not ended.
 *
 * Safe to run as often as you like: the unique (watcher, product) index on
 * watcher_sends is what guarantees nobody hears about the same product twice.
 */
import { sendPush, type PushSub } from "./webpush.ts";
import { rest, restJson, vapidPrivateKey, VAPID } from "./db.ts";

const SITE = "https://www.blackfridaydealseveryday.com";

/* Best deal first -- by percentage off, then dollars saved. Ranking by
   dollars alone put $5,000 battery bundles above actual solar panels for the
   "solar panel" watcher: that measures the price tag, not the deal. One per
   product family, so two listings of the same Bose headphones count once.
   A handful per watcher per run; unchosen matches are NOT claimed, so they
   stay available to the next run. */
const MAX_PER_WATCHER = 3;

/* How many NEW items a watcher may be told about per window, by cadence.
   Without a window the sweep would either repeat the same top three forever
   (they are already claimed, so nothing new ever goes out -- the first
   scheduled run showed exactly that: alreadyTold 9, claimed 0) or, skipping
   those, drip three more every 15 minutes: 288 a day to someone who asked
   about headphones. "Instant" means quickly when something good appears,
   not a feed. */
const WINDOW: Record<string, { hours: number; cap: number }> = {
  instant: { hours: 6,   cap: 3 },
  daily:   { hours: 20,  cap: 6 },
  weekly:  { hours: 156, cap: 6 },
};

/* The sign-up form offers broad departments; the site has finer shelves.
   "Electronics" on the form has to include the computer and gaming shelves,
   or the person who asked for "a laptop" under Electronics never hears about
   a laptop -- which is exactly what happened to watcher #10. */
const CATEGORY_FAMILY: Record<string, string[]> = {
  electronics: ["electronics", "computers", "videogames", "power", "music"],
  computers:   ["computers", "electronics", "office-school"],
  home:        ["home", "everyday", "appliances", "home-improvement", "mattresses", "garden"],
  beauty:      ["beauty", "mens-grooming", "health"],
  health:      ["health", "everyday", "beauty"],
  fashion:     ["fashion", "shoes", "jewelry-watches"],
  sports:      ["sports", "outdoors"],
  toys:        ["toys", "baby", "videogames"],
};

/* Words that carry no meaning in a watcher's request. "A vending machine mix
   like drinks and snacks" was matched as one literal phrase until today and so
   never matched anything; the words that matter are vending, machine, mix,
   drinks, snacks. */
const STOP = new Set(("a an the and or of for with like to in on at my me i want need " +
  "some any good cheap best new deal deals please looking find get").split(" "));

/* Someone watching "headphones" wants headphones, not a headphone stand.
   A product is an accessory OF the thing asked for when its title says
   "<thing> stand" or "... for <thing>". Only that phrasing counts: earbuds
   "with charging case" are still earbuds. Skipped unless the watcher asked
   for the accessory themselves ("laptop bag"). */
const ACCESSORY_WORDS = "stand|holder|case|cover|mount|hook|hanger|replacement|cushions?|pads?|" +
  "protector|strap|cable|adapter|charger|skin|sticker|decal|bag|pouch|sleeve|organizer|rack|bracket|tips";
const ACCESSORY = new RegExp(`\\b(${ACCESSORY_WORDS})\\b`, "i");

/* The toy version of the thing asked for. "A vending machine mix like drinks
   and snacks" matched a wooden pretend-play vending machine; "laptop" would
   match a kids' toy laptop. Judged by the title's own words, never by shelf,
   so a watcher for "Lego" still hears about Lego. Allowed when the watcher
   chose Toys or Baby, or asked for a toy in their own words. */
const TOY = /\b(toys?|pretend|play ?set|playset|role ?play)\b/i;

function esc(re: string) { return re.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }

type Matcher = { words: RegExp[]; need: number; accessoryOf: RegExp[]; phrase: RegExp };
function matcherFor(keyword: string): Matcher | null {
  const words = (keyword || "").toLowerCase().split(/[^a-z0-9]+/)
    .filter((w) => w && !STOP.has(w));
  if (!words.length) return null;
  const res = [...new Set(words)].map((w) => {
    const stem = w.length > 3 && w.endsWith("s") && !w.endsWith("ss") ? w.slice(0, -1) : w;
    return new RegExp(`\\b${esc(stem)}(s|es)?\\b`, "i");
  });
  const accessoryOf = [...new Set(words)].flatMap((w) => {
    const stem = w.length > 3 && w.endsWith("s") && !w.endsWith("ss") ? w.slice(0, -1) : w;
    return [new RegExp(`\\b${esc(stem)}(s|es)?[\\s-]+(${ACCESSORY_WORDS})\\b`, "i"),
            new RegExp(`\\bfor\\b[^,|()]{0,40}\\b${esc(stem)}(s|es)?\\b`, "i")];
  });
  // short requests need every word; longer ones most of them
  const need = res.length <= 2 ? res.length : res.length <= 4 ? res.length - 1 : Math.ceil(res.length * 0.6);
  /* The words side by side, in order: "solar panel" in "400W Solar Panel",
     not "Solar Power Bank ... Foldable Panels". Where it sits matters too: a
     product's own noun comes first in its title, so "Solar Panel" in the
     first 70 characters is a solar panel, while "... | Solar Panel" at the
     end of a camera kit's title is an extra in the box. Ranked in three
     tiers: early in the title, anywhere in the title, then shelf or tags. */
  const uniq = [...new Set(words)];
  const phrase = new RegExp("\\b" + uniq.map((w) => {
    const stem = w.length > 3 && w.endsWith("s") && !w.endsWith("ss") ? w.slice(0, -1) : w;
    return `${esc(stem)}(s|es)?`;
  }).join("[\\s-]+") + "\\b", "i");
  return { words: res, need, accessoryOf, phrase };
}

type Deal = { coupon_label?: string | null;
  store: string; external_id: string; title: string; image_url: string | null;
  price: string; original_price: string; pct_off: number; saving: string;
  category: string | null; subcategory: string | null; product_type: string | null;
  tags: string[] | null; saving_basis_type: string | null; family: string | null;
  shelves: string[] | null;
};

function slug(t: string, limit = 60) {
  const s = String(t || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  return s.slice(0, limit).replace(/-+$/, "") || "deal";
}
/* Our own page for the product. A notification opens our site, where the
   price carries its "as of" time -- never a bare affiliate link. */
function pageFor(d: Deal) {
  if (d.store !== "Amazon") return `${SITE}/deal/${slug(d.title)}-${encodeURIComponent(d.external_id)}`;
  /* The shelf WE filed it on (catalog_items.shelves). Amazon's own
     subcategory put an HP laptop under "Backup & File Management" because it
     comes with cloud storage; an alert for a laptop must open a laptop shelf. */
  if (d.shelves && d.shelves.length) return `${SITE}/deals/${d.shelves[0]}/`;
  if (d.category && d.subcategory) return `${SITE}/deals/${encodeURIComponent(d.category)}/${slug(d.subcategory, 80)}/`;
  return d.category ? `${SITE}/deals/${encodeURIComponent(d.category)}/` : `${SITE}/`;
}
function basisWord(d: Deal) {
  if (d.store !== "Amazon") return "was";
  return (d.saving_basis_type || "").toUpperCase() === "WAS_PRICE" ? "typically" : "list price";
}

/* The Shabbos pause, 31 Dec. Build rule: everything that sends respects it,
   and an instant push is a send. The same window as the emails and
   ops.in_shabbos_window(): Friday noon to Saturday 8pm New York. Inside it
   the sweep still matches and claims; nothing is pushed, so every match
   stays 'pending' and watcher-alerts emails it when its own pause ends. */
function inShabbosWindow(d = new Date()) {
  const f = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York", weekday: "short", hour: "2-digit", hour12: false,
  });
  const o: Record<string, string> = {};
  for (const p of f.formatToParts(d)) o[p.type] = p.value;
  const hour = Number(o.hour) % 24;
  return (o.weekday === "Fri" && hour >= 12) || (o.weekday === "Sat" && hour < 20);
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

Deno.serve(async (req) => {
  const started = Date.now();
  const dryRun = new URL(req.url).searchParams.get("dry") === "1";
  const log: Record<string, unknown> = { dryRun };

  try {
    /* ---- 1. feed price history: no longer here ----
     * 31 Dec. Run over REST it had 8 seconds; it took 3.7 on a quiet minute
     * and failed on a busy one, and its failure stopped every alert behind
     * it (3 of 4 sweeps failed 01:15-02:00). It now runs inside the
     * database on its own schedule (cron ebf-feed-history, 5 minutes before
     * each sweep), where there is no 8-second limit and a slow run delays
     * nothing else. */

    /* ---- 2. the watchers, then only the deals that could match them ----
     * 31 Dec. This used to download every live deal (~16,000 rows) every
     * 15 minutes -- 1.5M rows a day -- to match a handful of watchers, and
     * it was most of the org's egress quota. Now the database returns only
     * deals that contain at least one watcher word (same word rule as
     * matcherFor), via rpc watcher_deal_candidates. Every rule below still
     * runs on top, so who gets told what is unchanged. */
    const watchers = await restJson<Array<{
      id: number; user_id: string; keyword: string; category: string | null;
      max_price: string | null; frequency: string;
    }>>("watchers?select=id,user_id,keyword,category,max_price,frequency&active=is.true");
    log.watchers = watchers.length;

    /* An empty deals_live is a fault upstream, not "no matches". A count
       (no rows sent) keeps that check without downloading the table. */
    /* The database counts deals_live every 5 minutes (ops.site_counts); an
       exact count over the whole view timed out on slow moments (09:01 UTC,
       1 Jan). A count older than 20 minutes means the counter stopped. */
    const cr = await rest("rpc/site_counts", { method: "POST", body: "{}",
      headers: { "Content-Type": "application/json" } });
    const counts = cr.ok ? await cr.json() : null;
    const total = Number(counts?.deals_live ?? 0);
    log.deals = total;
    if (!cr.ok || !total) throw new Error(`deals_live count unavailable (${cr.status})`);
    if (Number(counts?.age_minutes ?? 999) > 20) {
      throw new Error(`deals_live count is ${counts?.age_minutes} minutes old; ebf-site-counts stopped`);
    }

    const patterns = [...new Set(watchers.flatMap((w) =>
      (w.keyword || "").toLowerCase().split(/[^a-z0-9]+/).filter((x) => x && !STOP.has(x))
        .map((x) => {
          const stem = x.length > 3 && x.endsWith("s") && !x.endsWith("ss") ? x.slice(0, -1) : x;
          return `\\y${stem}(s|es)?\\y`;
        })))];
    const deals: Deal[] = [];
    const PAGE = 1000;
    for (let from = 0; patterns.length && from < 200000; from += PAGE) {
      const r = await rest(
        "rpc/watcher_deal_candidates?select=store,external_id,title,image_url,price,original_price,pct_off,saving," +
        "category,subcategory,product_type,tags,saving_basis_type,family,shelves,coupon_label" +
        `&order=pct_off.desc,saving.desc,external_id.asc&limit=${PAGE}&offset=${from}`,
        /* limit/offset, not a Range header: an rpc POST ignores Range and
           would hand back the same page forever (seen 31 Dec on the test). */
        { method: "POST", body: JSON.stringify({ p_patterns: patterns }) });
      if (!r.ok) throw new Error(`watcher_deal_candidates -> ${r.status} ${await r.text()}`);
      const rows: Deal[] = await r.json();
      deals.push(...rows);
      if (rows.length < PAGE) break;
    }
    log.candidates = deals.length;

    /* ---- 3. match ---- */

    /* what each watcher has already been told, and how much lately */
    const told = new Map<number, Set<string>>();
    const recent = new Map<number, number>();
    const byId = new Map(watchers.map((w) => [w.id, w]));
    if (watchers.length) {
      const ids = watchers.map((w) => w.id).join(",");
      for (let from = 0; from < 500000; from += PAGE) {
        const r = await rest(`watcher_sends?watcher_id=in.(${ids})&select=watcher_id,product_key,sent_at&order=id.asc`,
          { headers: { "Range-Unit": "items", Range: `${from}-${from + PAGE - 1}` } });
        if (!r.ok) throw new Error(`watcher_sends -> ${r.status} ${await r.text()}`);
        const rows: Array<{ watcher_id: number; product_key: string; sent_at: string }> = await r.json();
        for (const x of rows) {
          if (!told.has(x.watcher_id)) told.set(x.watcher_id, new Set());
          told.get(x.watcher_id)!.add(x.product_key);
          const win = WINDOW[byId.get(x.watcher_id)?.frequency ?? "instant"] ?? WINDOW.instant;
          if (Date.now() - new Date(x.sent_at).getTime() < win.hours * 3600_000) {
            recent.set(x.watcher_id, (recent.get(x.watcher_id) ?? 0) + 1);
          }
        }
        if (rows.length < PAGE) break;
      }
    }

    type Match = { watcher: typeof watchers[number]; d: Deal };
    const chosen: Match[] = [];
    const perWatcherMatches: Record<number, number> = {};
    for (const w of watchers) {
      const m = matcherFor(w.keyword);
      if (!m) continue;
      const wantsAccessory = ACCESSORY.test(w.keyword || "");
      const wantsToy = TOY.test(w.keyword || "") || ["toys", "baby"].includes((w.category || "").toLowerCase());
      const wantCat = (w.category || "").toLowerCase().trim();
      const anyCat = wantCat === "" || wantCat === "all" || wantCat === "any";
      const cats = anyCat ? null : new Set(CATEGORY_FAMILY[wantCat] ?? [wantCat]);
      const cap = w.max_price == null ? null : Number(w.max_price);
      let n = 0;
      const tiers: Deal[][] = [[], [], []];
      for (const d of deals) {   // already best deal first
        if (cats && !(d.category && cats.has(d.category))) continue;
        if (cap !== null && Number(d.price) > cap) continue;
        const hay = `${d.title} ${d.subcategory ?? ""} ${d.product_type ?? ""} ${(d.tags ?? []).join(" ")}`;
        let hits = 0;
        for (const re of m.words) if (re.test(hay)) hits++;
        if (hits < m.need) continue;
        if (!wantsAccessory && m.accessoryOf.some((re) => re.test(d.title))) continue;
        if (!wantsToy && TOY.test(d.title)) continue;
        n++;
        const at = d.title.search(m.phrase);
        tiers[at < 0 ? 2 : at < 70 ? 0 : 1].push(d);
      }
      const already = told.get(w.id) ?? new Set<string>();
      const win = WINDOW[w.frequency] ?? WINDOW.instant;
      const room = Math.min(MAX_PER_WATCHER, Math.max(0, win.cap - (recent.get(w.id) ?? 0)));
      const ranked = tiers.flat();
      // a family already told about counts as told: no second listing of it
      const families = new Set<string>(ranked.filter((d) => already.has(d.external_id))
                                            .map((d) => d.family || d.external_id));
      let picked = 0;
      for (const d of ranked) {
        if (picked >= room) break;
        if (already.has(d.external_id)) continue;   // never tell anyone twice
        const fam = d.family || d.external_id;
        if (families.has(fam)) continue;
        families.add(fam); chosen.push({ watcher: w, d }); picked++;
      }
      perWatcherMatches[w.id] = n;
    }
    log.matchesByWatcher = perWatcherMatches;
    log.selected = chosen.length;

    if (dryRun) {
      log.ms = Date.now() - started;
      return json({ ok: true, ...log, sample: chosen.map((c) => ({
        watcher: c.watcher.id, keyword: c.watcher.keyword, title: c.d.title.slice(0, 80),
        pct: c.d.pct_off, now: c.d.price, category: c.d.category })) });
    }

    /* ---- 4. claim once; push the instant ones ---- */
    let pushed = 0, already = 0, claimed = 0, retired = 0, toEmail = 0;
    let vapidReady = false;
    const shabbos = inShabbosWindow();
    if (shabbos) log.shabbos = "Shabbos pause: matches claimed, nothing pushed";
    for (const candidate of chosen) {
      const fresh=candidate.d.coupon_label ? await freshScannerDeal((p)=>rest(p),candidate.d,candidate.watcher.max_price) : candidate.d;
      if(!fresh) continue;
      const c={...candidate,d:fresh};
      const claim = await rest("watcher_sends", {
        method: "POST", headers: { Prefer: "return=minimal" },
        body: JSON.stringify({ watcher_id: c.watcher.id, product_key: c.d.external_id,
                               price_sent: Number(c.d.price), status: "pending" }),
      });
      if (claim.status === 409) { already++; continue; }
      if (!claim.ok) throw new Error(`claim -> ${claim.status} ${await claim.text()}`);
      claimed++;
      if (c.watcher.frequency !== "instant" || shabbos) { toEmail++; continue; }

      const subs = await restJson<Array<{ id: number } & PushSub>>(
        `push_subscriptions?select=id,endpoint,p256dh,auth&user_id=eq.${c.watcher.user_id}`);
      if (!subs.length) { toEmail++; continue; }   // watcher-alerts emails it
      if (!vapidReady) { await vapidPrivateKey(); vapidReady = true; }

      const now = Number(c.d.price), was = Number(c.d.original_price);
      const page = pageFor(c.d);
      const payload = JSON.stringify({
        title: `${c.d.pct_off}% off — ${c.d.title}`.slice(0, 120),
        body: `Now $${now.toFixed(2)}, ${basisWord(c.d)} $${was.toFixed(2)} at ${c.d.store}` + (c.d.coupon_label ? " | "+c.d.coupon_label : ""),
        image: c.d.image_url ?? undefined,
        product_key: c.d.external_id,
        navigate: page,
        data: { url: page, product_key: c.d.external_id },
      });

      let delivered = 0;
      for (const s of subs) {
        try {
          const status = await sendPush(s, payload, VAPID);
          if (status === 404 || status === 410) {
            await rest(`push_subscriptions?id=eq.${s.id}`, { method: "DELETE" });
            retired++;
          } else if (status >= 200 && status < 300) {
            delivered++;
            await rest(`push_subscriptions?id=eq.${s.id}`, {
              method: "PATCH", headers: { Prefer: "return=minimal" },
              body: JSON.stringify({ last_ok_at: new Date().toISOString(), fail_count: 0 }),
            });
          }
        } catch (_e) { /* one bad endpoint must not stop the sweep */ }
      }
      if (delivered > 0) {
        pushed++;
        const at = new Date().toISOString();
        await rest(`watcher_sends?watcher_id=eq.${c.watcher.id}&product_key=eq.${encodeURIComponent(c.d.external_id)}`, {
          method: "PATCH", headers: { Prefer: "return=minimal" },
          body: JSON.stringify({ status: "sent", delivered_at: at }),
        });
        await rest(`watchers?id=eq.${c.watcher.id}`, {
          method: "PATCH", headers: { Prefer: "return=minimal" },
          body: JSON.stringify({ last_sent_at: at }),
        });
      } else {
        toEmail++;   // stays 'pending': watcher-alerts emails it
      }
    }

    Object.assign(log, { claimed, pushed, alreadyTold: already, toEmail, retiredSubscriptions: retired,
                         ms: Date.now() - started });
    return json({ ok: true, ...log });
  } catch (e) {
    return json({ ok: false, error: String(e), ...log }, 500);
  }
});

