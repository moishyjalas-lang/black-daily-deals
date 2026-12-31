import "jsr:@supabase/functions-js/edge-runtime.d.ts";

/* The daily and weekly deal digests.
 *
 * MJ's rule, set by voice on 24 Nov 2026 and unchanged:
 *   free members  -> one email a WEEK
 *   Everyday Plus -> the DAILY email (plus the price alerts they already get)
 *
 * This function is the plumbing only: who gets it, when it goes, and which
 * deals are in it. The look of the email is MJ's -- everything visual lives in
 * one function, renderHtml(), so it can be replaced wholesale without touching
 * any of the logic around it.
 *
 * Call it as:
 *   POST /deal-digest?kind=daily      send today's daily
 *   POST /deal-digest?kind=weekly     send this week's weekly
 *        &dry=1                       pick deals and recipients, send nothing
 *        &force=1                     override the Shabbos pause and the
 *                                     one-send-per-day guard (manual use only)
 *
 * Any real send must carry the header x-digest-token, matching the Vault
 * secret of the same name. ops.fire_digest() in the database supplies it, and
 * pg_cron calls that. Dry runs need no token.
 *
 * Four refusals are deliberate. Do not "fix" them into warnings:
 *   412  no postal address on file      -> sending would break US email law
 *   409  this digest already went today -> a retry must not double-send
 *   423  inside the Shabbos window      -> MJ does not publish then
 *   502  catalogue unreachable          -> reporting "no deals today" when we
 *                                          actually checked nothing is a lie
 */

const BREVO_API = "https://api.brevo.com/v3";
const SITE = "https://blackfridaydealseveryday.com";
const FROM_NAME = "Everyday Black Friday";
/* Same verified sender as watcher-alerts. hello@ is the only address with a
   live Cloudflare routing rule -- the catch-all is set to Drop, so a deals@
   sender would send fine and silently swallow every reply. */
const FROM_EMAIL = "hello@blackfridaydealseveryday.com";

/* Brevo's free plan is 300 emails a DAY, marketing and transactional together,
   and the price alerts share that budget. Leaving headroom on purpose: if the
   digest ever consumed all 300 it would silently kill the alerts people pay
   for. When the list outgrows this the plan has to change, not this number. */
const MAX_EMAILS_PER_RUN = 220;

const HERO_COUNT = 3;
/* Nine items, not the twelve this started at. Measured against the real feed:
   only 210 of 1,456 products carry a genuine was-price and clear the quality
   floor, and they come from just FIVE stores -- 112 of the 210 are Perfumania
   fragrances. At twelve, the per-store cap could not be met, the top-up
   fallback took over, and the email came out with four Anker power stations in
   it, two of them over $3,000. Nine real deals from several shops beats twelve
   with a pile-up. Raise this when the feed has more advertisers in it, not
   before. */
const LIST_COUNT = 6;

/* How long a product sits out before it can appear in the same kind of digest
   again. Without this the "biggest savings" list returns the same winners every
   morning and the daily email stops being worth opening. */
const COOLDOWN_DAYS: Record<string, number> = { daily: 5, weekly: 21 };

/* How long a STORE sits out of the top slot. Added 4 Dec 2026.
 *
 * The product cooldown above is keyed on product_key, and that turned out not
 * to be what a reader notices. The 29 Nov weekly led with a Rexing projector
 * at $299.99. The 6 Dec weekly was about to lead with a DIFFERENT Rexing
 * projector at $299.99 -- a different product_key, so the cooldown allowed it,
 * and two weeks running the top of the newsletter would have read as an advert
 * for one shop. MAX_HERO_PER_STORE already refuses that inside a single email;
 * this is the same rule with a memory between emails.
 *
 * Only the top slot is restricted. The store may still appear further down,
 * because the alternative is dropping good deals to satisfy a layout rule. */
const HERO_STORE_COOLDOWN_DAYS: Record<string, number> = { daily: 3, weekly: 14 };

/* Only about 274 of the 1,456 catalogue products carry a genuine merchant
   was-price, and only ~172 of those clear the quality floor. At twelve a day
   the cooldown would empty the pool and the email would stop going out
   entirely. So if the cooldown leaves too little to work with, it is relaxed
   for that run and the response says so. A repeated deal is a small problem;
   no email at all is a bigger one. */
const RELAX_IF_FEWER_THAN = 1.5;

/* Quality floor. A "deal" that saves a dollar on a $90 item is not a deal, and
   padding the email with those is how a newsletter teaches people to ignore it. */
const MIN_PCT_OFF = 15;
const MIN_SAVING = 5;

