// EBF PRICE ENGINE
//
// Keeps Amazon prices live inside Amazon's rules. Every 5 minutes it asks the
// database what is due, reads those products from Amazon's Creators API ten
// at a time, and writes price, list price, stock, deal details and Amazon's
// own saving-basis type back into live_prices with a 23-hour expiry.
//
// 30 DEC 2026: WHAT TO CHECK NOW COMES FROM THE DATABASE, IN TIERS.
//
// Before this, every product ran on one 8-hour clock and a "hot pass" read
// its list of shelves from the published repo file amazon-asins.json.
// Measured that day: 16,796 of 34,169 products (49%) could never appear on
// the site -- under 15% off, out of stock, or unavailable -- and got the same
// attention as the homepage. The limit that binds is Amazon's DAILY call cap
// (baseline 8,640; 12,146 ran clean on 27 Dec), so every call on an invisible
// product was a call not spent where shoppers look.
//
// engine_due_ids() in the database now hands back, in order:
//   front page and glitch cards older than 10 minutes (capped at a quarter
//     of the run, so it can never starve the rest -- it did on 29 Dec)
//   a guaranteed 15% for never-priced and can't-show products older than
//     22 hours, so a product that has just become a deal is caught in a day
//   showable deals (in stock, 15%+ off) older than 5 hours
// The run is sized to what is due. When nothing is due, nothing is spent.
// The tiers live in SQL so they can be tuned without redeploying this.
//
// Coverage is guarded by price-engine-watchdog: every product must still be
// refreshed inside 24 hours, or it emails.

import { createClient } from "jsr:@supabase/supabase-js@2";

type Secrets = Record<string, string>;

type Normalised = {
  external_id: string;
  price?: number | null;
  original_price?: number | null;
  discount?: number | null;
  currency?: string;
  in_stock?: boolean;
  availability?: string | null;
  image_url?: string | null;
  title?: string | null;
  affiliate_url?: string | null;
  deal_badge?: string | null;
  deal_ends?: string | null;
  deal_access?: string | null;
  // Amazon's own label for the strikethrough: a price the item has actually
  // sold at, or a list price. deals_live accepts a saving over 70% (and a
  // glitch) only on Amazon's own reference price.
  saving_basis_type?: string | null;
};

type Adapter = {
  store: string;
  ttlHours: number;
  batch: number;
  batchCeiling: number;
  pauseMs: number;
  needs: string[];
  seedUrl?: string;
  seedIds?: (doc: unknown) => string[];
  fetchBatch: (
    ids: string[],
    s: Secrets,
  ) => Promise<{ rows: Normalised[]; throttled?: boolean; failed?: number }>;
};

const AMZ = {
  TOKEN: "https://api.amazon.com/auth/o2/token",
  API: "https://creatorsapi.amazon/catalog/v1/getItems",
  MARKET: "www.amazon.com",
  TAG: "everydaybl079-20",
  RESOURCES: [
    "images.primary.large",
    "itemInfo.title",
    "offersV2.listings.price",
    "offersV2.listings.availability",
    "offersV2.listings.dealDetails",
  ],
};

let amzToken: { value: string; until: number } | null = null;

async function amazonToken(s: Secrets): Promise<string> {
  if (amzToken && Date.now() < amzToken.until) return amzToken.value;
  const form = new URLSearchParams();
  form.set("grant_type", "client_credentials");
  form.set("scope", "creatorsapi::default");
  form.set("client_id", s.AMAZON_CREATORS_CLIENT_ID);
  form.set("client_secret", s.AMAZON_CREATORS_CLIENT_SECRET);
  const r = await fetch(AMZ.TOKEN, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: form,
    signal: AbortSignal.timeout(20_000),
  });
  if (!r.ok) {
    throw new Error(`token ${r.status}: ${(await r.text()).slice(0, 180)}`);
  }
  const body = await r.json();
  amzToken = {
    value: body.access_token,
    until: Date.now() + Math.max(60, (body.expires_in ?? 3600) - 120) * 1000,
  };
  return amzToken.value;
}

function firstMoney(obj: unknown): Record<string, unknown> | null {
  const seen: unknown[] = [obj];
  while (seen.length) {
    const n = seen.shift();
    if (n && typeof n === "object") {
      const o = n as Record<string, unknown>;
      if (typeof o.amount === "number" && typeof o.currency === "string") return o;
      for (const v of Object.values(o)) seen.push(v);
    }
  }
  return null;
}

