import "jsr:@supabase/functions-js/edge-runtime.d.ts";

/* Brevo list IDs for Everyday Black Friday, created 27 Nov 2026.
   Weekly = free members. Daily = $8 Everyday Plus members.
   Brevo list ids are numbers, not the alphanumeric group codes Sender.net used;
   passing a string here is accepted by JSON and then silently ignored, so the
   contact lands in no list at all. Read them off Contacts > Lists if they ever
   need checking -- the column is literally headed ID.
   The function keeps its sender-sync name and its sender_* database columns:
   those read as "email sender", the site already posts to this URL, and
   renaming both would be churn with nothing in it for anyone. */
const LIST_WEEKLY = 3;
const LIST_DAILY = 4;

const ALLOWED_ORIGINS = [
  "https://blackfridaydealseveryday.com",
  "https://www.blackfridaydealseveryday.com",
];

const BREVO_API = "https://api.brevo.com/v3";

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

/* Adds an address to a Brevo list. Brevo does in one call what Sender.net
   needed two for: updateEnabled makes the create idempotent, so an address that
   already exists is updated and added to the list instead of erroring. A new
   contact answers 201, an updated one 204 -- both are success, which is why this
   checks r.ok rather than the status code.
   The key goes in an `api-key` header; a bearer token is Sender.net's scheme and
   Brevo answers 401 to it. */
async function addToList(apiKey: string, email: string, listId: number) {
  const r = await fetch(`${BREVO_API}/contacts`, {
    method: "POST",
    headers: {
      "api-key": apiKey,
      accept: "application/json",
      "content-type": "application/json",
    },
    body: JSON.stringify({
      email,
      listIds: [listId],
      updateEnabled: true,
    }),
  });

  if (r.ok) return { ok: true, path: r.status === 201 ? "created" : "updated" };

  const body = (await r.text()).slice(0, 500);
  return {
    ok: false,
    path: "failed",
    error: `brevo ${r.status}: ${body}`,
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

  const token = Deno.env.get("BREVO_API_KEY");
  const supabaseUrl = Deno.env.get("SUPABASE_URL");
  const serviceKey = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  /* Only the database is load-bearing. A missing or broken email provider must
     never cost us a sign-up: the address is the asset, the list sync is a
     convenience we can replay later from newsletter_subscribers. This used to
     bail out before the insert if the provider key was absent, which quietly
     dropped every sign-up during the Sender.net outage and would have dropped
     them again in the gap between deploying this and the key being set. */
  if (!supabaseUrl || !serviceKey) {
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
  const list = LIST_WEEKLY;

  const sender = token
    ? await addToList(token, email, list)
    : { ok: false, path: "failed", error: "BREVO_API_KEY is not set" };

  const syncedAt = sender.ok ? new Date().toISOString() : null;
  const syncErr = sender.ok ? null : (sender.error ?? "unknown").slice(0, 500);

  const restHeaders = {
    apikey: serviceKey,
    Authorization: `Bearer ${serviceKey}`,
    "Content-Type": "application/json",
  };

  // Insert as a new subscriber. If the address is already on the list, leave
  // the original consent record (source, consent_source, subscribed_at)
  // untouched and only update the Brevo sync result.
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