/* No more than this many from one store or one category, so twelve picks are
   twelve different things rather than one shop's clearance shelf. */
const MAX_PER_STORE = 3;
const MAX_PER_CATEGORY = 3;
/* Used only when the strict caps cannot fill the email. Still a cap, so a thin
   day degrades into "a bit repetitive" rather than "nine things from one shop". */
const MAX_PER_STORE_RELAXED = 4;

/* One hero per store. Without this the three deals at the top came out as
   three Rexing projectors -- all genuine, all well discounted, and reading
   like an ad for one shop. The top of the email is the part everyone sees, so
   it gets three different stores. */
const MAX_HERO_PER_STORE = 1;

/* The three deals at the top have to be things an ordinary reader might
   actually buy. Ranked purely on dollars saved, the feed's $5,299 solar
   generators win every time -- a technically enormous saving that almost
   nobody acts on, sitting where the best deal should be. Big-ticket items can
   still appear further down the email. */
const HERO_MAX_PRICE = 400;

/* Feed titles that are not a single buyable product. "Best gift under $200" is
   a collection page, and Shopify exports leave a "- Default Title" suffix on
   products with one variant. The suffix is cosmetic and gets trimmed; the
   collections are dropped. */
const NOT_A_PRODUCT = /(best gift|gift (?:under|guide)|^\s*bundle\s*$|^\s*sale\s*$|collection page)/i;

function cleanTitle(t: string) {
  return String(t || "")
    .replace(/\s*-\s*Default Title\s*$/i, "")
    .replace(/\s{2,}/g, " ")
    .trim();
}

/* Two listings for the same thing -- "AfterShot Pro 3, Photo Editor" and
   "AfterShot Pro 3, Photo Editor (Upgrade)" -- are one deal as far as a reader
   is concerned, and showing both wastes a slot. Compare on the title with any
   trailing bracket, size or variant stripped. */
function titleFingerprint(t: string) {
  return cleanTitle(t)
    .toLowerCase()
    .replace(/\([^)]*\)/g, " ")
    .replace(/\b\d+(\.\d+)?\s*(oz|ml|l|g|kg|lb|pack|ct|count|capsules|softgels|tablets)\b/g, " ")
    .replace(/[^a-z0-9]+/g, " ")
    .trim()
    .split(" ")
    .slice(0, 6)
    .join(" ");
}

type Product = {
  id?: string | number;
  title?: string;
  image?: string;
  affiliate_url?: string;
  store?: string;
  brand?: string;
  price?: number | string;
  original_price?: number | string;
  discount?: number;
  category?: string;
  subcategory?: string;
  shelves?: string[];
  saving_basis_type?: string | null;
  source?: string;
};

type Pick = {
  p: Product;
  key: string;
  price: number;
  was: number;
  saving: number;
  pct: number;
  url: string;
};

function esc(v: unknown) {
  return String(v ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!
  );
}

function money(v: unknown): number | null {
  const n = typeof v === "number"
    ? v
    : parseFloat(String(v ?? "").replace(/[^0-9.]/g, ""));
  return Number.isFinite(n) ? n : null;
}

function usd(n: number) {
  return "$" + n.toFixed(2);
}

/* Must match slug() in scripts/build-deal-pages.py exactly:
     re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60].rstrip("-")
   The deal page is written to deal/<slug>-<id>.html. Drift here means an email
   full of 404s, so this was checked against all 1,456 files on disk, not
   written from memory. */
