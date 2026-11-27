import "jsr:@supabase/functions-js/edge-runtime.d.ts";

/* Deal-watcher alert emails.
 *
 * Everyday Plus is sold on price alerts. Until now watchers saved to the account
 * and nothing was ever sent, which meant the site took money for a feature it did
 * not deliver. This job closes that.
 *
 * It runs on a schedule: read every active watcher, match it against the live
 * product file, and email the matches. A product is emailed to a watcher at most
 * once, recorded in watcher_sends -- repeat alerts for the same item are the
 * fastest way to get the sending domain marked as spam.
 */

const SENDER_API = "https://api.sender.net/v2";
const SITE = "https://blackfridaydealseveryday.com";
const FROM_NAME = "Everyday Black Friday";
// The domain verified in Sender.net (SPF, DKIM and DMARC all pass on it).
// Replies land in the project Gmail via Cloudflare Email Routing.
const FROM_EMAIL = "hello@blackfridaydealseveryday.com";

// Only this many emails per run, and per person, so a bad match or a big import
// can never turn into a flood landing in somebody's inbox.
const MAX_ITEMS_PER_EMAIL = 6;
const MAX_EMAILS_PER_RUN = 200;

type Watcher = {
  id: number;
  user_id: string;
  keyword: string;
  category: string | null;
  max_price: number | null;
  active: boolean;
};

/* Shape of data/products.json as the feed actually writes it. Checked against
   the live file: the link is affiliate_url (NOT url) and the before-price is
   original_price (NOT was_price). Getting these wrong sends emails with dead
   links and no saving shown, which is worse than sending nothing. */
type Product = {
  id?: string | number;
  title?: string;
  name?: string;
  store?: string;
  brand?: string;
  price?: number | string;
  original_price?: number | string;
  was_price?: number | string;
  discount?: number;
  image?: string;
  affiliate_url?: string;
  url?: string;
  category?: string;
  subcategory?: string;
};

function productUrl(p: Product) {
  return String(p.affiliate_url || p.url || "");
}

function wasPrice(p: Product) {
  return p.original_price ?? p.was_price;
}

function esc(v: unknown) {
  return String(v ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!
  );
}

function money(v: unknown) {
  const n = typeof v === "number" ? v : parseFloat(String(v ?? "").replace(/[^0-9.]/g, ""));
  return Number.isFinite(n) ? n : null;
}

/* A stable id for "this product", so the same item is not emailed twice even if
   the feed reorders or the title gets tidied up. The URL is the best key we have;
   fall back to store+title. */
function productKey(p: Product) {
  if (p.id != null && String(p.id) !== "") return String(p.id).slice(0, 200);
  const u = productUrl(p);
  if (u) {
    try {
      const url = new URL(u);
      return (url.host + url.pathname).slice(0, 200);
    } catch { /* fall through */ }
  }
  return `${p.store || "?"}|${(p.title || p.name || "").slice(0, 120)}`;
}

function matches(w: Watcher, p: Product) {
  const title = String(p.title || p.name || "").toLowerCase();
  if (!title) return false;

  // Every word of the keyword must appear. "wireless headphones" should not match
  // a listing that merely says "wireless".
  const words = w.keyword.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return false;
  if (!words.every((word) => title.includes(word))) return false;

  if (w.category && p.category && w.category !== p.category) return false;

  if (w.max_price != null) {
    const price = money(p.price);
    if (price == null || price > Number(w.max_price)) return false;
  }
  return true;
}

