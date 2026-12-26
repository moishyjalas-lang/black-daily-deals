// EBF PRICE ENGINE -- one engine, one adapter per store.
//
// MJ, 20 Dec: "don't forget we need not only Amazon, all the big companies,
// so we have to build it with a way that it could run."
//
// The first version was Amazon from top to bottom: its token call, its field
// names, its batch size, its store name written in nine places. Adding
// Walmart would have meant a second copy of the whole thing, and then a
// third, each drifting from the others.
//
// So the engine below knows nothing about any shop. It claims the rows whose
// prices have expired, hands the ids to an ADAPTER, writes back what comes
// out, and logs the run. A new store is a new entry in ADAPTERS: where to get
// its list of ids, how to fetch a batch, and how to read one product out of
// its answer. Nothing else changes.
//
// WHAT EVERY ADAPTER MUST RESPECT
//
// Caching windows are set by each programme's own agreement, not by us:
//   Amazon  -- 24h for non-image content, an image LINK only, ASINs forever
//              (Associates IP License 2(h)). We use 23h to leave headroom.
//   eBay    -- 6h for listing data, 24h for the rest, and eBay content must
//              be kept visually apart from other stores' (API licence 3.3).
//   CJ, Rakuten -- no stated time limit, but an accuracy duty: a price that
//              is wrong is a misleading advertisement whatever the contract
//              says.
// So ttlHours belongs to the adapter. The engine never assumes 24.
//
// Nothing any shop sends is ever committed to git. It lives here, in
// live_prices, with an expiry, and the site reads it through the
// live_prices_fresh view -- which only serves rows inside their window.
//
//   POST /price-engine?store=Amazon          run one store
//   POST /price-engine?store=Amazon&seed=1   and top up its id list first
//
// The store parameter defaults to Amazon so the existing cron entry, which
// does not pass one, keeps working unchanged.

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
  ttlHours: number;      // that programme's own caching window, minus headroom
  batch: number;         // ids per request
  maxBatches: number;    // requests per run, to stay inside the daily quota
  pauseMs: number;       // gap between requests, to stay inside the rate limit
  recheckHours: number;  // how often an id comes round again. NOT ttlHours --
                         // see the note on the Amazon adapter below.
  expiringHours?: number; // unread this long goes ahead of the hot shelves
  hotMin?: number;       // hot ids still read per run when others are expiring
  hotShelves?: boolean;  // work out the ids a shopper sees first, and check
                         // those far more often than the rest
  needs: string[];       // secret names that must be present
  seedUrl?: string;      // our own list of ids for this store
  seedIds?: (doc: unknown) => string[];
  // Returns what it could read, or throws. `throttled` asks the engine to
  // stop this run early rather than burn the rest of the quota.
  fetchBatch: (
    ids: string[],
    s: Secrets,
  ) => Promise<{ rows: Normalised[]; throttled?: boolean; failed?: number }>;
};