function dealSlug(title: string, limit = 60) {
  const s = String(title || "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
  return s.slice(0, limit).replace(/-+$/, "") || "deal";
}

/* Every link in the email points at OUR page, never straight at the retailer.
   Two reasons, both load-bearing:
     - Amazon's Associates terms restrict affiliate links in email, and
       Walmart's forbid them outright without written permission. Linking to our
       own page keeps us inside both agreements whatever we add to the feed
       later.
     - The click lands on a page we own, which is worth something to us. */
function pageUrl(p: Product) {
  /* Amazon products have no /deal/ page of their own: they live on their
     shelf, which loads them live (the 24-hour price rule). */
  if (p.store === "Amazon") {
    /* The shelf WE filed it on (catalog_items.shelves), 31 Dec. Amazon's own
     subcategory sent an HP laptop to "Backup & File Management". */
    if (p.shelves && p.shelves.length) return `${SITE}/deals/${p.shelves[0]}/`;
    if (p.category && p.subcategory) {
      return `${SITE}/deals/${encodeURIComponent(p.category)}/${dealSlug(p.subcategory, 80)}/`;
    }
    return p.category ? `${SITE}/deals/${encodeURIComponent(p.category)}/` : `${SITE}/`;
  }
  return `${SITE}/deal/${dealSlug(String(p.title || ""))}-${encodeURIComponent(String(p.id))}`;
}

/* What the struck-through number is. Amazon's own was-price is its typical
   price; otherwise it is the merchant's list price, and the email says so. */
function basisLabel(p: Product) {
  if (p.store !== "Amazon") return "";
  return String(p.saving_basis_type || "").toUpperCase() === "WAS_PRICE" ? "typical price" : "list price";
}

/* A stable identity for "this product", matching watcher-alerts so the two jobs
   agree on what has already been sent. */
function productKey(p: Product) {
  if (p.id != null && String(p.id) !== "") return String(p.id).slice(0, 200);
  const u = String(p.affiliate_url || "");
  if (u) {
    try {
      const url = new URL(u);
      return (url.host + url.pathname).slice(0, 200);
    } catch { /* fall through */ }
  }
  return `${p.store || "?"}|${String(p.title || "").slice(0, 120)}`;
}

/* The store, normalised the one way it is compared everywhere in this file. */
function storeKey(p: Product) {
  return String(p.store || "?").toLowerCase().trim();
}

/* Date in New York, because every schedule on this site is Eastern and the
   container runs in UTC. A digest "for Sunday" must mean MJ's Sunday. */
function etParts(d = new Date()) {
  const f = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York",
    weekday: "short",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    hour12: false,
  });
  const o: Record<string, string> = {};
  for (const part of f.formatToParts(d)) o[part.type] = part.value;
  return {
    day: `${o.year}-${o.month}-${o.day}`,
    weekday: o.weekday,
    hour: Number(o.hour),
  };
}

/* Nothing goes out over Shabbos. Candle lighting moves week to week and this
   function has no table of times, so the window is deliberately WIDER than the
   real one: Friday noon to Saturday 8pm Eastern. Erring long means we sometimes
   hold a Saturday-night email until Sunday. Erring short would mean sending
   during Shabbos, which is the one outcome that is not acceptable. */
function inShabbosWindow(t = etParts()) {
  if (t.weekday === "Fri" && t.hour >= 12) return true;
  if (t.weekday === "Sat" && t.hour < 20) return true;
  return false;
}

async function loadDeals(rest_: (p: string) => string, H: Record<string, string>): Promise<Product[]> {
  const out: Product[] = [];
  const PAGE = 1000;
  for (let from = 0; from < 200000; from += PAGE) {
    const r = await fetch(rest_(
      "deals_live?select=store,external_id,title,image_url,affiliate_url,price,original_price," +
      "pct_off,category,subcategory,shelves,saving_basis_type&order=store.asc,external_id.asc"),
      { headers: { ...H, "Range-Unit": "items", Range: `${from}-${from + PAGE - 1}` } });
    if (!r.ok) return [];   // reported upstream as 502, never as "no deals"
    const rows: Array<Record<string, unknown>> = await r.json();
    for (const d of rows) {
      out.push({
        id: String(d.external_id), title: String(d.title || ""), image: (d.image_url as string) || undefined,
        affiliate_url: String(d.affiliate_url || ""), store: String(d.store || ""),
        price: d.price as string, original_price: d.original_price as string,
        discount: Number(d.pct_off), category: (d.category as string) || undefined,
        subcategory: (d.subcategory as string) || undefined,
        shelves: (d.shelves as string[]) || undefined,
        saving_basis_type: (d.saving_basis_type as string) || null,
      });
    }
    if (rows.length < PAGE) break;
  }
  return out;
}

function score(x: Pick) {
  /* Percentage off, leaned on by how much money is actually saved -- but the
     dollar term is square-rooted so it informs the ranking without running it.
     Straight dollars-saved put a $2,500 discount on a $7,800 power station at
     the top of every email; pure percentage puts a $3 saving on a $5 item
     there. sqrt keeps a $230 saving ahead of a $3 one without letting a
     $2,500 one win outright. */
  return x.pct * Math.sqrt(x.saving);
}

function buildPool(products: Product[], skip: Set<string>): Pick[] {
  const pool: Pick[] = [];
  for (const p of products) {
    const price = money(p.price);
    const was = money(p.original_price);
    if (price == null || was == null || was <= price) continue;
    if (!p.image || !p.title || p.id == null) continue;
    const title = cleanTitle(String(p.title));
    if (!title || NOT_A_PRODUCT.test(title)) continue;
    const saving = was - price;
    const pct = Math.round((1 - price / was) * 100);
    if (pct < MIN_PCT_OFF || saving < MIN_SAVING) continue;
    const key = productKey(p);
    if (skip.has(key)) continue;
    /* The cleaned title is what goes in the email and in the link, and
       pageUrl() must see the ORIGINAL title or the slug stops matching the
       file on disk. So the url is built first, from p, then the title is
       swapped for display. */
    const url = pageUrl(p);
    pool.push({ p: { ...p, title }, key, price, was, saving, pct, url });
  }
  pool.sort((a, b) => score(b) - score(a));
  return pool;
}

