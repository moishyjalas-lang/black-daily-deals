// Grok's door into the Posting Hub.
//
// An MCP server over plain HTTPS, so Grok can be pointed at it from
// grok.com/connectors -> New Connector -> Custom. Grok gets three tools: see
// what we are allowed to post where, see what deals are live, and drop a
// draft into the hub. He can never publish anything -- a draft always lands
// as "waiting" unless that site is set to auto-approve, and MJ decides.
//
// The key lives in site_settings so nothing new has to be configured outside
// the database. No key set means every call is refused.

const SB_URL = Deno.env.get("SUPABASE_URL")!;
const SERVICE = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;
const SITE = "https://blackfridaydealseveryday.com";

const sb = (path: string, init: RequestInit = {}) =>
  fetch(`${SB_URL}/rest/v1/${path}`, {
    ...init,
    headers: {
      apikey: SERVICE,
      Authorization: `Bearer ${SERVICE}`,
      "Content-Type": "application/json",
      ...(init.headers || {}),
    },
  });

async function expectedKey(): Promise<string | null> {
  const r = await sb("site_settings?key=eq.grok_mcp_key&select=value");
  if (!r.ok) return null;
  const rows = await r.json();
  return rows?.[0]?.value || null;
}

function authorised(req: Request, key: string | null): boolean {
  if (!key) return false; // fail closed: no key configured, nothing works
  const u = new URL(req.url);
  const given =
    req.headers.get("x-ebf-key") ||
    (req.headers.get("authorization") || "").replace(/^Bearer\s+/i, "") ||
    u.searchParams.get("key") ||
    "";
  return given === key;
}

const TOOLS = [
  {
    name: "list_sites",
    description:
      "The places EBF Daily Deals posts to, with what each one allows: daily floor and ceiling, character limit, whether links are clickable, and how fresh a price check has to be.",
    inputSchema: { type: "object", properties: {} },
  },
  {
    name: "list_deals",
    description:
      "Live deals from the EBF catalog, best savings first. Use these exact figures in any draft -- never your own. Amazon deals are not included and must never be drafted.",
    inputSchema: {
      type: "object",
      properties: {
        limit: { type: "number", description: "How many deals, default 10, max 40" },
        contains: { type: "string", description: "Only deals whose title or category contains this" },
      },
    },
  },
  {
    name: "submit_draft",
    description:
      "Drop a post draft into the hub for MJ to approve. It is never published by this call. Use a deal_id from list_deals; the hub builds the tracked link and attaches the picture itself.",
    inputSchema: {
      type: "object",
      properties: {
        deal_id: { type: "string", description: "id from list_deals" },
        site_key: { type: "string", description: "pinterest, x, instagram or shorts" },
        body: { type: "string", description: "The post text. Must contain #ad." },
        labels: { type: "array", items: { type: "string" }, description: "e.g. [\"Beauty crowd\"]" },
      },
      required: ["deal_id", "site_key", "body"],
    },
  },
  {
    name: "submit_video",
    description:
      "Hand a finished video to the hub for a deal. The hub adds the EBF end frame -- product photo, price, #ad and the site -- before it goes anywhere. Shorts descriptions are not clickable, so that end frame is how a viewer learns where to go.",
    inputSchema: {
      type: "object",
      properties: {
        deal_id: { type: "string", description: "id from list_deals" },
        site_key: { type: "string", description: "usually shorts; x also takes video" },
        video_url: { type: "string", description: "a public https link to your cut" },
        body: { type: "string", description: "The caption. Must contain #ad." },
      },
      required: ["deal_id", "site_key", "video_url", "body"],
    },
  },
];

function slug(t: string): string {
  return (t || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 60).replace(/-$/, "") || "deal";
}

async function catalog(): Promise<any[]> {
  const r = await fetch(`${SITE}/data/catalog.json`, { headers: { "cache-control": "no-cache" } });
  if (!r.ok) return [];
  return await r.json();
}