// --------------------------------------------------------------------------
// Amazon. Behaviour preserved exactly from the single-store engine, including
// the two things that were expensive to learn.
// --------------------------------------------------------------------------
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
    // Job 3, 22 Dec. Probe run 51165932205 asked for every offers resource
    // the documentation names, SEPARATELY, because one unknown name is
    // rejected with the whole request. dealDetails is accepted and carries
    // badge ("Ends in "), endTime, startTime and accessType. Two of the ten
    // ASINs asked about were on a deal and carried it.
    //
    // promotions and deliveryInfo were REJECTED -- they are not resources on
    // this API, whatever a search result says.
    //
    // There is no percent-claimed field anywhere in the response. MJ asked
    // for one. Amazon does not publish it here, so nothing invents it.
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
  // Reuse the token across batches in a run instead of asking per batch.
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
  ttlHours: 23,          // clause 2(h) allows 24; one hour of headroom
  batch: 10,             // Amazon counts 10 ASINs as ONE transaction
  // 12 a run x ~288 runs = ~3,456 requests a day. Amazon's starting
  // allowance is 8,640; the nightly top-up takes about 3,600 and the build's
  // own price step about 400, so this sits at roughly 86% of the day's quota.
  // 21 Dec actually spent 3,291 with zero throttling, so this is barely more
  // than the engine was already using -- and when Amazon does push back, the
  // run stops early by itself and price_engine_runs records it.
  maxBatches: 12,
  pauseMs: 1100,         // under 1 TPS, the starting allowance

  // HOW OFTEN AN ID COMES ROUND, which is a different question from how long
  // we may SHOW what we read. The two were the same number here, and that was
  // the bug.
  //
  // ttlHours is Amazon's rule: clause 2(h) says do not display non-image
  // content older than 24 hours. It is a CEILING on display.
  //
  // The run used to pick ids with `expires_at <= now()`, so an id that had
  // just been read could not be read again for 23 hours. Measured on 22 Dec:
  // 11,277 Amazon rows, every one read inside the last 24 hours, and ZERO due
  // -- the engine had nothing to do and the quota sat unused.
  //
  // The run counts for 20 and 21 Dec look like three passes a day (31,692 and
  // 32,904 ids checked). They were not. The nightly top-up adds new ASINs,
  // and a brand-new row is seeded already due, so those were catch-up days
  // for ids that had never been read. Today, with the list settled, the
  // engine managed one pass. Nothing on the site moved more than once a day.
  //
  // MJ, 22 Dec: "I want 3 times a day, everything in the website should
  // refresh." So the cadence is its own number, and 7 hours gives three full
  // passes a day deliberately. 11,277 ids / 10 per request x 3 = ~3,383
  // requests a day, against 3,291 actually spent on 21 Dec and no throttling
  // at all in three days. Same cost, on purpose instead of by luck.
  recheckHours: 7,

  // The front of every shelf, every hour. A shelf renders its products
  // sorted by discount and shows the top of that list first, so the "hot"
  // set is the biggest discount on each shelf -- the prices a shopper
  // actually sees. It is worked out here from the shelf map the seed
  // already downloads, rather than from a file some build step has to
  // remember to write, because a second list is a list that drifts.
  hotShelves: true,

  // The hot shelves may only use what the rest of the catalogue can spare.
  // Measured 25 Dec: 29,167 ids need a read inside 23 hours, a day has room
  // for 34,560, and hot rechecks were taking about 15,000 of them. So 10,945
  // products had passed their 23 hours and were hidden, some 6,400 of them
  // deals when last read. An id unread for 21 hours now goes first, and hot
  // keeps 10 of the 120 places. Same number of requests as before.
  //
  // It was 15 for 29,167 products. A day later there were 30,642 and 15 left
  // about 960 hidden. 10 holds up to MAX_CATALOGUE in fetch-amazon-all.py;
  // test_price_engine_budget.py proves the pair, so change them together.
  expiringHours: 21,
  hotMin: 10,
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
    // "itemsResult", not "itemResults". Reading the wrong key cost a day of
    // believing eligibility was still under review: zero items, zero errors.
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
        // A deal that has finished is not a deal. Amazon sends its own end
        // time, so the card can stop claiming it on the minute rather than
        // when our cache happens to turn over.
        deal_badge: deal?.badge ?? null,
        deal_ends: deal?.endTime ?? null,
        deal_access: deal?.accessType ?? null,
      });
    }
    return { rows };
  },
};

// --------------------------------------------------------------------------
// The register. Adding a shop happens here and nowhere else.
//
// Still to write, each needing only its own object:
//   Walmart   -- Impact affiliate API, id = item id
//   Target    -- Impact, id = TCIN
//   eBay      -- Browse API, id = legacy item id. ttlHours MUST be 6 for
//                listing data, and eBay content has to stay visually apart
//                from other stores' on the page.
//   Geekbuying, Banggood -- CJ product feed, id = CJ advertiser SKU
// --------------------------------------------------------------------------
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
  // An environment variable wins, so a key can be rotated without a migration.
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

/** The ids a shopper meets first: the biggest discount on each shelf.
 *
 * MJ, 22 Dec: "the homepage and the top of each shelf get checked every
 * hour. The rest follows behind."
 *
 * A shelf page sorts its products by discount and renders the top of that
 * list, so the front row of a shelf IS its best discounts. That makes the
 * hot set derivable rather than something a build step has to publish: the
 * shelf for each id is in the same amazon-asins.json the seed already
 * downloads, and the discount is already in live_prices.
 *
 * Three per shelf, and only those not read in the last hour. Across 238
 * stocked shelves that is at most ~714 ids, and in practice far fewer,
 * because most were read within the hour already.
 */