/* heroSkipStores: stores that held the top slot in a recent send of this kind.
   Kept out of the hero block if that is possible without emptying it. */
function choose(pool: Pick[], want: number, heroSkipStores: Set<string> = new Set()): Pick[] {

  const out: Pick[] = [];
  const perStore = new Map<string, number>();
  const perCat = new Map<string, number>();
  const seen = new Set<string>();

  const take = (x: Pick, storeCap: number) => {
    const st = storeKey(x.p);
    const ct = String(x.p.category || "?").toLowerCase();
    const fp = titleFingerprint(String(x.p.title || ""));
    if (fp && seen.has(fp)) return false;
    if ((perStore.get(st) || 0) >= storeCap) return false;
    if ((perCat.get(ct) || 0) >= MAX_PER_CATEGORY) return false;
    perStore.set(st, (perStore.get(st) || 0) + 1);
    perCat.set(ct, (perCat.get(ct) || 0) + 1);
    if (fp) seen.add(fp);
    out.push(x);
    return true;
  };

  /* Heroes first: affordable, one per store, and not a store that led a recent
     email. This pass is allowed to come up short -- the passes below fill any
     slots it could not. */
  for (const x of pool) {
    if (out.length >= HERO_COUNT) break;
    if (x.price > HERO_MAX_PRICE) continue;
    if (heroSkipStores.has(storeKey(x.p))) continue;
    take(x, MAX_HERO_PER_STORE);
  }
  /* Still short? Let the recently-led stores back in, one per store. A
     repetitive top beats an empty one, and this only happens when the feed has
     almost nothing else affordable in it. */
  for (const x of pool) {
    if (out.length >= HERO_COUNT) break;
    if (x.price > HERO_MAX_PRICE) continue;
    if (out.includes(x)) continue;
    take(x, MAX_HERO_PER_STORE);
  }
  /* If there were not enough stores to fill three heroes one-per-store, fill
     the remaining hero slots under the ordinary cap rather than ship two. */
  for (const x of pool) {
    if (out.length >= HERO_COUNT) break;
    if (x.price > HERO_MAX_PRICE) continue;
    if (out.includes(x)) continue;
    take(x, MAX_PER_STORE);
  }
  /* Then fill the rest of the email from everything, big-ticket included. */
  for (const x of pool) {
    if (out.length >= want) break;
    if (out.includes(x)) continue;
    take(x, MAX_PER_STORE);
  }
  /* If the diversity caps starved us, top up -- but under a looser cap, never
     with no cap at all. Ignoring the caps here is what produced the four-Anker
     email the first time this ran. */
  if (out.length < want) {
    for (const x of pool) {
      if (out.length >= want) break;
      if (out.includes(x)) continue;
      const st = storeKey(x.p);
      if ((perStore.get(st) || 0) >= MAX_PER_STORE_RELAXED) continue;
      perStore.set(st, (perStore.get(st) || 0) + 1);
      out.push(x);
    }
  }
  return out;
}

/* ------------------------------------------------------------------
   THE LOOK. This is the only function MJ needs to replace when he
   redesigns the email. It receives finished numbers and real URLs and
   returns a complete HTML document. Nothing above or below depends on
   how it is laid out.

   Three things in here are not decoration and must survive any redesign:
     1. the disclosure line ABOVE the first deal -- the FTC's standard is
        "difficult to miss", and a footer-only disclosure fails it
     2. the postal address in the footer -- required by CAN-SPAM
     3. the unsubscribe link
   ------------------------------------------------------------------ */
