/* Everyday Black Friday — price alert sweep.
 *
 * Runs on a schedule. Four jobs, in order:
 *   1. read the live catalogue and record every price that changed
 *   2. work out which changes are a GENUINE drop, not a bounce
 *   3. match those against people's watchers
 *   4. send one browser notification per match, never the same twice
 *
 * It is safe to run as often as you like: everything is idempotent, and the
 * dedupe index on watcher_sends is what guarantees a shopper is never told
 * about the same product twice.
 */
import { sendPush, type PushSub } from "./webpush.ts";

const SUPABASE_URL = Deno.env.get("SUPABASE_URL")!;
const SERVICE_KEY  = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;
/* data/catalog.json, not data/products.json: the master list every feed
   network's importer merges into, built by scripts/build-catalog.py. Pointed
   at products.json this swept CJ only, so when Rakuten went live on 27 Nov
   2026 its 340 products -- including the 132 with a genuine merchant
   was-price, the best drop candidates on the site -- were invisible to the
   one job that exists to spot price drops. Reading the master list means a
   network added later is covered with no change here. */
const CATALOGUE    = Deno.env.get("CATALOGUE_URL") ??
  "https://blackfridaydealseveryday.com/data/catalog.json";
/* The public key is public by design -- it ships in the site's JavaScript so a
   browser can subscribe. The private key is NOT here and is not in the repo:
   it lives encrypted in Supabase Vault and is fetched below with the service
   role, through a function the site's own JavaScript has no permission to call. */
const VAPID = {
  subject:    Deno.env.get("VAPID_SUBJECT") ?? "mailto:hello@blackfridaydealseveryday.com",
  publicKey:  Deno.env.get("VAPID_PUBLIC_KEY") ??
    "BJlmOCBeBRPHQ7ta46G-Ep4sq8bA8kTxpAo6iuOK5lB7vXY2zzfkDRn-lE9XXbRmeQ7cwK5UhIxn0m7M6JBQS8w",
  privateKey: Deno.env.get("VAPID_PRIVATE_KEY") ?? "",
};

/* Read once per invocation and keep it in memory only. */
async function vapidPrivateKey(): Promise<string> {
  if (VAPID.privateKey) return VAPID.privateKey;
  const r = await rest("rpc/get_app_secret", {
    method: "POST",
    body: JSON.stringify({ p_name: "vapid_private_key" }),
  });
  if (!r.ok) throw new Error(`vault read -> ${r.status} ${await r.text()}`);
  const v = await r.json();
  VAPID.privateKey = typeof v === "string" ? v : "";
  if (!VAPID.privateKey) throw new Error("vapid_private_key is not in the vault");
  return VAPID.privateKey;
}

/* A drop only counts if it clears all three bars. The 30-day low is the
   important one: it defeats the oldest trick in retail, where a price is
   quietly raised and then "dropped" back to where it always was. */
const MIN_DROP_PCT = 5;
const MIN_DROP_ABS = 1;

function rest(path: string, init: RequestInit = {}) {
  return fetch(`${SUPABASE_URL}/rest/v1/${path}`, {
    ...init,
    headers: {
      apikey: SERVICE_KEY,
      Authorization: `Bearer ${SERVICE_KEY}`,
      "Content-Type": "application/json",
      ...(init.headers ?? {}),
    },
  });
}

async function restJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const r = await rest(path, init);
  if (!r.ok) throw new Error(`${path} -> ${r.status} ${await r.text()}`);
  const t = await r.text();
  return (t ? JSON.parse(t) : []) as T;
}

/* changed_at is read back as well as written. PostgREST requires every object
   in a bulk insert to carry an IDENTICAL set of keys, and an earlier version
   of this job added changed_at only to rows whose price had moved -- so the
   moment one run held both a moved and an unmoved price, PostgREST rejected
   the whole batch with PGRST102 "All object keys must match" and the sweep
   wrote nothing. It only ever succeeded on its first run, when every product
   was new and therefore every row counted as changed.

   The deployed function was fixed for this. The copy in the repo was not, and
   deploying it unchanged on 24 Dec would have reintroduced the bug while
   fixing a different one. Carrying the existing value forward keeps the key
   present on every row without overwriting the date a price really moved. */