const amazon: Adapter = {
  store: "Amazon",

  // Fixed by Amazon's Operating Agreement 2(h): a price may be stored for 24
  // hours. 23 leaves an hour of safety. A legal limit, not a tuning knob.
  ttlHours: 23,

  // One GetItems call takes 10 ASINs and costs ONE transaction, which is what
  // the daily quota counts.
  batch: 10,

  // 44 calls x 288 runs = 12,672 transactions a day, just above the 12,146
  // that ran with zero throttling on 27 Dec. If Amazon pushes back the run
  // stops early by itself and records it, so this is self-limiting.
  batchCeiling: 44,

  // The account's limit is 1 transaction a second, so calls are spaced just
  // over a second apart: 44 calls is about 48 seconds, inside the cron timeout.
  pauseMs: 1100,

  needs: ["AMAZON_CREATORS_CLIENT_ID", "AMAZON_CREATORS_CLIENT_SECRET"],

  // Manual seeding only (?seed=1). Day to day, new products reach live_prices
  // through ops.catalog_sync_tick() and catalog_items, not this file.
  seedUrl: "https://blackfridaydealseveryday.com/data/amazon-asins.json",
  seedIds: (doc) =>
    ((doc as { asins?: { asin: string }[] })?.asins ?? []).map((a) => a.asin),

  async fetchBatch(ids, s) {
    const token = await amazonToken(s);
    /* 31 Dec: no request may hang the run. At 03:25 one Amazon answer never
       came, the run sat until the 150-second limit killed it, and nothing was
       written or recorded. 20 seconds, then this batch counts as failed and
       the run carries on. */
    let res: Response;
    try {
      res = await fetch(AMZ.API, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
        "x-marketplace": AMZ.MARKET,
      },
      body: JSON.stringify({
        itemIds: ids,
        itemIdType: "ASIN",
        marketplace: AMZ.MARKET,
        partnerTag: AMZ.TAG,
        languagesOfPreference: ["en_US"],
        resources: AMZ.RESOURCES,
      }),
      signal: AbortSignal.timeout(20_000),
    });
    } catch (_e) {
      return { rows: [], failed: ids.length };
    }

    if (res.status === 429) return { rows: [], throttled: true };
    if (!res.ok) return { rows: [], failed: ids.length };

    const body = await res.json();
    const items = body?.itemsResult?.items ?? body?.itemResults?.items ?? [];

    const rows: Normalised[] = [];
    for (const it of items) {
      const asin = it?.asin;
      if (!asin) continue;
      const listing = it?.offersV2?.listings?.[0] ?? {};
      const priceBlock = listing?.price ?? {};
      const money = firstMoney(priceBlock);
      const basis = firstMoney(priceBlock?.savingBasis);
      const avail = listing?.availability?.type ?? null;
      const deal = listing?.dealDetails ?? null;
      rows.push({
        external_id: asin,
        price: money?.amount as number ?? null,
        original_price: basis?.amount as number ?? null,
        discount: priceBlock?.savings?.percentage ?? null,
        currency: (money?.currency as string) ?? "USD",
        in_stock: avail === "IN_STOCK" || avail === "IN_STOCK_SCARCE",
        availability: avail,
        image_url: it?.images?.primary?.large?.url ?? null,
        title: it?.itemInfo?.title?.displayValue ?? null,
        affiliate_url: it?.detailPageURL ?? null,
        deal_badge: deal?.badge ?? null,
        deal_ends: deal?.endTime ?? null,
        deal_access: deal?.accessType ?? null,
        saving_basis_type: (priceBlock?.savingBasis?.savingBasisType ??
                            priceBlock?.savingBasis?.type ?? null) as string | null,
      });
    }
    return { rows };
  },
};

const ADAPTERS: Record<string, Adapter> = { Amazon: amazon };

function db() {
  return createClient(
    Deno.env.get("SUPABASE_URL")!,
    Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!,
    { auth: { persistSession: false } },
  );
}

async function secrets(sb: ReturnType<typeof db>): Promise<Secrets> {
  const out: Secrets = {};
  const { data } = await sb.from("private_engine_secrets").select("name,value");
  for (const row of data ?? []) out[row.name as string] = row.value as string;
  for (const a of Object.values(ADAPTERS)) {
    for (const k of a.needs) {
      const v = Deno.env.get(k);
      if (v) out[k] = v;
    }
  }
  return out;
}

async function seed(sb: ReturnType<typeof db>, a: Adapter): Promise<number> {
  if (!a.seedUrl || !a.seedIds) return 0;
  const r = await fetch(a.seedUrl);
  if (!r.ok) return 0;
  const ids = a.seedIds(await r.json());
  if (!ids.length) return 0;
  const rows = ids.map((id) => ({
    store: a.store,
    external_id: id,
    expires_at: new Date(Date.now() - 60_000).toISOString(),
    status: "pending",
  }));
  for (let i = 0; i < rows.length; i += 500) {
    await sb.from("live_prices").upsert(rows.slice(i, i + 500), {
      onConflict: "store,external_id",
      ignoreDuplicates: true,
    });
  }
  return rows.length;
}