function renderHtml(
  kind: string,
  heroes: Pick[],
  rest: Pick[],
  unsubUrl: string,
  mailingAddress: string,
) {
  const heroHtml = heroes.map((x) => `
    <tr><td style="padding:0 0 18px">
      <table width="100%" style="border-collapse:collapse;background:#ffffff;border:1px solid #e8e4dc;border-radius:10px">
        <tr>
          <td width="112" valign="top" style="padding:14px">
            <a href="${esc(x.url)}"><img src="${esc(x.p.image)}" width="96" alt="${esc(x.p.title)}" style="display:block;width:96px;height:auto;border-radius:6px"></a>
          </td>
          <td valign="top" style="padding:14px 14px 14px 0">
            <a href="${esc(x.url)}" style="color:#1a1a1a;text-decoration:none;font-weight:700;font-size:16px;line-height:1.35">${esc(x.p.title)}</a>
            <div style="margin-top:7px;font-size:15px">
              <strong style="color:#1a1a1a">${usd(x.price)}</strong>
              <s style="color:#9a9a9a;margin-left:5px">${usd(x.was)}</s>${basisLabel(x.p) ? `<span style="color:#9a9a9a;font-size:12px;margin-left:3px">${basisLabel(x.p)}</span>` : ""}
              <span style="color:#1a7f37;font-weight:700;margin-left:5px">save ${usd(x.saving)}</span>
            </div>
            <div style="margin-top:3px;font-size:13px;color:#8a8a8a">${esc(x.p.store || "")} &middot; ${x.pct}% off</div>
            <a href="${esc(x.url)}" style="display:inline-block;margin-top:11px;padding:9px 16px;background:#d5a047;color:#1a1309;border-radius:7px;text-decoration:none;font-weight:700;font-size:13px">View Deal</a>
          </td>
        </tr>
      </table>
    </td></tr>`).join("");

  const restHtml = rest.map((x) => `
    <tr><td style="padding:11px 0;border-bottom:1px solid #ebe8e2">
      <a href="${esc(x.url)}" style="color:#1a1a1a;text-decoration:none;font-weight:600;font-size:14px">${esc(x.p.title)}</a>
      <div style="margin-top:3px;font-size:13px;color:#555">
        <strong>${usd(x.price)}</strong>
        <s style="color:#9a9a9a">${usd(x.was)}</s>${basisLabel(x.p) ? `<span style="color:#9a9a9a;font-size:12px"> ${basisLabel(x.p)}</span>` : ""}
        <span style="color:#1a7f37;font-weight:600">save ${usd(x.saving)}</span>
        <span style="color:#9a9a9a"> &middot; ${esc(x.p.store || "")}</span>
      </div>
    </td></tr>`).join("");

  const heading = kind === "daily" ? "Today&rsquo;s best deals" : "This week&rsquo;s best deals";

  return `<!DOCTYPE html>
<html><body style="margin:0;background:#f6f5f3;font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif">
  <div style="max-width:600px;margin:0 auto;padding:26px 18px">

    <div style="font-size:13px;letter-spacing:.14em;text-transform:uppercase;color:#a07a2a;font-weight:700">Everyday Black Friday</div>
    <div style="font-size:23px;font-weight:800;color:#141414;margin:5px 0 14px">${heading}</div>

    <!-- FTC: a material connection has to be disclosed where it is hard to
         miss. That means above the deals, not only in the footer. -->
    <div style="font-size:12.5px;color:#6a6a6a;background:#efece6;border-radius:7px;padding:10px 12px;margin-bottom:20px;line-height:1.5">
      We earn a commission when you buy through our links. It never changes the price you pay.
    </div>

    <table width="100%" style="border-collapse:collapse">${heroHtml}</table>

    ${rest.length ? `
    <div style="font-size:15px;font-weight:700;color:#141414;margin:16px 0 2px">More worth a look</div>
    <table width="100%" style="border-collapse:collapse">${restHtml}</table>` : ""}

    <div style="margin:24px 0 8px">
      <a href="${SITE}/search.html?sort=discount" style="display:inline-block;padding:12px 22px;background:#141414;color:#ffffff;border-radius:8px;text-decoration:none;font-weight:700;font-size:14px">See every deal &rarr;</a>
    </div>

    <div style="font-size:11.5px;color:#9a9a9a;line-height:1.65;border-top:1px solid #e3e0da;padding-top:15px;margin-top:20px">
      Prices are the retailer&rsquo;s and were correct when this was sent. They change without notice.<br><br>
      ${esc(mailingAddress)}<br>
      <a href="${esc(unsubUrl)}" style="color:#9a9a9a">Unsubscribe</a>
    </div>
  </div>
</body></html>`;
}

function subjectFor(kind: string, heroes: Pick[], total: number) {
  /* CAN-SPAM bans a deceptive subject, so the headline deal named here is the
     actual first item in the email and the count is the real count. */
  const top = heroes[0];
  if (!top) return kind === "daily" ? "Today's best deals" : "This week's best deals";
  const name = String(top.p.title || "").slice(0, 48).replace(/\s+\S*$/, "");
  /* "was" only where the old price really was charged; an Amazon list price
     is named as a list price, as it is on the site. */
  const word = basisLabel(top.p) === "list price" ? "list" : "was";
  return `${name} ${usd(top.price)} (${word} ${usd(top.was)}) + ${total - 1} more`;
}