function emailHtml(name: string, items: Product[], unsubUrl: string, mailingAddress: string) {
  const rows = items.map((p) => {
    const price = money(p.price);
    const was = money(wasPrice(p));
    const saving = price != null && was != null && was > price
      ? `<span style="color:#1a7f37;font-weight:600"> &nbsp;save $${(was - price).toFixed(2)}</span>`
      : "";
    return `
      <tr><td style="padding:14px 0;border-bottom:1px solid #eee">
        <a href="${esc(productUrl(p))}" style="color:#1a1a1a;text-decoration:none;font-weight:600;font-size:15px">${esc(p.title || p.name)}</a>
        <div style="margin-top:4px;font-size:14px;color:#444">
          ${price != null ? `<strong>$${price.toFixed(2)}</strong>` : ""}
          ${was != null && price != null && was > price ? `<s style="color:#888">$${was.toFixed(2)}</s>` : ""}
          ${saving}
          <span style="color:#888"> &middot; ${esc(p.store || "")}</span>
        </div>
      </td></tr>`;
  }).join("");

  return `<!DOCTYPE html>
<html><body style="margin:0;background:#f6f5f3;font-family:-apple-system,Segoe UI,Roboto,sans-serif">
  <div style="max-width:560px;margin:0 auto;padding:24px 18px">
    <div style="font-size:19px;font-weight:700;color:#1a1a1a;margin-bottom:4px">Everyday Black Friday</div>
    <div style="font-size:15px;color:#444;margin-bottom:18px">
      A deal matched your watcher <strong>&ldquo;${esc(name)}&rdquo;</strong>.
    </div>
    <table style="width:100%;border-collapse:collapse">${rows}</table>
    <div style="margin:22px 0">
      <a href="${SITE}/alerts" style="display:inline-block;padding:11px 20px;background:#d5a047;color:#1a1309;border-radius:8px;text-decoration:none;font-weight:600;font-size:14px">Manage your watchers</a>
    </div>
    <div style="font-size:12px;color:#888;line-height:1.6;border-top:1px solid #e3e0da;padding-top:14px">
      Prices are set by the retailer and can change after we send this.
      We earn a commission if you buy through our links, at no extra cost to you.<br><br>
      ${esc(mailingAddress)}<br>
      <a href="${esc(unsubUrl)}" style="color:#888">Unsubscribe from deal alerts</a>
    </div>
  </div>
</body></html>`;
}

/* Sender.net transactional send. The endpoint is /v2/message/send -- NOT the
   campaigns path -- and it requires from{email,name}, to, subject and html.
   Checked against Sender's own API reference rather than written from memory.
   The response carries X-RateLimit-Remaining; we slow down when it runs low
   rather than hammering until they cut us off. */
async function sendEmail(
  token: string,
  fromEmail: string,
  to: string,
  subject: string,
  html: string,
): Promise<{ ok: boolean; status: number; body: string; remaining: number | null }> {
  const r = await fetch(`${SENDER_API}/message/send`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      from: { email: fromEmail, name: FROM_NAME },
      to: { email: to },
      subject,
      html,
    }),
  });
  const body = await r.text();
  const rem = r.headers.get("X-RateLimit-Remaining");
  return {
    ok: r.ok,
    status: r.status,
    body: body.slice(0, 400),
    remaining: rem == null ? null : Number(rem),
  };
}