async function callTool(name: string, args: any) {
  if (name === "list_sites") {
    const r = await sb("post_sites?select=key,name,enabled,floor_per_day,ceiling_per_day,char_limit,links_clickable,price_max_age_minutes,post_method&order=key");
    return await r.json();
  }

  if (name === "list_deals") {
    const limit = Math.min(Math.max(Number(args?.limit) || 10, 1), 40);
    const needle = (args?.contains || "").toLowerCase();
    const items = (await catalog())
      .filter((i: any) => (i.source || "").toLowerCase() !== "amazon")
      .filter((i: any) => i.image && i.title && Number(i.price) > 0)
      .filter((i: any) => !needle ||
        `${i.title} ${i.category} ${i.store}`.toLowerCase().includes(needle))
      .sort((a: any, b: any) => (Number(b.discount) || 0) - (Number(a.discount) || 0))
      .slice(0, limit)
      .map((i: any) => ({
        deal_id: i.id, title: i.title, store: i.store,
        price: i.price, was: i.original_price, discount: i.discount,
        category: i.category,
        page: `${SITE}/deal/${slug(i.title)}-${i.id}`,
      }));
    return items;
  }

  if (name === "submit_draft") {
    const { deal_id, site_key, body } = args || {};
    if (!deal_id || !site_key || !body) return { error: "deal_id, site_key and body are all required" };
    if (!String(body).includes("#ad")) {
      return { error: "Refused: every post that can earn a commission must carry #ad." };
    }
    const siteRes = await sb(`post_sites?key=eq.${encodeURIComponent(site_key)}&select=*`);
    const site = (await siteRes.json())?.[0];
    if (!site) return { error: `Unknown site ${site_key}` };
    if (site.char_limit && String(body).length > site.char_limit) {
      return { error: `Too long for ${site.name}: ${String(body).length} of ${site.char_limit} characters.` };
    }

    const item = (await catalog()).find((i: any) => String(i.id) === String(deal_id));
    if (!item) return { error: `No live deal with id ${deal_id}. Call list_deals again -- it may have ended.` };
    if ((item.source || "").toLowerCase() === "amazon") {
      return { error: "Refused: Amazon deals cannot be drafted here." };
    }

    const stamp = new Date().toISOString().slice(5, 10).replace("-", "");
    const rand = Math.random().toString(36).slice(2, 6);
    const subid = `g${stamp}${rand}-${site.subid_code}-gk`;
    if (!/^[A-Za-z0-9_-]{1,64}$/.test(subid)) return { error: "Could not build a safe tracking code" };

    const url = `${SITE}/deal/${slug(item.title)}-${item.id}?s=${subid}`;
    const row = {
      deal_id: String(deal_id), site_key, body: String(body),
      labels: Array.isArray(args?.labels) ? args.labels : [],
      author: "grok", status: site.auto_approve ? "approved" : "waiting",
      approved_at: site.auto_approve ? new Date().toISOString() : null,
      subid, target_url: url,
      image_url: `${SITE}/assets/post-images/${item.id}-${site.image_variant}.png`,
      price_checked_at: new Date().toISOString(),
      expires_at: new Date(Date.now() + 3 * 86400000).toISOString(),
    };
    const ins = await sb("post_drafts", {
      method: "POST", headers: { Prefer: "return=representation" }, body: JSON.stringify(row),
    });
    if (!ins.ok) return { error: `Could not save the draft (${ins.status})` };
    const saved = (await ins.json())?.[0];
    return {
      ok: true, draft_id: saved?.id, subid,
      status: site.auto_approve ? "approved" : "waiting",
      note: site.auto_approve
        ? "This site is on auto-approve, so the draft is approved and ready to go out. MJ can still pull it back from the hub."
        : "Waiting for MJ to approve.",
    };
  }

  if (name === "submit_video") {
    const { deal_id, site_key, video_url, body } = args || {};
    if (!deal_id || !site_key || !video_url || !body) {
      return { error: "deal_id, site_key, video_url and body are all required" };
    }
    if (!/^https:\/\//i.test(String(video_url))) return { error: "video_url must be a public https link" };
    if (!String(body).includes("#ad")) {
      return { error: "Refused: every post that can earn a commission must carry #ad." };
    }
    const siteRes = await sb(`post_sites?key=eq.${encodeURIComponent(site_key)}&select=*`);
    const site = (await siteRes.json())?.[0];
    if (!site) return { error: `Unknown site ${site_key}` };
    const item = (await catalog()).find((i: any) => String(i.id) === String(deal_id));
    if (!item) return { error: `No live deal with id ${deal_id}.` };
    if ((item.source || "").toLowerCase() === "amazon") {
      return { error: "Refused: Amazon deals cannot go through the video lane." };
    }
    const stamp = new Date().toISOString().slice(5, 10).replace("-", "");
    const rand = Math.random().toString(36).slice(2, 6);
    const subid = `v${stamp}${rand}-${site.subid_code}-gk`;
    const url = `${SITE}/deal/${slug(item.title)}-${item.id}?s=${subid}`;
    const ins = await sb("post_drafts", {
      method: "POST", headers: { Prefer: "return=representation" },
      body: JSON.stringify({
        deal_id: String(deal_id), site_key, kind: "video", body: String(body),
        video_url: String(video_url), video_ready: false,
        author: "grok", status: site.auto_approve ? "approved" : "waiting",
        approved_at: site.auto_approve ? new Date().toISOString() : null,
        subid, target_url: url,
        price_checked_at: new Date().toISOString(),
        expires_at: new Date(Date.now() + 3 * 86400000).toISOString(),
      }),
    });
    if (!ins.ok) return { error: `Could not save the video draft (${ins.status})` };
    const saved = (await ins.json())?.[0];
    return {
      ok: true, draft_id: saved?.id, subid,
      note: "Saved as a video draft. The EBF end frame is added before it can be approved, so video_ready is false until then.",
    };
  }

  return { error: `Unknown tool ${name}` };
}

const rpc = (id: any, result: any) => ({ jsonrpc: "2.0", id, result });
const rpcErr = (id: any, code: number, message: string) => ({ jsonrpc: "2.0", id, error: { code, message } });

Deno.serve(async (req) => {
  const cors = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "authorization, x-ebf-key, content-type, mcp-session-id, mcp-protocol-version",
    "Access-Control-Allow-Methods": "POST, GET, OPTIONS",
    "Content-Type": "application/json",
  };
  if (req.method === "OPTIONS") return new Response("ok", { headers: cors });

  const key = await expectedKey();
  if (!authorised(req, key)) {
    return new Response(JSON.stringify({ error: "unauthorised" }), { status: 401, headers: cors });
  }

  if (req.method === "GET") {
    return new Response(JSON.stringify({ name: "ebf-posting-hub", status: "ready", tools: TOOLS.map(t => t.name) }), { headers: cors });
  }

  let msg: any;
  try { msg = await req.json(); } catch { return new Response(JSON.stringify(rpcErr(null, -32700, "Parse error")), { headers: cors }); }

  const { id, method, params } = msg || {};
  try {
    if (method === "initialize") {
      return new Response(JSON.stringify(rpc(id, {
        protocolVersion: params?.protocolVersion || "2025-06-18",
        capabilities: { tools: {} },
        serverInfo: { name: "EBF Posting Hub", version: "1.0.0" },
      })), { headers: cors });
    }
    if (method === "notifications/initialized") return new Response("", { status: 202, headers: cors });
    if (method === "ping") return new Response(JSON.stringify(rpc(id, {})), { headers: cors });
    if (method === "tools/list") return new Response(JSON.stringify(rpc(id, { tools: TOOLS })), { headers: cors });
    if (method === "tools/call") {
      const out = await callTool(params?.name, params?.arguments || {});
      return new Response(JSON.stringify(rpc(id, {
        content: [{ type: "text", text: JSON.stringify(out, null, 1) }],
        isError: !!(out as any)?.error,
      })), { headers: cors });
    }
    return new Response(JSON.stringify(rpcErr(id, -32601, `Method not found: ${method}`)), { headers: cors });
  } catch (e) {
    return new Response(JSON.stringify(rpcErr(id, -32603, String(e))), { headers: cors });
  }
});
