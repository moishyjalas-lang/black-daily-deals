import {freshScannerDeal,refreshWatcherPicks} from "./fresh-scanner.ts";
/* EBF scanner v7.3 */
import "jsr:@supabase/functions-js/edge-runtime.d.ts";

/* Deal-watcher alert EMAILS -- the deliverer.
 *
 * 30 Dec 2026. This function was built on 27 Nov, fully working (Brevo,
 * the authenticated em.blackfridaydealseveryday.com domain, CAN-SPAM
 * address, unsubscribe, rate limits) and then never put on a schedule.
 * Nothing ever called it. Meanwhile alerts-sweep claimed matches as
 * 'pending' for watchers whose push failed and for every daily and weekly
 * watcher, "for a digest that is still to build". Watcher #10 (weekly) and
 * #8 (dead push subscription) were left waiting.
 *
 * So the two jobs now split cleanly:
 *   alerts-sweep    finds matches (from deals_live), pushes instant ones,
 *                   and claims everything else as 'pending'
 *   watcher-alerts  delivers 'pending' claims by email, on each watcher's
 *                   own cadence
 *
 * Rules every send follows:
 *   - instant watchers: emailed on the next run after a push could not reach
 *     them; daily: at most once in 20 hours; weekly: at most once in 6.5 days
 *   - nothing between Friday noon and Saturday 8pm Eastern (Shabbos). The
 *     window is wider than the real one on purpose, as in deal-digest.
 *   - every item is re-read from deals_live at send time. A deal that has
 *     ended, gone out of stock or lost its discount since it was claimed is
 *     marked 'expired' and NOT emailed: an old price in an inbox is a claim
 *     we can no longer stand behind.
 *   - links go to OUR pages, never an affiliate link inside the email --
 *     Amazon's Associates terms restrict affiliate links in email. A feed
 *     item links to its deal page, an Amazon item to the shelf it sits on.
 *   - at most 6 items an email, 40 emails a run and 80 a day: Brevo's free
 *     plan is 300 a day shared with the digests (see MAX_ALERT_EMAILS_PER_DAY).
 *   - every run writes a row to alert_email_runs, even when it sent nothing.
 */

const BREVO_API = "https://api.brevo.com/v3";
const SITE = "https://www.blackfridaydealseveryday.com";
const FROM_NAME = "Everyday Black Friday";
// hello@ is the only address with a live mailbox behind it.
const FROM_EMAIL = "hello@blackfridaydealseveryday.com";

const MAX_ITEMS_PER_EMAIL = 6;
// Brevo free plan: 300 a day, shared with the daily and weekly digests,
// which cap themselves at 220. Alerts get the other 80 -- counted across
// every run of the day (Eastern), not per run, because this runs on a timer.
const MAX_EMAILS_PER_RUN = 40;
const MAX_ALERT_EMAILS_PER_DAY = 80;

const CADENCE_HOURS: Record<string, number> = { instant: 0, daily: 20, weekly: 156 };

type Pending = { id: number; watcher_id: number; product_key: string; price_sent: number | null };
type Watcher = { id: number; user_id: string; keyword: string; frequency: string;
                 last_sent_at: string | null; active: boolean; max_price?: number | null };
type Deal = { coupon_label?: string | null; store: string; external_id: string; title: string; image_url: string | null;
              affiliate_url: string; price: number; original_price: number; pct_off: number;
              category: string | null; subcategory: string | null; saving_basis_type: string | null;
              shelves?: string[] | null };

function esc(v: unknown) {
  return String(v ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
}
function usd(n: number) {
  return "$" + Number(n).toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}
function slug(t: string, limit = 60) {
  const s = String(t || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  return s.slice(0, limit).replace(/-+$/, "") || "deal";
}

/* Our own page for a product -- never an affiliate link in an email. */
function pageFor(d: Deal) {
  if (d.store !== "Amazon") {
    return `${SITE}/deal/${slug(d.title)}-${encodeURIComponent(d.external_id)}`;
  }
  /* The shelf WE filed it on (catalog_items.shelves), 31 Dec. Amazon's own
     subcategory sent an HP laptop to "Backup & File Management". */
  if (d.shelves && d.shelves.length) return `${SITE}/deals/${d.shelves[0]}/`;
  if (d.category && d.subcategory) {
    return `${SITE}/deals/${encodeURIComponent(d.category)}/${slug(d.subcategory, 80)}/`;
  }
  return d.category ? `${SITE}/deals/${encodeURIComponent(d.category)}/` : `${SITE}/`;
}

function etParts(d = new Date()) {
  const f = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York", weekday: "short", hour: "2-digit", hour12: false,
  });
  const o: Record<string, string> = {};
  for (const p of f.formatToParts(d)) o[p.type] = p.value;
  return { weekday: o.weekday, hour: Number(o.hour) };
}
function inShabbosWindow(t = etParts()) {
  if (t.weekday === "Fri" && t.hour >= 12) return true;
  if (t.weekday === "Sat" && t.hour < 20) return true;
  return false;
}

