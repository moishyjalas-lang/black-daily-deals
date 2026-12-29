// EBF PRICE ENGINE
//
// 26 DEC: WHY THIS FILE NO LONGER CARRIES A HAND-PICKED BATCH COUNT.
//
// The site was found draining: 12,358 of 30,642 Amazon rows -- 40% of the
// catalogue -- had passed their 23-hour expiry and were invisible to shoppers,
// with 14,588 more within three hours of the same. What was left on the
// shelves was the same small set of showcase deals, unchanged for days. MJ saw
// it as "a lot of old stuff on the page", which was exactly right.
//
// Two causes, and the second is the one that matters.
//
// 1. The hot pass was taken WHOLE and only then cut to the size of the run, so
//    whenever it reached the run's size it filled every slot and the
//    stalest-first queue got nothing. 56 of 290 runs in a day were entirely
//    consumed; 47.7% of all capacity went to a few hundred ASINs that were
//    re-checked hourly while each still had 22 hours of life left. It is now
//    capped at a share of the run (hotShare), structurally unable to starve
//    the queue.
//
// 2. THE REAL FAULT: the engine's capacity was a constant and the catalogue
//    was not. maxBatches was set by hand to a number that suited the
//    catalogue on the day it was written. The catalogue then grew -- as it is
//    meant to, every time a subcategory is added -- and quietly crossed the
//    line where the queue could no longer get round it inside the expiry
//    window. Nothing announced the crossing. Rows simply began to expire.
//
// Raising the constant would have bought a few weeks and then failed the same
// way, on a later date, looking like a new bug. A number someone has to
// remember to raise is not a fix.
//
// So capacity is now DERIVED from the thing it depends on. Every run counts
// the catalogue and sizes itself to cover it inside ttlHours, with margin.
// Growth is absorbed automatically and silently, which is the point.
//
// Where it genuinely cannot -- a catalogue bigger than Amazon's daily
// transaction quota can service -- it does not fail quietly. It sizes to the
// ceiling, writes AT CEILING into the run log, and the watchdog turns that
// into an email. The one thing it must never do again is lose 40% of the site
// without saying so.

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
};

type Adapter = {
  store: string;
  ttlHours: number;
  batch: number;
  minBatches: number;
  batchCeiling: number;
  pauseMs: number;
  recheckHours: number;
  // How often every product should be re-read. NOT ttlHours: that is the
  // legal ceiling on storing a price, this is the refresh we aim for.
  targetRefreshHours: number;
  hotShelves?: boolean;
  hotShare?: number;
  hotRecheckHours?: number;
  needs: string[];
  seedUrl?: string;
  seedIds?: (doc: unknown) => string[];
  fetchBatch: (
    ids: string[],
    s: Secrets,
  ) => Promise<{ rows: Normalised[]; throttled?: boolean; failed?: number }>;
};

// How often cron calls this function. Must match the schedule on
// price-engine-amazon (*/5 = 12 an hour). The sizing maths below depends on
// it, so if the schedule ever changes, change this with it.
const RUNS_PER_HOUR = 12;