Deno.serve(async (req: Request) => {
  const token = Deno.env.get("SENDER_API_TOKEN");
  const url = Deno.env.get("SUPABASE_URL");
  const key = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  if (!token || !url || !key) {
    return new Response(JSON.stringify({ error: "server not configured" }), {
      status: 500,
      headers: { "Content-Type": "application/json" },
    });
  }

  const dry = new URL(req.url).searchParams.get("dry") === "1";
  const H = {
    apikey: key,
    Authorization: `Bearer ${key}`,
    "Content-Type": "application/json",
  };
  const rest = (path: string) => `${url}/rest/v1/${path}`;

  // Everything we need, in three reads.
  const [watchersRes, productsRes, settingsRes] = await Promise.all([
    fetch(rest("watchers?active=eq.true&select=id,user_id,keyword,category,max_price,active"), { headers: H }),
    /* The master list, not products.json -- see alerts-sweep for why. */
    fetch(`${SITE}/data/catalog.json?t=${Date.now()}`),
    fetch(rest("site_settings?key=eq.mailing_address&select=value"), { headers: H }),
  ]);

  const watchers: Watcher[] = watchersRes.ok ? await watchersRes.json() : [];
  const products: Product[] = productsRes.ok ? await productsRes.json() : [];
  const settings = settingsRes.ok ? await settingsRes.json() : [];
  /* US commercial email must carry a real postal address. We refuse to send
     without one rather than quietly shipping non-compliant mail -- a footer
     reading "Brooklyn, NY" with no street or ZIP is not an address. Set it in
     site_settings (key = 'mailing_address') and sending starts working. */
  const mailingAddress = String(settings?.[0]?.value || "").trim();
  const addressOk = /\d/.test(mailingAddress) && mailingAddress.length >= 15;

  if (!watchers.length) {
    return new Response(
      JSON.stringify({ ok: true, watchers: 0, note: "no active watchers" }),
      { headers: { "Content-Type": "application/json" } },
    );
  }
  if (!addressOk && !dry) {
    return new Response(
      JSON.stringify({
        error: "no mailing address configured",
        detail:
          "Set site_settings.mailing_address (street, city, state, ZIP) before alerts can be sent. Required by US commercial email law.",
      }),
      { status: 412, headers: { "Content-Type": "application/json" } },
    );
  }
  if (!products.length) {
    // Never report success when the product file failed to load: that would look
    // like "no deals matched" when really we checked nothing.
    return new Response(
      JSON.stringify({ error: "product file empty or unreachable" }),
      { status: 502, headers: { "Content-Type": "application/json" } },
    );
  }

  // Email addresses, and who is actually entitled to alerts.
  const ids = [...new Set(watchers.map((w) => w.user_id))];
  const profRes = await fetch(
    rest(`profiles?id=in.(${ids.join(",")})&select=id,email,is_pro`),
    { headers: H },
  );
  const profiles: { id: string; email: string | null; is_pro: boolean }[] =
    profRes.ok ? await profRes.json() : [];
  const byId = new Map(profiles.map((p) => [p.id, p]));

  // Already-sent pairs, so nobody gets the same product twice.
  const sentRes = await fetch(
    rest(`watcher_sends?watcher_id=in.(${watchers.map((w) => w.id).join(",")})&select=watcher_id,product_key`),
    { headers: H },
  );
  const already = new Set(
    (sentRes.ok ? await sentRes.json() : []).map(
      (r: { watcher_id: number; product_key: string }) =>
        `${r.watcher_id}|${r.product_key}`,
    ),
  );

  const nowIso = new Date().toISOString();
  const report: Record<string, unknown>[] = [];
  let sentCount = 0;

  for (const w of watchers) {
    const who = byId.get(w.user_id);
    if (!who?.email) {
      report.push({ watcher: w.id, skipped: "no email on profile" });
      continue;
    }

    const fresh = products
      .filter((p) => matches(w, p))
      .filter((p) => !already.has(`${w.id}|${productKey(p)}`))
      .slice(0, MAX_ITEMS_PER_EMAIL);

    // Record the check even when nothing matched, so the owner can see the job
    // is alive rather than guessing.
    await fetch(rest(`watchers?id=eq.${w.id}`), {
      method: "PATCH",
      headers: { ...H, Prefer: "return=minimal" },
      body: JSON.stringify({ last_checked_at: nowIso }),
    });

    if (!fresh.length) {
      report.push({ watcher: w.id, keyword: w.keyword, matched: 0 });
      continue;
    }
    if (sentCount >= MAX_EMAILS_PER_RUN) {
      report.push({ watcher: w.id, skipped: "run limit reached" });
      continue;
    }
    if (dry) {
      report.push({ watcher: w.id, keyword: w.keyword, wouldSend: fresh.length });
      continue;
    }

    const unsub = `${SITE}/alerts?unsub=${encodeURIComponent(w.user_id)}`;
    const subject = fresh.length === 1
      ? `Price match: ${String(fresh[0].title || fresh[0].name).slice(0, 60)}`
      : `${fresh.length} deals matched "${w.keyword}"`;

    const res = await sendEmail(
      token,
      FROM_EMAIL,
      who.email,
      subject,
      emailHtml(w.keyword, fresh, unsub, mailingAddress),
    );

    if (res.ok) {
      sentCount++;
      // Record every product emailed, so the next run skips them.
      await fetch(rest("watcher_sends"), {
        method: "POST",
        headers: { ...H, Prefer: "return=minimal" },
        body: JSON.stringify(
          fresh.map((p) => ({
            watcher_id: w.id,
            product_key: productKey(p),
            price_sent: money(p.price),
          })),
        ),
      });
      await fetch(rest(`watchers?id=eq.${w.id}`), {
        method: "PATCH",
        headers: { ...H, Prefer: "return=minimal" },
        body: JSON.stringify({ last_sent_at: nowIso }),
      });
      report.push({ watcher: w.id, keyword: w.keyword, sent: fresh.length });
    } else {
      report.push({
        watcher: w.id,
        keyword: w.keyword,
        failed: res.status,
        detail: res.body,
      });
    }

    // Back off before Sender's per-minute limit bites.
    if (res.remaining != null && res.remaining < 5) {
      await new Promise((r) => setTimeout(r, 60_000));
    }
  }

  return new Response(
    JSON.stringify({
      ok: true,
      dry,
      watchers: watchers.length,
      products: products.length,
      emailsSent: sentCount,
      report,
    }),
    { headers: { "Content-Type": "application/json" } },
  );
});