function emailHtml(keyword: string, items: Deal[], unsubUrl: string, mailingAddress: string) {
  const rows = items.map((d) => {
    const was = Number(d.original_price), now = Number(d.price);
    const basis = d.store === "Amazon" && (d.saving_basis_type || "").toUpperCase() === "WAS_PRICE"
      ? "typical price" : "list price";
    return `
      <tr><td style="padding:14px 0;border-bottom:1px solid #eee">
        <table width="100%" style="border-collapse:collapse"><tr>
          ${d.image_url ? `<td width="88" valign="top" style="padding-right:12px"><a href="${esc(pageFor(d))}"><img src="${esc(d.image_url)}" width="80" alt="" style="display:block;width:80px;height:auto;border-radius:6px"></a></td>` : ""}
          <td valign="top">
            <a href="${esc(pageFor(d))}" style="color:#1a1a1a;text-decoration:none;font-weight:600;font-size:15px">${esc(d.title)}</a>
            <div style="margin-top:5px;font-size:14px;color:#444">
              <strong>${usd(now)}</strong>
              <s style="color:#888">${usd(was)}</s>
              <span style="color:#1a7f37;font-weight:600">&nbsp;${d.pct_off}% off</span>
              <span style="color:#888"> &middot; ${esc(d.store)} ${basis}</span>
              ${d.coupon_label ? "<div>"+esc(d.coupon_label)+"</div>" : ""}
            </div>
          </td>
        </tr></table>
      </td></tr>`;
  }).join("");

  return `<!DOCTYPE html>
<html><body style="margin:0;background:#f6f5f3;font-family:-apple-system,Segoe UI,Roboto,sans-serif">
  <div style="max-width:560px;margin:0 auto;padding:24px 18px">
    <div style="font-size:19px;font-weight:700;color:#1a1a1a;margin-bottom:4px">Everyday Black Friday</div>
    <div style="font-size:15px;color:#444;margin-bottom:12px">
      ${items.length === 1 ? "A deal matched" : `${items.length} deals matched`} your watcher <strong>&ldquo;${esc(keyword)}&rdquo;</strong>.
    </div>
    <div style="font-size:12.5px;color:#6a6a6a;background:#efece6;border-radius:7px;padding:9px 12px;margin-bottom:8px;line-height:1.5">
      We earn a commission when you buy through our links. It never changes the price you pay.
    </div>
    <table style="width:100%;border-collapse:collapse">${rows}</table>
    <div style="margin:22px 0">
      <a href="${SITE}/alerts" style="display:inline-block;padding:11px 20px;background:#d5a047;color:#1a1309;border-radius:8px;text-decoration:none;font-weight:600;font-size:14px">Manage your watchers</a>
    </div>
    <div style="font-size:12px;color:#888;line-height:1.6;border-top:1px solid #e3e0da;padding-top:14px">
      Prices are the retailer's, checked when this was sent, and can change at any time.<br><br>
      ${esc(mailingAddress)}<br>
      <a href="${esc(unsubUrl)}" style="color:#888">Unsubscribe from deal alerts</a>
    </div>
  </div>
</body></html>`;
}

