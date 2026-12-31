import {scannerDoor} from "./scanner.ts";
/* The one door GitHub jobs use to write into the database.
 *
 * Until 31 Dec 2026 GitHub jobs had no database credentials, so discovery,
 * the feed refresh and the coupon job could only commit data files, and every
 * data change reached the site as a commit and a rebuild. That is the root of
 * "pages go stale between rebuilds".
 *
 * No secret is stored for this, anywhere. Each GitHub Actions run can ask
 * GitHub for a short-lived identity token (OIDC) that GitHub signs. This
 * function checks that signature against GitHub's published keys and accepts
 * the write only if the token says:
 *   - issued by GitHub Actions, for audience "ebf-ingest"
 *   - repository moishyjalas-lang/black-daily-deals
 *   - branch main (a fork or a pull request cannot write)
 *   - not expired
 *
 * Then it writes only what each operation allows -- a fixed list of columns
 * per table -- and refuses the rest:
 *   catalog_items   what a product is and which shelf it belongs on
 *   live_prices     FEED stores only. Amazon prices come from the price
 *                   engine and nothing else (24-hour rule, one budget).
 *   deal_coupons    network coupons. Amazon clip coupons are refused until
 *                   MJ decides how they may be sourced: the only reader today
 *                   downloads Amazon product pages, against the no-scraping rule.
 *
 * Every call, accepted or refused, is logged in ops.ingest_log.
 */

const REPO = "moishyjalas-lang/black-daily-deals";
const AUDIENCE = "ebf-ingest";
const ISSUER = "https://token.actions.githubusercontent.com";
const MAX_ROWS = 5000;

const OPS: Record<string, { table: string; key: string; cols: string[] }> = {
  "catalog_items.upsert": {
    table: "catalog_items", key: "store,external_id",
    cols: ["store", "external_id", "category", "subcategory", "product_type", "shelves", "tags", "source", "last_seen"],
  },
  "live_prices.upsert": {
    table: "live_prices", key: "store,external_id",
    cols: ["store", "external_id", "price", "original_price", "discount", "currency", "in_stock",
           "availability", "image_url", "title", "affiliate_url", "fetched_at", "expires_at", "status"],
  },
  "deal_coupons.upsert": {
    table: "deal_coupons", key: "store,external_id,kind",
    cols: ["store", "external_id", "kind", "value", "code", "label", "source", "confirmed_at", "expires_at"],
  },
};

type Jwk = { kid: string; kty: string; n: string; e: string; alg?: string };
let jwksCache: { at: number; keys: Jwk[] } | null = null;