Deno.serve(async (req: Request) => {
  const sb = db();
  const started = new Date().toISOString();
  let checked = 0, updated = 0, failed = 0, throttled = 0;
  let granted = 0, callsMade = 0;   // the shared Amazon budget (ops.amazon_take)
  let note = "";

  const url = new URL(req.url);
  const wanted = url.searchParams.get("store") ?? "Amazon";
  const a = ADAPTERS[wanted];

  if (!a) {
    return new Response(
      JSON.stringify({
        error: `no adapter for store '${wanted}'`,
        have: Object.keys(ADAPTERS),
      }),
      { status: 400, headers: { "Content-Type": "application/json" } },
    );
  }

  try {
    if (url.searchParams.get("seed") === "1") {
      note = `seeded ${await seed(sb, a)} ids; `;
    }

    const s = await secrets(sb);
    const missing = a.needs.filter((k) => !s[k]);
    if (missing.length) {
      throw new Error(`${a.store}: missing ${missing.join(", ")}`);
    }

    // What is due, in tier order, from the database. See the top of this file.
    const roomFor = a.batch * a.batchCeiling;
    const { data: due, error } = await sb.rpc("engine_due_ids", {
      p_store: a.store, p_limit: roomFor,
    });
    if (error) throw error;
    const dueRows = (due ?? []) as { external_id: string; tier: number }[];
    let ids: string[] = dueRows.map((r) => r.external_id);

    /* THE SHARED AMAZON BUDGET, 31 Dec. Every caller of this Amazon account
       -- this engine and the GitHub jobs -- takes its calls from one daily
       budget in the database (ops.amazon_take) before spending them. The
       engine may use everything up to the daily cap; the jobs share a capped
       part, so they can never starve the homepage. ids are already in tier
       order, so a short grant drops the least urgent products first. */
    const wantCalls = Math.ceil(ids.length / a.batch);
    if (wantCalls > 0) {
      const { data: g, error: gErr } = await sb.rpc("amazon_take", {
        p_source: "price-engine", p_want: wantCalls,
      });
      if (gErr) throw gErr;
      granted = Number(g) || 0;
      if (granted < wantCalls) {
        note += `budget: ${granted} of ${wantCalls} calls granted; `;
        ids = ids.slice(0, granted * a.batch);
      }
    }
    const byTier = [0, 0, 0, 0];
    for (const r of dueRows) byTier[r.tier] = (byTier[r.tier] ?? 0) + 1;
    note += `due ${ids.length} of room ${roomFor} (front ${byTier[1]}, ` +
      `showable ${byTier[2]}, rest ${byTier[3]}); `;
    if (ids.length >= roomFor) note += "BACKLOG: queue fuller than one run; ";

    const rows: Record<string, unknown>[] = [];
    const expires = new Date(Date.now() + a.ttlHours * 3600_000).toISOString();
    const now = new Date().toISOString();

    for (let i = 0; i < ids.length; i += a.batch) {
      const slice = ids.slice(i, i + a.batch);
      const got = await a.fetchBatch(slice, s);
      callsMade++;

      if (got.throttled) {
        throttled++;
        note += `${a.store} throttled: stopped early; `;
        break;
      }
      failed += got.failed ?? 0;
      if (got.failed) continue;

      const seenNow = new Set<string>();
      for (const n of got.rows) {
        seenNow.add(n.external_id);
        rows.push({
          ...n,
          store: a.store,
          fetched_at: now,
          expires_at: expires,
          status: "ok",
        });
        updated++;
      }

      // Asked about, not returned: Amazon no longer offers it. It leaves the
      // site on this write, not at the end of its 23 hours.
      for (const id of slice) {
        if (!seenNow.has(id)) {
          rows.push({
            store: a.store,
            external_id: id,
            status: "unavailable",
            in_stock: false,
            fetched_at: now,
            expires_at: expires,
          });
        }
      }
      checked += slice.length;
      await new Promise((r) => setTimeout(r, a.pauseMs));
    }

    if (rows.length) {
      const { error: upErr } = await sb.from("live_prices")
        .upsert(rows, { onConflict: "store,external_id" });
      if (upErr) throw upErr;
    }
  } catch (e) {
    failed++;
    /* Supabase errors are plain objects, not Error instances, so this used
       to log "error: [object Object]" (31 Dec: 18:15, 14:25, 06:45) and the
       cause was lost. Keep their message, code and hint. */
    const o = e as { message?: string; code?: string; details?: string; hint?: string };
    const msg = e instanceof Error ? e.message
      : (o && typeof o === "object" && (o.message || o.code))
        ? [o.code, o.message, o.details, o.hint].filter(Boolean).join(" | ")
        : JSON.stringify(e);
    note += `error: ${msg}`.slice(0, 300);
  }

  // give back what was granted and not spent, and report any throttle
  if (granted > 0 || throttled > 0) {
    await sb.rpc("amazon_note", {
      p_source: "price-engine", p_unused: Math.max(0, granted - callsMade), p_throttled: throttled,
    });
  }

  await sb.from("price_engine_runs").insert({
    store: a.store,
    started_at: started,
    checked,
    updated,
    failed,
    throttled,
    note: note.trim() || null,
  });

  return new Response(
    JSON.stringify({ store: a.store, checked, updated, failed, throttled, note: note.trim() }),
    { headers: { "Content-Type": "application/json" } },
  );
});