async function sendEmail(apiKey: string, to: string, subject: string, html: string, unsubUrl: string) {
  const r = await fetch(`${BREVO_API}/smtp/email`, {
    method: "POST",
    headers: { "api-key": apiKey, accept: "application/json", "content-type": "application/json" },
    body: JSON.stringify({
      sender: { email: FROM_EMAIL, name: FROM_NAME },
      to: [{ email: to }],
      subject,
      htmlContent: html,
      headers: { "List-Unsubscribe": `<${unsubUrl}>` },
    }),
  });
  const body = await r.text();
  const rem = r.headers.get("x-sib-ratelimit-remaining");
  return { ok: r.ok, status: r.status, body: body.slice(0, 300), remaining: rem == null ? null : Number(rem) };
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

Deno.serve(async (req: Request) => {
  const token = Deno.env.get("BREVO_API_KEY");
  const url = Deno.env.get("SUPABASE_URL");
  const key = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  if (!token || !url || !key) return json({ error: "server not configured" }, 500);

  const q = new URL(req.url).searchParams;
  const dry = q.get("dry") === "1";
  const H = { apikey: key, Authorization: `Bearer ${key}`, "Content-Type": "application/json" };
  const rest = (p: string) => `${url}/rest/v1/${p}`;

  const log = { due_watchers: 0, emails_sent: 0, items_sent: 0, expired: 0, failed: 0 };
  async function record(note: string) {
    if (dry) return;
    await fetch(rest("alert_email_runs"), {
      method: "POST", headers: { ...H, Prefer: "return=minimal" },
      body: JSON.stringify({ ...log, note: note.slice(0, 400), finished_at: new Date().toISOString() }),
    });
  }

  try {
    if (inShabbosWindow() && !dry) {
      await record("Shabbos pause: nothing is sent between Friday noon and Saturday 8pm Eastern");
      return json({ ok: true, note: "Shabbos pause", ...log });
    }

    const [pendRes, setRes] = await Promise.all([
      fetch(rest("watcher_sends?status=eq.pending&select=id,watcher_id,product_key,price_sent&order=id.asc&limit=2000"), { headers: H }),
      fetch(rest("site_settings?key=eq.mailing_address&select=value"), { headers: H }),
    ]);
    const pending: Pending[] = pendRes.ok ? await pendRes.json() : [];
    const mailingAddress = String((setRes.ok ? await setRes.json() : [])?.[0]?.value || "").trim();
    if (!(/\d/.test(mailingAddress) && mailingAddress.length >= 15) && !dry) {
      await record("no mailing address configured -- refusing to send (US commercial email law)");
      return json({ error: "no mailing address configured" }, 412);
    }
    if (!pending.length) {
      await record("nothing pending");
      return json({ ok: true, note: "nothing pending", ...log });
    }

    const wids = [...new Set(pending.map((p) => p.watcher_id))];
    const watchers: Watcher[] = await (await fetch(
      rest(`watchers?id=in.(${wids.join(",")})&select=id,user_id,keyword,frequency,last_sent_at,active,max_price`),
      { headers: H })).json();
    const byW = new Map(watchers.map((w) => [w.id, w]));

    // which watchers are due on their own cadence
    const now = Date.now();
    const dueW = watchers.filter((w) => {
      if (!w.active) return false;
      const gapH = CADENCE_HOURS[w.frequency] ?? 0;
      if (!w.last_sent_at) return true;
      return (now - new Date(w.last_sent_at).getTime()) / 3600_000 >= gapH;
    });
    log.due_watchers = dueW.length;
    if (!dueW.length) {
      await record(`${pending.length} pending, none due on their cadence yet`);
      return json({ ok: true, note: "none due yet", pending: pending.length, ...log });
    }

    const users = [...new Set(dueW.map((w) => w.user_id))];
    const profiles: { id: string; email: string | null }[] = await (await fetch(
      rest(`profiles?id=in.(${users.join(",")})&select=id,email`), { headers: H })).json();
    const emailOf = new Map(profiles.map((p) => [p.id, p.email]));

    // re-read every claimed product from the live view, now
    const keys = [...new Set(pending.filter((p) => dueW.some((w) => w.id === p.watcher_id))
                                 .map((p) => p.product_key))];
    const live = new Map<string, Deal>();
    for (let i = 0; i < keys.length; i += 150) {
      const chunk = keys.slice(i, i + 150).map((k) => `"${k.replace(/"/g, "")}"`).join(",");
      const r = await fetch(rest(
        `deals_live?external_id=in.(${chunk})&select=store,external_id,title,image_url,affiliate_url,` +
        `price,original_price,pct_off,category,subcategory,shelves,saving_basis_type,coupon_label`), { headers: H });
      for (const d of (r.ok ? await r.json() : []) as Deal[]) live.set(d.external_id, d);
    }

    // today's alert emails so far, across all runs (midnight Eastern)
    const etDay = new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" }).format(new Date());
    const off = (new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", timeZoneName: "longOffset" })
      .formatToParts(new Date()).find((x) => x.type === "timeZoneName")?.value || "GMT-05:00").replace("GMT", "");
    const dayStart = new Date(`${etDay}T00:00:00${off}`).toISOString();
    const todayRuns: { emails_sent: number }[] = await (await fetch(
      rest(`alert_email_runs?started_at=gte.${dayStart}&select=emails_sent`), { headers: H })).json();
    const sentToday = todayRuns.reduce((a, r) => a + (r.emails_sent || 0), 0);
    const room = Math.max(0, Math.min(MAX_EMAILS_PER_RUN, MAX_ALERT_EMAILS_PER_DAY - sentToday));

    const report: Record<string, unknown>[] = [];
    for (const w of dueW) {
      if (log.emails_sent >= room) {
        report.push({ watcher: w.id, skipped: room === 0 ? "daily email budget used" : "run limit" }); continue;
      }
      const to = emailOf.get(w.user_id);
      const mine = pending.filter((p) => p.watcher_id === w.id);
      const stillGood = mine.filter((p) => live.has(p.product_key));
      const gone = mine.filter((p) => !live.has(p.product_key));

      // a deal that ended since it was claimed is retired, not emailed
      if (gone.length && !dry) {
        await fetch(rest(`watcher_sends?id=in.(${gone.map((g) => g.id).join(",")})`), {
          method: "PATCH", headers: { ...H, Prefer: "return=minimal" },
          body: JSON.stringify({ status: "expired" }),
        });
      }
      log.expired += gone.length;

      if (!to) { report.push({ watcher: w.id, skipped: "no email on profile" }); continue; }
      if (!stillGood.length) { report.push({ watcher: w.id, sent: 0, expired: gone.length }); continue; }

      let picks = stillGood
        .map((p) => ({ p, d: live.get(p.product_key)! }))
        .sort((a, b) => (Number(b.d.original_price) - Number(b.d.price)) - (Number(a.d.original_price) - Number(a.d.price)))
        .slice(0, MAX_ITEMS_PER_EMAIL);
      const checked=await refreshWatcherPicks(picks,(p)=>fetch(rest(p),{headers:H}),w.max_price);
      if(!dry && checked.expired.length) await fetch(rest("watcher_sends?id=in.("+checked.expired.join(",")+")"),{method:"PATCH",headers:H,body:JSON.stringify({status:"expired"})});
      picks=checked.picks;
      if(!picks.length) continue;
      const items = picks.map((x) => x.d);
      const subject = items.length === 1
        ? `${items[0].pct_off}% off: ${String(items[0].title).slice(0, 60)}`
        : `${items.length} deals matched "${w.keyword}"`;
      const unsub = `${SITE}/alerts?unsub=${encodeURIComponent(w.user_id)}`;

      if (dry) {
        report.push({ watcher: w.id, wouldSend: items.length, to: String(to).replace(/^(.{3}).*@/, "$1***@"),
                      subject, links: items.map(pageFor) });
        continue;
      }

      const res = await sendEmail(token, to, subject, emailHtml(w.keyword, items, unsub, mailingAddress), unsub);
      if (res.ok) {
        log.emails_sent++; log.items_sent += items.length;
        const ids = picks.map((x) => x.p.id).join(",");
        const at = new Date().toISOString();
        await fetch(rest(`watcher_sends?id=in.(${ids})`), {
          method: "PATCH", headers: { ...H, Prefer: "return=minimal" },
          body: JSON.stringify({ status: "sent", delivered_at: at }),
        });
        await fetch(rest(`watchers?id=eq.${w.id}`), {
          method: "PATCH", headers: { ...H, Prefer: "return=minimal" },
          body: JSON.stringify({ last_sent_at: at }),
        });
        report.push({ watcher: w.id, sent: items.length });
      } else {
        log.failed++;
        report.push({ watcher: w.id, failed: res.status, detail: res.body });
      }
      if (res.status === 429 || (res.remaining != null && res.remaining < 5)) {
        await new Promise((r) => setTimeout(r, 60_000));
      }
    }

    await record(`${pending.length} pending; budget ${sentToday}/${MAX_ALERT_EMAILS_PER_DAY} used before run; ${log.emails_sent} email(s), ${log.items_sent} item(s), ` +
                 `${log.expired} expired, ${log.failed} failed`);
    return json({ ok: true, dry, pending: pending.length, ...log, report });
  } catch (e) {
    log.failed++;
    await record(`error: ${e instanceof Error ? e.message : String(e)}`);
    return json({ ok: false, error: String(e), ...log }, 500);
  }
});