function b64url(s: string) {
  const pad = "=".repeat((4 - (s.length % 4)) % 4);
  const bin = atob((s + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(bin, (c) => c.charCodeAt(0));
}

async function githubKeys(force = false): Promise<Jwk[]> {
  if (!force && jwksCache && Date.now() - jwksCache.at < 3600_000) return jwksCache.keys;
  const conf = await (await fetch(`${ISSUER}/.well-known/openid-configuration`)).json();
  const jwks = await (await fetch(conf.jwks_uri)).json();
  jwksCache = { at: Date.now(), keys: jwks.keys };
  return jwks.keys;
}

/* Returns the verified claims, or throws with the reason. */
async function verify(token: string): Promise<Record<string, unknown>> {
  const parts = token.split(".");
  if (parts.length !== 3) throw new Error("not a JWT");
  const header = JSON.parse(new TextDecoder().decode(b64url(parts[0])));
  if (header.alg !== "RS256") throw new Error("unexpected alg " + header.alg);
  let key = (await githubKeys()).find((k) => k.kid === header.kid);
  if (!key) key = (await githubKeys(true)).find((k) => k.kid === header.kid);   // key rotation
  if (!key) throw new Error("unknown signing key");
  const pub = await crypto.subtle.importKey("jwk", { kty: key.kty, n: key.n, e: key.e, alg: "RS256", ext: true },
    { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]);
  const ok = await crypto.subtle.verify("RSASSA-PKCS1-v1_5", pub, b64url(parts[2]),
    new TextEncoder().encode(parts[0] + "." + parts[1]));
  if (!ok) throw new Error("bad signature");
  const c = JSON.parse(new TextDecoder().decode(b64url(parts[1])));
  const now = Math.floor(Date.now() / 1000);
  if (c.iss !== ISSUER) throw new Error("wrong issuer");
  const aud = Array.isArray(c.aud) ? c.aud : [c.aud];
  if (!aud.includes(AUDIENCE)) throw new Error("wrong audience");
  if (typeof c.exp !== "number" || c.exp < now) throw new Error("expired");
  if (typeof c.nbf === "number" && c.nbf > now + 60) throw new Error("not yet valid");
  if (c.repository !== REPO) throw new Error("wrong repository " + c.repository);
  if (c.ref !== "refs/heads/main") throw new Error("only main may write, got " + c.ref);
  if (c.event_name === "pull_request" || c.event_name === "pull_request_target") throw new Error("pull requests may not write");
  return c;
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

Deno.serve(async (req) => {
  const url = Deno.env.get("SUPABASE_URL")!;
  const key = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;
  const H = { apikey: key, Authorization: `Bearer ${key}`, "Content-Type": "application/json" };
  const record = (p: Record<string, unknown>) => fetch(`${url}/rest/v1/rpc/ingest_record`,
    { method: "POST", headers: H, body: JSON.stringify({ p }) }).catch(() => {});

  if (req.method !== "POST") return json({ ok: false, error: "POST only" }, 405);
  let body: { op?: string; rows?: Record<string, unknown>[] };
  try { body = await req.json(); } catch { return json({ ok: false, error: "body is not JSON" }, 400); }
  const op = String(body.op || "");

  let claims: Record<string, unknown>;
  try {
    claims = await verify(String(req.headers.get("x-github-oidc") || ""));
  } catch (e) {
    await record({ op: op || "?", refused: "identity: " + String((e as Error).message) });
    return json({ ok: false, error: "identity refused: " + (e as Error).message }, 401);
  }
  const who = { workflow: String(claims.workflow || ""), run_id: String(claims.run_id || ""), sha: String(claims.sha || "") };

  /* THE SHARED AMAZON BUDGET, 31 Dec. A GitHub job asks here before it
     calls Amazon, and gives back what it did not use. One budget for the
     whole account (ops.amazon_take): the jobs share a capped part of it and
     the price engine has the rest. Not table writes, so they are not in OPS;
     they still need the signed identity above and are logged like the rest. */
  if (op === "amazon.take" || op === "amazon.note") {
    const b = body as { source?: string; want?: number; unused?: number; throttled?: number };
    const source = String(b.source || "");
    if (!/^[a-z0-9][a-z0-9-]{1,40}$/.test(source) || source === "price-engine") {
      await record({ op, refused: "bad source", ...who });
      return json({ ok: false, error: "source must be a job name (not price-engine)" }, 400);
    }
    const rpcName = op === "amazon.take" ? "amazon_take" : "amazon_note";
    const args = op === "amazon.take"
      ? { p_source: source, p_want: Math.max(0, Math.min(500, Number(b.want) || 0)) }
      : { p_source: source, p_unused: Math.max(0, Number(b.unused) || 0), p_throttled: Math.max(0, Number(b.throttled) || 0) };
    const r = await fetch(`${url}/rest/v1/rpc/${rpcName}`, { method: "POST", headers: H, body: JSON.stringify(args) });
    if (!r.ok) {
      await record({ op, refused: "budget " + r.status, ...who });
      return json({ ok: false, error: "budget unavailable" }, 502);
    }
    const granted = op === "amazon.take" ? Number(await r.json()) || 0 : 0;
    await record({ op, rows_in: op === "amazon.take" ? args.p_want : 0, rows_written: granted, ...who });
    return json({ ok: true, granted });
  }

  /* EBF scanner v7.3 */
  if (op === "coupons.scanner" || op === "coupons.scanner_report")
    return await scannerDoor(op, body as Record<string,unknown>, claims, url, H, record);

  const spec = OPS[op];
  const rows = Array.isArray(body.rows) ? body.rows : null;
  const refuse = async (why: string, status = 400) => {
    await record({ op, rows_in: rows?.length ?? 0, refused: why, ...who });
    return json({ ok: false, error: why }, status);
  };
  if (!spec) return refuse("unknown op " + op);
  if (!rows) return refuse("rows must be a list");
  if (rows.length > MAX_ROWS) return refuse(`at most ${MAX_ROWS} rows per call`);
  if (!rows.length) { await record({ op, rows_in: 0, ...who }); return json({ ok: true, written: 0 }); }

  /* every row gets exactly the allowed columns it supplied, and all rows the
     same keys (PostgREST requires that of a bulk upsert) */
  const present = spec.cols.filter((c) => rows.some((r) => r[c] !== undefined));
  for (const k of spec.key.split(",")) if (!present.includes(k)) return refuse("missing key column " + k);
  const extra = [...new Set(rows.flatMap((r) => Object.keys(r)))].filter((c) => !spec.cols.includes(c));
  if (extra.length) return refuse("columns not allowed for " + op + ": " + extra.join(", "));
  if (op !== "catalog_items.upsert" && rows.some((r) => String(r.store) === "Amazon")) {
    return refuse(op === "live_prices.upsert"
      ? "Amazon prices come from the price engine only"
      : "Amazon coupons are not accepted until their source is decided", 403);
  }
  const clean = rows.map((r) => Object.fromEntries(present.map((c) => [c, r[c] === undefined ? null : r[c]])));

  let written = 0;
  for (let i = 0; i < clean.length; i += 1000) {
    const r = await fetch(`${url}/rest/v1/${spec.table}?on_conflict=${spec.key}`, {
      method: "POST",
      headers: { ...H, Prefer: "resolution=merge-duplicates,return=minimal" },
      body: JSON.stringify(clean.slice(i, i + 1000)),
    });
    if (!r.ok) {
      const detail = (await r.text()).slice(0, 300);
      await record({ op, rows_in: rows.length, rows_written: written, refused: "database: " + detail, ...who });
      return json({ ok: false, error: "database refused", detail, written }, 502);
    }
    written += Math.min(1000, clean.length - i);
  }
  await record({ op, rows_in: rows.length, rows_written: written, ...who });
  return json({ ok: true, written });
});