type Known = {
  product_key: string; price: string; low_30d: string | null;
  changed_at: string | null;
};

type Product = {
  id?: string; title?: string; price?: number | string; store?: string;
  category?: string; subcategory?: string; image?: string; affiliate_url?: string;
  brand?: string;
  /* the feed's list price and its own percentage -- present on the rows
     that are actually on offer, absent on the rest */
  original_price?: number | string; discount?: number | string;
};

Deno.serve(async (req) => {
  const started = Date.now();
  const dryRun = new URL(req.url).searchParams.get("dry") === "1";
  const log: Record<string, unknown> = { dryRun };

  try {
    if (!VAPID.publicKey) {
      return new Response(
        JSON.stringify({ error: "VAPID public key is not configured" }),
        { status: 500, headers: { "Content-Type": "application/json" } });
    }

    /* ---- 1. the catalogue as it stands right now ---- */
    const cat = await fetch(CATALOGUE, { headers: { "cache-control": "no-cache" } });
    if (!cat.ok) throw new Error(`catalogue -> ${cat.status}`);
    const products: Product[] = await cat.json();
    const live = products.filter((p) =>
      p && p.id && p.title && p.affiliate_url && Number(p.price) > 0);
    log.catalogue = live.length;

    /* ---- 2. what we knew before ---- */
    /* Read in pages. PostgREST caps one response at 1,000 rows, so a plain
       select returns only part of the catalogue and quietly makes every
       product past the cap look brand new on every single run. Ordering is
       explicit because row order otherwise shifts as rows are updated, which
       would make the paging skip and repeat records. */
    const before = new Map<string, Known>();
    {
      const PAGE = 1000;
      for (let from = 0; from < 500000; from += PAGE) {
        const r = await rest(
          "product_prices?select=product_key,price,low_30d,changed_at&order=product_key.asc",
          { headers: { "Range-Unit": "items", Range: `${from}-${from + PAGE - 1}` } });
        if (!r.ok) throw new Error(`product_prices -> ${r.status} ${await r.text()}`);
        const rows: Known[] = await r.json();
        for (const k of rows) before.set(k.product_key, k);
        if (rows.length < PAGE) break;
      }
    }
    log.known = before.size;

    const upserts: unknown[] = [];
    const history: unknown[] = [];
    const drops: Array<Product & { _was: number; _now: number; _pct: number }> = [];
    const now = new Date().toISOString();

    for (const p of live) {
      const key = String(p.id);
      /* Money is compared at two decimals. The column is numeric(10,2) and the
         feed sometimes carries more precision, which made unchanged prices
         look changed on every run. */
      const price = Math.round(Number(p.price) * 100) / 100;
      const prior = before.get(key);
      const priorPrice = prior ? Math.round(Number(prior.price) * 100) / 100 : null;
      const priorLow = prior && prior.low_30d != null
        ? Math.round(Number(prior.low_30d) * 100) / 100 : null;
      const changed = priorPrice === null || priorPrice !== price;
      const low30 = priorLow === null ? price : Math.min(priorLow, price);

      /* original_price and discount come straight from the network feed.
         They were never written, and that was the whole reason a network
         product could not be ranked: prev_price is the PREVIOUSLY SEEN
         price, so on a stable row it equals price and yields no discount.
         Of 25,152 rows, four had prev_price above price. Meanwhile the
         feed had the real list price all along. */
      const listPrice = p.original_price != null
        ? Math.round(Number(p.original_price) * 100) / 100 : null;
      const feedDiscount = p.discount != null && Number.isFinite(Number(p.discount))
        ? Math.round(Number(p.discount)) : null;

      upserts.push({
        product_key: key, title: p.title, store: p.store ?? null,
        category: p.category ?? null, image: p.image ?? null,
        url: p.affiliate_url, price,
        prev_price: changed && priorPrice !== null ? priorPrice : (prior ? priorPrice : null),
        original_price: listPrice,
        /* trust the feed's own percentage when it gives one, and work it
           out from the two prices when it does not -- never invent one
           from prev_price */
        discount: feedDiscount !== null ? feedDiscount
          : (listPrice !== null && listPrice > price && listPrice > 0
              ? Math.round(((listPrice - price) / listPrice) * 100) : null),
        low_30d: low30, updated_at: now,
        // always present, so every object in the batch has matching keys
        changed_at: changed ? now : (prior ? prior.changed_at : null),
      });

      if (changed) history.push({ product_key: key, price });

      /* A genuine drop: we had a previous price, it fell by enough to be
         worth anyone's attention, and it is now at or below the cheapest
         this product has been in the last 30 days. */
      if (priorPrice !== null && price < priorPrice) {
        const absolute = priorPrice - price;
        const pct = (absolute / priorPrice) * 100;
        const atLow = priorLow === null || price <= priorLow;
        if (absolute >= MIN_DROP_ABS && pct >= MIN_DROP_PCT && atLow) {
          drops.push({ ...p, _was: priorPrice, _now: price, _pct: Math.round(pct) });
        }
      }
    }
    log.changed = history.length;
    log.drops = drops.length;

    if (!dryRun && upserts.length) {
      // Chunked: a single 1,300-row upsert is a big request to push through
      // PostgREST in one go.
      for (let i = 0; i < upserts.length; i += 500) {
        const r = await rest("product_prices?on_conflict=product_key", {
          method: "POST",
          headers: { Prefer: "resolution=merge-duplicates,return=minimal" },
          body: JSON.stringify(upserts.slice(i, i + 500)),
        });
        if (!r.ok) throw new Error(`upsert -> ${r.status} ${await r.text()}`);
      }
      if (history.length) {
        for (let i = 0; i < history.length; i += 500) {
          await rest("price_history", {
            method: "POST",
            headers: { Prefer: "return=minimal" },
            body: JSON.stringify(history.slice(i, i + 500)),
          });
        }
      }
    }

    /* ---- 3. match drops against watchers ---- */
    if (!drops.length) {
      log.ms = Date.now() - started;
      return new Response(JSON.stringify({ ok: true, ...log }),
        { headers: { "Content-Type": "application/json" } });
    }

    const watchers = await restJson<Array<{
      id: number; user_id: string; keyword: string; category: string | null;
      max_price: string | null; frequency: string;
    }>>("watchers?select=id,user_id,keyword,category,max_price,frequency&active=is.true");
    log.watchers = watchers.length;

    type Match = { watcher: typeof watchers[number]; p: typeof drops[number] };
    const matches: Match[] = [];
    for (const w of watchers) {
      const kw = (w.keyword || "").toLowerCase().trim();
      if (!kw) continue;
      const cap = w.max_price == null ? null : Number(w.max_price);
      for (const p of drops) {
        const hay = `${p.title ?? ""} ${p.brand ?? ""} ${p.store ?? ""}`.toLowerCase();
        if (!hay.includes(kw)) continue;
        if (w.category && p.category && w.category !== p.category) continue;
        if (cap !== null && p._now > cap) continue;
        matches.push({ watcher: w, p });
      }
    }
    log.matches = matches.length;

    if (dryRun) {
      log.ms = Date.now() - started;
      return new Response(JSON.stringify({ ok: true, ...log,
        sample: matches.slice(0, 5).map((m) => ({
          keyword: m.watcher.keyword, title: m.p.title, was: m.p._was, now: m.p._now })) }),
        { headers: { "Content-Type": "application/json" } });
    }

    /* ---- 4. send, once each ---- */
    await vapidPrivateKey();
    let sent = 0, skipped = 0, retired = 0, queued = 0, undelivered = 0;
    for (const m of matches) {
      /* A daily or weekly watcher cannot be pushed to right now -- that needs
         a digest, which is still to build. Their match is claimed as 'pending'
         so the drop is not lost: the drop exists only on the run where the
         price moved, so a claim marked sent is an alert destroyed in silence. */
      const instant = m.watcher.frequency === "instant";
      /* Claimed as 'pending', never as 'sent'. The claim's job is to stop a
         crash mid-run from double-sending, and the unique index makes it
         permanent -- so recording it as 'sent' before anything has actually
         been delivered destroys the alert outright. That is not theoretical:
         the first run of this fixed sweep matched 7 drops for the "dash cam"
         watcher, whose owner has no push subscription at all, and burned 6 of
         them. Only a delivered push promotes a row to 'sent'. */
      const claim = await rest("watcher_sends", {
        method: "POST",
        headers: { Prefer: "return=minimal" },
        body: JSON.stringify({
          watcher_id: m.watcher.id, product_key: String(m.p.id), price_sent: m.p._now,
          status: "pending",
        }),
      });
      if (claim.status === 409) { skipped++; continue; }   // already told them
      if (!claim.ok) { skipped++; continue; }
      if (!instant) { queued++; continue; }

      const subs = await restJson<Array<{ id: number } & PushSub>>(
        `push_subscriptions?select=id,endpoint,p256dh,auth&user_id=eq.${m.watcher.user_id}`);

      const payload = JSON.stringify({
        title: `${m.p._pct}% off — ${m.p.title}`.slice(0, 120),
        body: `Now $${m.p._now.toFixed(2)}, was $${m.p._was.toFixed(2)} at ${m.p.store ?? "the store"}`,
        image: m.p.image ?? undefined,
        product_key: String(m.p.id),
        navigate: m.p.affiliate_url,
        data: { url: m.p.affiliate_url, product_key: String(m.p.id) },
      });

      let delivered = 0;
      for (const s of subs) {
        try {
          const status = await sendPush(s, payload, VAPID);
          if (status === 404 || status === 410) {
            // The browser threw this subscription away. So do we.
            await rest(`push_subscriptions?id=eq.${s.id}`, { method: "DELETE" });
            retired++;
          } else if (status >= 200 && status < 300) {
            sent++; delivered++;
            await rest(`push_subscriptions?id=eq.${s.id}`, {
              method: "PATCH",
              headers: { Prefer: "return=minimal" },
              body: JSON.stringify({ last_ok_at: new Date().toISOString(), fail_count: 0 }),
            });
          }
        } catch (_e) { /* one bad endpoint must not stop the sweep */ }
      }

      /* Only now, with a push genuinely accepted by a browser's push service,
         does the claim become a send. A watcher with no subscription, or whose
         every endpoint failed, keeps a 'pending' row that a digest or a retry
         can still honour once they have somewhere to receive it. */
      if (delivered > 0) {
        await rest(`watcher_sends?watcher_id=eq.${m.watcher.id}` +
                   `&product_key=eq.${encodeURIComponent(String(m.p.id))}`, {
          method: "PATCH",
          headers: { Prefer: "return=minimal" },
          body: JSON.stringify({
            status: "sent", delivered_at: new Date().toISOString() }),
        });
        await rest(`watchers?id=eq.${m.watcher.id}`, {
          method: "PATCH",
          headers: { Prefer: "return=minimal" },
          body: JSON.stringify({ last_sent_at: new Date().toISOString() }),
        });
      } else {
        undelivered++;
      }
    }

    log.sent = sent; log.skipped = skipped; log.retiredSubscriptions = retired;
    log.queuedForDigest = queued; log.pendingNoDelivery = undelivered;
    log.ms = Date.now() - started;
    return new Response(JSON.stringify({ ok: true, ...log }),
      { headers: { "Content-Type": "application/json" } });
  } catch (e) {
    return new Response(
      JSON.stringify({ ok: false, error: String(e), ...log }),
      { status: 500, headers: { "Content-Type": "application/json" } });
  }
});