// Margin on top of the bare requirement. Absorbs the hot share, runs that
// stop early on a throttle, and the hours when a run finds less than it asked
// for. Without it the engine would be sized to exactly break even, and break
// even is indistinguishable from falling behind.
const SAFETY = 1.4;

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
  const r = await fetch(AMZ.TOKEN, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "client_credentials",
      scope: "creatorsapi::default",
      client_id: s.AMAZON_CREATORS_CLIENT_ID,
      client_secret: s.AMAZON_CREATORS_CLIENT_SECRET,
    }),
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
  // hours. 23 leaves an hour of safety. This is a legal limit, not a tuning
  // knob -- everything else here bends around it.
  ttlHours: 23,

  // One GetItems call takes 10 ASINs and costs ONE transaction, which is what
  // the daily quota counts.
  batch: 10,

  // Sizing floor and ceiling. The run size between them is computed per run
  // from the catalogue -- see sizeRun().
  //
  // The ceiling is set by the quota, not by taste: 22 batches x 288 runs =
  // 6,336 transactions a day, 73% of the 8,640 daily allowance. The remaining
  // 27% is deliberately left for the coupons job, the shelf checks, and hand
  // runs. Raising it past ~28 would spend the whole allowance and start
  // earning 429s, which cost a run its remaining batches.
  minBatches: 12,
  // Raised 22 -> 44 on 29 Dec. The old ceiling was set when the engine aimed
  // at 23 hours; against an 8-hour target it binds immediately and the engine
  // reports AT CEILING on every run without ever getting there.
  //
  // 44 x 288 = 12,672 transactions a day, just above the 12,146 that ran with
  // zero throttling on 27 Dec, and it leaves the coupons job and the shelf
  // checks their share. If Amazon does push back the run stops early by
  // itself and records it, so this is self-limiting rather than a gamble.
  batchCeiling: 44,

  // The TPS limit for this account is 1 transaction a second, so batches are
  // spaced just over a second apart. 22 batches is about 25 seconds of
  // pauses, comfortably inside the 150s cron timeout.
  pauseMs: 1100,

  // MJ, 29 Dec: "every single card has to update at least three times a
  // day", and then "the whole site updates at least every 3 hours".
  //
  // Three times a day is 8 hours and is reachable. Every 3 hours is not, and
  // the arithmetic is worth leaving here so nobody re-opens it:
  //
  //     catalogue 32,927, 288 runs a day, 10 ASINs a transaction
  //
  //     every 23h   17 batches    4,896 transactions a day   (what it was)
  //     every 12h   33 batches    9,504
  //     every  9h   43 batches   12,384
  //     every  8h   48 batches   13,824   <- three times a day
  //     every  3h  129 batches   37,152   <- what was asked for
  //
  // Amazon's baseline allowance is 8,640 a day and the most this account has
  // ever spent without a single throttle is 12,146 (27 Dec). 37,152 is three
  // times the allowance and four times anything proven, so every-3-hours is
  // quota-limited, not code-limited. It needs a bigger quota, which Amazon
  // grants on shipped revenue, or a smaller catalogue.
  targetRefreshHours: 8,

  // Rows become eligible at 3h rather than 7h. At the old value a row could
  // not even be CONSIDERED until 7 hours had passed, which put a floor under
  // the refresh interval no amount of capacity could get below.
  recheckHours: 3,

  hotShelves: true,
  // The hot pass may never take more than this share of a run.
  hotShare: 0.25,
  // A row checked within 3h is still fresh -- 20 hours of life left. Checking
  // it again hourly spent transactions to learn nothing.
  hotRecheckHours: 3,

  needs: ["AMAZON_CREATORS_CLIENT_ID", "AMAZON_CREATORS_CLIENT_SECRET"],
  seedUrl: "https://blackfridaydealseveryday.com/data/amazon-asins.json",
  seedIds: (doc) =>
    ((doc as { asins?: { asin: string }[] })?.asins ?? []).map((a) => a.asin),

  async fetchBatch(ids, s) {
    const token = await amazonToken(s);
    const res = await fetch(AMZ.API, {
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
    });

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

// Decide how big this run has to be, from the catalogue it has to cover.
//
// Every row must be re-checked inside ttlHours or it expires and leaves the
// site. So the engine needs, per run:
//
//     catalogue x SAFETY / (ttlHours x RUNS_PER_HOUR)
//
// At 30,642 rows: 30642 x 1.4 / (23 x 12) = 156 items, so 16 batches. That is
// the number that used to be typed in by hand -- now it moves on its own when
// the catalogue does.
//
// Returns the batch count, and whether the catalogue has outgrown the quota
// ceiling, which is the one case the engine cannot solve by itself.
function sizeRun(a: Adapter, catalogue: number) {
  const perRunNeeded = Math.ceil(
    (catalogue * SAFETY) / (a.targetRefreshHours * RUNS_PER_HOUR),
  );
  const batchesNeeded = Math.ceil(perRunNeeded / a.batch);
  const batches = Math.min(
    a.batchCeiling,
    Math.max(a.minBatches, batchesNeeded),
  );
  return {
    batches,
    perRunNeeded,
    atCeiling: batchesNeeded > a.batchCeiling,
    // The biggest catalogue this engine can keep fresh at full stretch, for
    // the alert to quote. Past this, the fix is a bigger quota or a smaller
    // catalogue -- not a tweak in here.
    maxCatalogue: Math.floor(
      (a.batchCeiling * a.batch * a.targetRefreshHours * RUNS_PER_HOUR) /
        SAFETY,
    ),
  };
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

async function hotIds(sb: any, a: Adapter): Promise<string[]> {
  if (!a.seedUrl) return [];
  const res = await fetch(a.seedUrl);
  if (!res.ok) return [];
  const doc = await res.json() as {
    asins?: { asin: string; category?: string; subcategory?: string }[];
  };
  const shelfOf = new Map<string, string>();
  for (const r of doc.asins ?? []) {
    if (r?.asin) shelfOf.set(r.asin, `${r.category ?? "?"}/${r.subcategory ?? "?"}`);
  }
  if (!shelfOf.size) return [];

  const staleBefore = new Date(
    Date.now() - (a.hotRecheckHours ?? 1) * 3600_000,
  ).toISOString();
  const { data } = await sb
    .from("live_prices")
    .select("external_id, discount, fetched_at")
    .eq("store", a.store)
    .eq("in_stock", true)
    .not("discount", "is", null)
    .order("discount", { ascending: false })
    .limit(4000);

  const perShelf = new Map<string, number>();
  const out: string[] = [];
  const rows = (data ?? []) as { external_id: string; discount: number | null; fetched_at: string }[];
  for (const row of rows) {
    const id = row.external_id;
    const shelf = shelfOf.get(id);
    if (!shelf) continue;
    const n = perShelf.get(shelf) ?? 0;
    if (n >= 3) continue;
    perShelf.set(shelf, n + 1);
    if (row.fetched_at <= staleBefore) out.push(id);
  }
  return out;
}

Deno.serve(async (req: Request) => {
  const sb = db();
  const started = new Date().toISOString();
  let checked = 0, updated = 0, failed = 0, throttled = 0;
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

    // Size this run to the catalogue it has to keep alive.
    const { count: catalogueCount } = await sb.from("live_prices")
      .select("external_id", { count: "exact", head: true })
      .eq("store", a.store);
    const catalogue = catalogueCount ?? 0;
    const size = sizeRun(a, catalogue);
    const roomFor = a.batch * size.batches;

    note += `catalogue ${catalogue}, target ${a.targetRefreshHours}h, ` +
      `sized ${size.batches}x${a.batch}=${roomFor}; `;
    if (size.atCeiling) {
      // Said out loud, every run, so the watchdog can see it and so this can
      // never again be a silent 40% loss. Needs a bigger quota or a smaller
      // catalogue; there is nothing left to tune in here.
      note += `AT CEILING: needs ${size.perRunNeeded}/run, ceiling gives ` +
        `${roomFor}; catalogue over ${size.maxCatalogue} cannot be kept fresh; `;
    }

    const cutoff = new Date(Date.now() - a.recheckHours * 3600_000).toISOString();

    const { data: due, error } = await sb
      .from("live_prices")
      .select("external_id")
      .eq("store", a.store)
      .lte("fetched_at", cutoff)
      .order("fetched_at", { ascending: true })
      .limit(roomFor);
    if (error) throw error;

    let ids: string[] = (due ?? []).map((r) => r.external_id as string);

    // The hot pass goes first but may never take the whole run. Taken whole,
    // it filled every slot on 56 runs of 290 and starved the queue -- see the
    // note at the top of this file.
    if (a.hotShelves && a.seedUrl) {
      try {
        const hot = await hotIds(sb, a);
        if (hot.length) {
          const cap = Math.max(1, Math.floor(roomFor * (a.hotShare ?? 0.25)));
          const picked = hot.slice(0, cap);
          const seen = new Set(picked);
          ids = picked.concat(ids.filter((i) => !seen.has(i))).slice(0, roomFor);
          note += `${picked.length} hot of ${hot.length} (cap ${cap}); `;
        }
      } catch {
        note += "hot pass skipped; ";
      }
    }

    const rows: Record<string, unknown>[] = [];
    const expires = new Date(Date.now() + a.ttlHours * 3600_000).toISOString();
    const now = new Date().toISOString();

    for (let i = 0; i < ids.length; i += a.batch) {
      const slice = ids.slice(i, i + a.batch);
      const got = await a.fetchBatch(slice, s);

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
    note += `error: ${e instanceof Error ? e.message : String(e)}`.slice(0, 300);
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