async function sendEmail(
  apiKey: string,
  to: string,
  subject: string,
  html: string,
  unsubUrl: string,
) {
  const r = await fetch(`${BREVO_API}/smtp/email`, {
    method: "POST",
    headers: {
      "api-key": apiKey,
      accept: "application/json",
      "content-type": "application/json",
    },
    body: JSON.stringify({
      sender: { email: FROM_EMAIL, name: FROM_NAME },
      to: [{ email: to }],
      subject,
      htmlContent: html,
      /* Link only, no List-Unsubscribe-Post: one-click needs an endpoint that
         accepts POST and /alerts is a static page. Same reasoning as
         watcher-alerts -- promising a one-click we cannot honour is worse than
         offering the link on its own. */
      headers: { "List-Unsubscribe": `<${unsubUrl}>` },
    }),
  });
  const body = await r.text();
  const rem = r.headers.get("x-sib-ratelimit-remaining");
  return {
    ok: r.ok,
    status: r.status,
    body: body.slice(0, 300),
    remaining: rem == null ? null : Number(rem),
  };
}

Deno.serve(async (req: Request) => {
  const token = Deno.env.get("BREVO_API_KEY");
  const url = Deno.env.get("SUPABASE_URL");
  const key = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  if (!token || !url || !key) {
    return json({ error: "server not configured" }, 500);
  }

  const q = new URL(req.url).searchParams;
  const kind = (q.get("kind") || "").toLowerCase();
  const dry = q.get("dry") === "1";
  const force = q.get("force") === "1";
  if (kind !== "daily" && kind !== "weekly") {
    return json({ error: "kind must be daily or weekly" }, 400);
  }

  /* A real send needs the trigger token, a random value kept in Supabase
     Vault and read here with the service role.

     Why: verify_jwt is on, but the site's publishable key satisfies it and
     that key ships in the site's own JavaScript. Without this check anyone
     who read the page source could POST ?kind=weekly&force=1 repeatedly and
     mail the whole list from our verified domain as often as they liked --
     the fastest way there is to destroy a sending reputation.

     Dry runs stay open, because a preview sends nothing and being able to
     check tomorrow's picks from a browser is useful. */
  if (!dry) {
    const supplied = req.headers.get("x-digest-token") || "";
    const secRes = await fetch(`${url}/rest/v1/rpc/get_app_secret`, {
      method: "POST",
      headers: {
        apikey: key,
        Authorization: `Bearer ${key}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ p_name: "digest_trigger_token" }),
    });
    const expected = secRes.ok ? String(await secRes.json() || "") : "";
    if (!expected) {
      return json({
        error: "trigger token not configured",
        detail: "vault secret digest_trigger_token is missing, so no send can be authorised.",
      }, 500);
    }
    /* Length check first, then a constant-time compare, so the response time
       does not leak how much of the token was right. */
    let same = supplied.length === expected.length;
    for (let i = 0; i < expected.length; i++) {
      if (supplied.charCodeAt(i) !== expected.charCodeAt(i)) same = false;
    }
    if (!same) {
      return json({
        error: "x-digest-token missing or wrong",
        detail: "A real send must carry the trigger token. Add &dry=1 to preview instead.",
      }, 403);
    }
  }

  const now = etParts();
  if (inShabbosWindow(now) && !force && !dry) {
    return json({
      error: "Shabbos pause",
      detail: `Nothing is sent between Friday noon and Saturday 8pm Eastern. It is ${now.weekday} ${now.hour}:00 ET.`,
    }, 423);
  }

  const H = {
    apikey: key,
    Authorization: `Bearer ${key}`,
    "Content-Type": "application/json",
  };
  const rest_ = (p: string) => `${url}/rest/v1/${p}`;

  const since = new Date(
    Date.now() - (COOLDOWN_DAYS[kind] ?? 10) * 86400_000,
  ).toISOString();
  const heroSince = new Date(
    Date.now() - (HERO_STORE_COOLDOWN_DAYS[kind] ?? 7) * 86400_000,
  ).toISOString();

  const [catRes, addrRes, runRes, sentRes, heroRes, subsRes, proRes] = await Promise.all([
    loadDeals(rest_, H),
    fetch(rest_("site_settings?key=eq.mailing_address&select=value"), { headers: H }),
    fetch(rest_(`digest_runs?kind=eq.${kind}&for_day=eq.${now.day}&select=id,sent`), { headers: H }),
    fetch(rest_(`digest_items?kind=eq.${kind}&sent_at=gte.${since}&select=product_key`), { headers: H }),
    fetch(rest_(`digest_items?kind=eq.${kind}&was_hero=is.true&sent_at=gte.${heroSince}&select=store`), { headers: H }),
    fetch(rest_("newsletter_subscribers?status=eq.subscribed&select=email,plan"), { headers: H }),
    fetch(rest_("profiles?is_pro=is.true&select=email"), { headers: H }),
  ]);

  /* deals_live: the one table every page reads -- Amazon and every feed
     store, in stock, fresh, 15%+ off, proven if over 70%. Until 31 Dec this
     read data/catalog.json, which holds no Amazon at all, so the digest could
     never show the 15,000+ Amazon deals on the site. */
  const products: Product[] = catRes;
  if (!products.length) {
    return json({ error: "deals_live empty or unreachable" }, 502);
  }

  const mailingAddress = String(
    ((addrRes.ok ? await addrRes.json() : [])?.[0]?.value || ""),
  ).trim();
  /* A footer reading "Brooklyn, NY" is not an address. Require a number and
     enough length that a street and ZIP are actually present. */
  if (!(/\d/.test(mailingAddress) && mailingAddress.length >= 15) && !dry) {
    return json({
      error: "no mailing address configured",
      detail: "Set site_settings.mailing_address (street, city, state, ZIP). Required by US commercial email law.",
    }, 412);
  }

  const priorRun = (runRes.ok ? await runRes.json() : [])?.[0];
  if (priorRun && !force && !dry) {
    return json({
      error: "already sent",
      detail: `The ${kind} digest for ${now.day} already went out (${priorRun.sent} emails). Add &force=1 only if you mean to send it twice.`,
    }, 409);
  }

  const skip = new Set<string>(
    (sentRes.ok ? await sentRes.json() : []).map(
      (r: { product_key: string }) => r.product_key,
    ),
  );

  /* Stores that led a recent email of this kind. Kept off the top slot. */
  const heroSkipStores = new Set<string>(
    (heroRes.ok ? await heroRes.json() : [])
      .map((r: { store: string | null }) => String(r.store || "").toLowerCase().trim())
      .filter(Boolean),
  );

  /* Who gets this one.
     weekly -> free members on the newsletter list
     daily  -> paying members (Everyday Plus), from both the list and profiles
     A paying member is NEVER also sent the weekly: they already get the daily,
     and two deal emails in one morning reads as spam. */
  const subs: { email: string | null; plan: string | null }[] =
    subsRes.ok ? await subsRes.json() : [];
  const pros: { email: string | null }[] = proRes.ok ? await proRes.json() : [];

  const proEmails = new Set(
    pros.map((p) => String(p.email || "").toLowerCase().trim()).filter(Boolean),
  );
  for (const s of subs) {
    const plan = String(s.plan || "").toLowerCase();
    if (plan === "plus" || plan === "pro") {
      const e = String(s.email || "").toLowerCase().trim();
      if (e) proEmails.add(e);
    }
  }

  let recipients: string[];
  if (kind === "daily") {
    recipients = [...proEmails];
  } else {
    recipients = [...new Set(
      subs
        .map((s) => String(s.email || "").toLowerCase().trim())
        .filter((e) => e && !proEmails.has(e)),
    )];
  }

  const want = HERO_COUNT + LIST_COUNT;
  let pool = buildPool(products, skip);
  let relaxed = false;
  if (pool.length < want * RELAX_IF_FEWER_THAN) {
    /* Too little left after the cooldown. Rather than skip the send, ignore
       the cooldown for this run and say so in the result. */
    pool = buildPool(products, new Set());
    relaxed = true;
  }
  const picks = choose(pool, want, heroSkipStores);
  const heroes = picks.slice(0, HERO_COUNT);
  const listed = picks.slice(HERO_COUNT);

  if (!heroes.length) {
    return json({
      ok: true,
      kind,
      note: "no deal cleared the quality floor that hasn't been sent recently",
      cooldownDays: COOLDOWN_DAYS[kind],
      onCooldown: skip.size,
      candidates: products.length,
      poolSize: pool.length,
    });
  }

  const subject = subjectFor(kind, heroes, picks.length);

  if (dry) {
    return json({
      ok: true,
      dry: true,
      kind,
      forDay: now.day,
      shabbosWindow: inShabbosWindow(now),
      alreadySentToday: !!priorRun,
      addressOnFile: mailingAddress || null,
      recipients: recipients.length,
      sampleRecipients: recipients.slice(0, 3),
      poolSize: pool.length,
      cooldownRelaxed: relaxed,
      heroStoresOnCooldown: [...heroSkipStores],
      subject,
      picks: picks.map((x) => ({
        title: x.p.title,
        store: x.p.store,
        price: x.price,
        was: x.was,
        pct: x.pct,
        url: x.url,
      })),
    });
  }

  /* Nobody to send to. Added 4 Dec 2026.
   *
   * Before this, a run with no recipients still opened a digest_runs row whose
   * note was the subject line it would have used. Six daily runs in a row did
   * that -- 29 Nov to 4 Dec, every one with recipients 0 and sent 0 -- and
   * because nothing was sent, nothing went on cooldown, so all six carried an
   * IDENTICAL subject. job_health() then reported "3 or more runs sharing an
   * identical note", which read like a bug in the picking and was not: the
   * daily goes to Everyday Plus members and there are none yet.
   *
   * The run is still recorded, because a job that did nothing should leave a
   * trace. Only the note changes, so the record says what actually happened. */
  if (!recipients.length) {
    await fetch(rest_("digest_runs"), {
      method: "POST",
      headers: { ...H, Prefer: "return=minimal,resolution=merge-duplicates" },
      body: JSON.stringify({
        kind,
        for_day: now.day,
        recipients: 0,
        item_count: 0,
        sent: 0,
        failed: 0,
        finished_at: new Date().toISOString(),
        note: kind === "daily"
          ? "no recipients: the daily goes to Everyday Plus members and there are none yet"
          : "no recipients: nobody is subscribed to the weekly",
      }),
    });
    return json({
      ok: true,
      kind,
      forDay: now.day,
      recipients: 0,
      sent: 0,
      note: "nobody to send to, so nothing was sent and nothing was put on cooldown",
    });
  }

  // Open the run first, so a crash mid-send still leaves a record.
  const openRes = await fetch(rest_("digest_runs"), {
    method: "POST",
    headers: { ...H, Prefer: "return=representation,resolution=merge-duplicates" },
    body: JSON.stringify({
      kind,
      for_day: now.day,
      recipients: recipients.length,
      item_count: picks.length,
      note: subject.slice(0, 300),
    }),
  });
  const run = (openRes.ok ? await openRes.json() : [])?.[0];
  const runId = run?.id ?? null;

  let sent = 0, failed = 0;
  const failures: Record<string, unknown>[] = [];

  for (const email of recipients) {
    if (sent >= MAX_EMAILS_PER_RUN) {
      failures.push({ note: "run limit reached", remaining: recipients.length - sent });
      break;
    }
    const unsub = `${SITE}/alerts?unsub=${encodeURIComponent(email)}`;
    const r = await sendEmail(
      token,
      email,
      subject,
      renderHtml(kind, heroes, listed, unsub, mailingAddress),
      unsub,
    );
    if (r.ok) sent++;
    else {
      failed++;
      if (failures.length < 10) {
        failures.push({ to: email.replace(/^(.{3}).*@/, "$1***@"), status: r.status, detail: r.body });
      }
    }
    if (r.status === 429 || (r.remaining != null && r.remaining < 5)) {
      await new Promise((res) => setTimeout(res, 60_000));
    }
  }

  /* Only record the products as "sent" if at least one email actually went.
     Burning the cooldown on a failed run would hide these deals from the next
     attempt for days.

     store and was_hero are recorded here so the NEXT run can keep one shop off
     the top slot. Only the hero block is flagged, because that is the part
     that drives the subject line and the part a reader sees first. */
  if (runId && sent > 0) {
    await fetch(rest_("digest_items"), {
      method: "POST",
      headers: { ...H, Prefer: "return=minimal" },
      body: JSON.stringify(
        picks.map((x, i) => ({
          run_id: runId,
          kind,
          product_key: x.key,
          price_sent: x.price,
          store: String(x.p.store || "").slice(0, 120) || null,
          was_hero: i < HERO_COUNT,
        })),
      ),
    });
  }
  if (runId) {
    await fetch(rest_(`digest_runs?id=eq.${runId}`), {
      method: "PATCH",
      headers: { ...H, Prefer: "return=minimal" },
      body: JSON.stringify({ finished_at: new Date().toISOString(), sent, failed }),
    });
  }

  return json({
    ok: true,
    kind,
    forDay: now.day,
    subject,
    items: picks.length,
    cooldownRelaxed: relaxed,
    heroStoresOnCooldown: [...heroSkipStores],
    recipients: recipients.length,
    sent,
    failed,
    failures,
  });
});

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

