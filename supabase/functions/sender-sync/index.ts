import "jsr:@supabase/functions-js/edge-runtime.d.ts";

// Sender.net list IDs for Everyday Black Friday.
// Weekly = free members. Daily = $8 Everyday Plus members.
const GROUP_WEEKLY = "dL2yLj";
const GROUP_DAILY = "aM2zMR";

const ALLOWED_ORIGINS = [
  "https://blackfridaydealseveryday.com",
  "https://www.blackfridaydealseveryday.com",
];

const SENDER_API = "https://api.sender.net/v2";

function corsHeaders(origin: string | null) {
  const allow = origin && ALLOWED_ORIGINS.includes(origin)
    ? origin
    : ALLOWED_ORIGINS[0];
  return {
    "Access-Control-Allow-Origin": allow,
    "Access-Control-Allow-Headers": "content-type",
    "Access-Control-Allow-Methods": "POST, OPTIONS",
    "Content-Type": "application/json",
  };
}

function validEmail(v: unknown): v is string {
  return typeof v === "string" &&
    v.length <= 254 &&
    /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(v);
}

function senderHeaders(token: string) {
  return {
    Authorization: `Bearer ${token}`,
    Accept: "application/json",
    "Content-Type": "application/json",
  };
}

// Adds an address to a Sender.net group. Creates the subscriber if they are
// new; if the create is rejected because they already exist, falls back to
// adding the existing subscriber to the group.
async function addToGroup(token: string, email: string, group: string) {
  const h = senderHeaders(token);

  const create = await fetch(`${SENDER_API}/subscribers`, {
    method: "POST",
    headers: h,
    body: JSON.stringify({
      email,
      groups: [group],
      trigger_automation: true,
    }),
  });

  if (create.ok) return { ok: true, path: "created" };
  const createBody = (await create.text()).slice(0, 500);

  const join = await fetch(`${SENDER_API}/subscribers/groups/${group}`, {
    method: "POST",
    headers: h,
    body: JSON.stringify({ subscribers: [email] }),
  });

  if (join.ok) {
    const joinBody = await join.json().catch(() => null);
    const added = joinBody?.message?.subscribers_added_to_group ?? [];
    const missing = joinBody?.message?.non_existing_subscribers ?? [];
    if (missing.length && !added.length) {
      return {
        ok: false,
        path: "join",
        error: `create ${create.status}: ${createBody}; join reported address not found`,
      };
    }
    return { ok: true, path: "joined" };
  }

  const joinBody = (await join.text()).slice(0, 500);
  return {
    ok: false,
    path: "failed",
    error: `create ${create.status}: ${createBody}; join ${join.status}: ${joinBody}`,
  };
}

Deno.serve(async (req: Request) => {
  const origin = req.headers.get("origin");
  const H = corsHeaders(origin);

  if (req.method === "OPTIONS") {
    return new Response(null, { status: 204, headers: H });
  }
  if (req.method !== "POST") {
    return new Response(JSON.stringify({ error: "method not allowed" }), {
      status: 405,
      headers: H,
    });
  }

  const token = Deno.env.get("SENDER_API_TOKEN");
  const supabaseUrl = Deno.env.get("SUPABASE_URL");
  const serviceKey = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  if (!token || !supabaseUrl || !serviceKey) {
    return new Response(JSON.stringify({ error: "server not configured" }), {
      status: 500,
      headers: H,
    });
  }

  let payload: Record<string, unknown>;
  try {
    payload = await req.json();
  } catch {
    return new Response(JSON.stringify({ error: "bad request" }), {
      status: 400,
      headers: H,
    });
  }

  const email = typeof payload.email === "string"
    ? payload.email.trim().toLowerCase()
    : "";
  if (!validEmail(email)) {
    return new Response(JSON.stringify({ error: "invalid email" }), {
      status: 400,
      headers: H,
    });
  }

  const source = typeof payload.source === "string"
    ? payload.source.slice(0, 80)
    : "homepage";
  const consent = typeof payload.consent_source === "string"
    ? payload.consent_source.slice(0, 200)
    : "homepage newsletter form";

  // Everyone who signs up on the site starts on the free weekly list.
  // Moving to the daily list happens when a membership is paid for.
  const group = GROUP_WEEKLY;

  const sender = await addToGroup(token, email, group);

  const syncedAt = sender.ok ? new Date().toISOString() : null;
  const syncErr = sender.ok ? null : (sender.error ?? "unknown").slice(0, 500);

  const restHeaders = {
    apikey: serviceKey,
    Authorization: `Bearer ${serviceKey}`,
    "Content-Type": "application/json",
  };

  // Insert as a new subscriber. If the address is already on the list, leave
  // the original consent record (source, consent_source, subscribed_at)
  // untouched and only update the Sender.net sync result.
  let db = await fetch(`${supabaseUrl}/rest/v1/newsletter_subscribers`, {
    method: "POST",
    headers: { ...restHeaders, Prefer: "return=minimal" },
    body: JSON.stringify({
      email,
      source,
      consent_source: consent,
      plan: "free",
      status: "subscribed",
      sender_synced_at: syncedAt,
      sender_error: syncErr,
    }),
  });

  let already = false;
  if (db.status === 409) {
    already = true;
    db = await fetch(
      `${supabaseUrl}/rest/v1/newsletter_subscribers?email=eq.${
        encodeURIComponent(email)
      }`,
      {
        method: "PATCH",
        headers: { ...restHeaders, Prefer: "return=minimal" },
        body: JSON.stringify({
          sender_synced_at: syncedAt,
          sender_error: syncErr,
        }),
      },
    );
  }

  const dbOk = db.ok;
  const dbBody = dbOk ? "" : (await db.text()).slice(0, 300);

  if (!dbOk && !sender.ok) {
    return new Response(
      JSON.stringify({ error: "could not save", detail: dbBody }),
      { status: 500, headers: H },
    );
  }

  return new Response(
    JSON.stringify({
      ok: true,
      list: "weekly",
      already,
      sender: sender.ok,
      stored: dbOk,
    }),
    { status: 200, headers: H },
  );
});