// The client's generics differ between the caller and here, and arguing with
// them buys nothing: every field this reads is named and cast below.
// deno-lint-ignore no-explicit-any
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

  const hourAgo = new Date(Date.now() - 3600_000).toISOString();
  const { data } = await sb
    .from("live_prices")
    .select("external_id, discount, fetched_at")
    .eq("store", a.store)
    .eq("in_stock", true)
    .not("discount", "is", null)
    .order("discount", { ascending: false })
    .limit(4000);

  const perShelf = new Map<string, number>();
  const out: { external_id: string; fetched_at: string }[] = [];
  const rows = (data ?? []) as { external_id: string; discount: number | null; fetched_at: string }[];
  for (const row of rows) {
    const id = row.external_id;
    const shelf = shelfOf.get(id);
    if (!shelf) continue;
    const n = perShelf.get(shelf) ?? 0;
    if (n >= 3) continue;                       // the front row, not the shelf
    perShelf.set(shelf, n + 1);
    if (row.fetched_at <= hourAgo) out.push(row);
  }
  // Longest unread first, so a short allowance goes round every shelf rather
  // than to the same biggest discounts each hour.
  out.sort((x, y) => Date.parse(x.fetched_at) - Date.parse(y.fetched_at));
  return out.map((r) => r.external_id);
}

/** What one run reads: hot ids, but never at the cost of a price expiring.
 *
 * `expiring` and `rest` are both oldest first. Hot gets every place the
 * expiring ids leave free, and at least `hotMin`.
 */
function pickIds(hot: string[], expiring: string[], rest: string[], room: number, hotMin: number): string[] {
  const hotRoom = Math.max(hotMin, room - expiring.length);
  return [...new Set([...hot.slice(0, hotRoom), ...expiring, ...rest])].slice(0, room);
}

Deno.serve(async (req: Request) => {
  const sb = db();
  const started = new Date().toISOString();
  let checked = 0, updated = 0, failed = 0, throttled = 0;
  let note = "";

  const url = new URL(req.url);
  // Defaults to Amazon so the cron entry that passes no store keeps working.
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

    // Oldest first, by when it was last READ -- not by when it expires. See
    // the long note on recheckHours in the Amazon adapter: those were the
    // same number, so nothing could refresh more than once a day.
    const roomFor = a.batch * a.maxBatches;
    const cutoff = new Date(Date.now() - a.recheckHours * 3600_000).toISOString();

    const { data: due, error } = await sb
      .from("live_prices")
      .select("external_id, fetched_at")
      .eq("store", a.store)
      .lte("fetched_at", cutoff)
      .order("fetched_at", { ascending: true })
      .limit(roomFor);
    if (error) throw error;

    let ids: string[] = (due ?? []).map((r) => r.external_id as string);

    // PRODUCTS THAT HAVE NEVER HAD A PRICE: handled in the DATABASE, not here.
    //
    // seed() inserts a new id with status "pending" and expires_at in the
    // past, but does not set fetched_at -- so the column default, now(),
    // applied, and the window above (last READ more than recheckHours ago)
    // could not see it for seven hours. On 23 Dec that hid 5,927 products
    // the top-up had just added: on their shelves, queued, and ignored by
    // the engine meant to price them.
    //
    // The fix is the trigger in
    // supabase/migrations/20261223_pending_price_is_overdue.sql, which sets
    // fetched_at to 'epoch' on any pending row. They are then maximally
    // overdue and the query above already puts them first, oldest-first,
    // with no change needed in this file.
    //
    // There WAS a version of this logic here, selecting status='pending'
    // separately. It was taken out on purpose: it made the repo claim
    // behaviour the deployed function did not have, and a source file that
    // disagrees with production is precisely the fault that cost 402 shelves
    // earlier the same night. One mechanism, in one place, that is actually
    // running.
    //
    // If this is ever moved back into the engine, remove the trigger in the
    // same change -- two mechanisms doing one job is how they drift.

    // The ids a shopper sees first go to the FRONT of this run, on their own
    // much shorter clock, in the places pickIds() can spare them. A deal on the homepage going stale is visible in a
    // way that one on page nine of a shelf is not.
    if (a.hotShelves && a.seedUrl) {
      try {
        const hot = await hotIds(sb, a);
        if (hot.length) {
          const soon = Date.now() - (a.expiringHours ?? a.ttlHours) * 3600_000;
          const expiring = (due ?? [])
            .filter((r) => Date.parse(r.fetched_at as string) <= soon)
            .map((r) => r.external_id as string);
          ids = pickIds(hot, expiring, ids, roomFor, a.hotMin ?? 0);
          note += `${hot.length} hot; `;
        }
      } catch {
        // A hot pass that cannot be worked out is not a reason to skip the
        // run. Everything still comes round on its ordinary clock.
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

      // An id the shop did not return is gone or no longer accessible. Mark
      // it so it stops being shown, but keep the row: its page must not 404.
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

    // ONE write, however many products this run touched.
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
