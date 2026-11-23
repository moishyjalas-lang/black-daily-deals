// Everyday Black Friday — Stripe webhook receiver
//
// WHY THIS EXISTS
// Stripe can take an $8 payment and, without this, the website never finds out.
// The payer stays a free user and emails support asking where their Pro went.
// This function is the ear: Stripe tells it who paid, it writes is_pro on that
// person's profile row, and the site reads that on their next page load.
//
// SECURITY
// - Every request is checked against the Stripe signing secret. An unsigned or
//   wrongly signed request is rejected with 400 and writes nothing. Anyone who
//   finds this URL cannot give themselves a free membership.
// - The service-role key is read from the environment. It is never in the repo
//   and never reaches the browser.
// - Events older than five minutes are refused, so a captured request cannot be
//   replayed later.
//
// WHAT IT LISTENS FOR
//   checkout.session.completed      -> someone just paid. Turn Pro on.
//   customer.subscription.updated   -> plan changed state. Follow the status.
//   customer.subscription.deleted   -> cancelled or ran out. Turn Pro off.
//
// MATCHING THE PAYER TO AN ACCOUNT
// Best case the checkout carried client_reference_id, which is the Supabase user
// id — an exact match. Failing that we match on the email Stripe collected. At
// checkout we also save stripe_customer_id, so every later event about that
// subscriber matches on the customer id alone and never has to guess.

const SUPABASE_URL = Deno.env.get("SUPABASE_URL")!;
const SERVICE_KEY = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;

// One function serves both the live site and the sandbox. Each Stripe mode has
// its own signing secret, so we try the ones we have and accept the first match.
const SIGNING_SECRETS = [
  Deno.env.get("STRIPE_WEBHOOK_SECRET"),
  Deno.env.get("STRIPE_WEBHOOK_SECRET_TEST"),
].filter((s): s is string => !!s && s.length > 0);

// A subscription in these states is a paying member in good standing.
// past_due is included on purpose: their card failed and Stripe is retrying,
// and yanking what they paid for mid-retry is a bad way to treat a customer.
const PRO_STATUSES = new Set(["active", "trialing", "past_due"]);

const TOLERANCE_SECONDS = 300;

function timingSafeEqual(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

function toHex(buf: ArrayBuffer): string {
  return Array.from(new Uint8Array(buf))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

async function hmacHex(secret: string, message: string): Promise<string> {
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  return toHex(await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(message)));
}

// Stripe sends: Stripe-Signature: t=1700000000,v1=abc...,v1=def...
// The signed payload is "<t>.<raw body>" — the raw body, byte for byte, which is
// why this function never parses the body before checking the signature.
type VerifyResult =
  | { ok: true; event: Record<string, unknown> }
  | { ok: false; reason: string };

async function verify(rawBody: string, header: string | null): Promise<VerifyResult> {
  if (!header) return { ok: false, reason: "missing Stripe-Signature header" };
  if (SIGNING_SECRETS.length === 0) return { ok: false, reason: "no signing secret configured" };

  let timestamp = "";
  const provided: string[] = [];
  for (const part of header.split(",")) {
    const [k, v] = part.split("=", 2).map((x) => x?.trim() ?? "");
    if (k === "t") timestamp = v;
    else if (k === "v1") provided.push(v);
  }
  if (!timestamp || provided.length === 0) return { ok: false, reason: "malformed signature header" };

  const age = Math.abs(Math.floor(Date.now() / 1000) - Number(timestamp));
  if (!Number.isFinite(age) || age > TOLERANCE_SECONDS) {
    return { ok: false, reason: `timestamp outside tolerance (${age}s)` };
  }

  const signedPayload = `${timestamp}.${rawBody}`;
  for (const secret of SIGNING_SECRETS) {
    const expected = await hmacHex(secret, signedPayload);
    if (provided.some((p) => timingSafeEqual(p, expected))) {
      try {
        return { ok: true, event: JSON.parse(rawBody) };
      } catch {
        return { ok: false, reason: "signature valid but body is not JSON" };
      }
    }
  }
  return { ok: false, reason: "no signature matched" };
}

async function sb(path: string, init: RequestInit = {}): Promise<Response> {
  return await fetch(`${SUPABASE_URL}/rest/v1/${path}`, {
    ...init,
    headers: {
      apikey: SERVICE_KEY,
      Authorization: `Bearer ${SERVICE_KEY}`,
      "Content-Type": "application/json",
      ...(init.headers ?? {}),
    },
  });
}

async function audit(action: string, target: string | null, detail: unknown, email?: string | null) {
  try {
    await sb("audit_events", {
      method: "POST",
      headers: { Prefer: "return=minimal" },
      body: JSON.stringify({ action, target, actor_email: email ?? null, detail }),
    });
  } catch {
    // An audit write must never be the reason a membership fails to apply.
  }
}

// Find the one profile row this payment belongs to.
// Order matters: an id is certain, a customer id is certain once recorded, an
// email is a good guess. We never update more than one row.
async function findProfile(
  opts: { userId?: string | null; customerId?: string | null; email?: string | null },
): Promise<{ id: string; email: string | null } | null> {
  const attempts: string[] = [];
  if (opts.userId) attempts.push(`id=eq.${encodeURIComponent(opts.userId)}`);
  if (opts.customerId) attempts.push(`stripe_customer_id=eq.${encodeURIComponent(opts.customerId)}`);
  if (opts.email) attempts.push(`email=eq.${encodeURIComponent(opts.email.toLowerCase())}`);

  for (const q of attempts) {
    const r = await sb(`profiles?select=id,email&limit=2&${q}`);
    if (!r.ok) continue;
    const rows = await r.json();
    // Two matches on an email is ambiguous. Guessing would hand Pro to the
    // wrong person, so we stop and let the log show it needs a human.
    if (Array.isArray(rows) && rows.length === 1) return rows[0];
    if (Array.isArray(rows) && rows.length > 1) return null;
  }
  return null;
}

async function setPro(
  profileId: string,
  isPro: boolean,
  customerId: string | null,
): Promise<boolean> {
  const patch: Record<string, unknown> = { is_pro: isPro };
  if (customerId) patch.stripe_customer_id = customerId;
  const r = await sb(`profiles?id=eq.${encodeURIComponent(profileId)}`, {
    method: "PATCH",
    headers: { Prefer: "return=minimal" },
    body: JSON.stringify(patch),
  });
  return r.ok;
}

Deno.serve(async (req: Request) => {
  if (req.method !== "POST") {
    return new Response("This endpoint accepts Stripe webhooks only.", { status: 405 });
  }

  const rawBody = await req.text();
  const result: VerifyResult = await verify(rawBody, req.headers.get("Stripe-Signature"));

  if (result.ok === false) {
    // Deliberately terse to the caller; the detail goes to our own log.
    console.error(`[stripe-webhook] rejected: ${result.reason}`);
    return new Response(JSON.stringify({ error: "signature verification failed" }), {
      status: 400,
      headers: { "Content-Type": "application/json" },
    });
  }

  const event = result.event as {
    id?: string;
    type?: string;
    livemode?: boolean;
    data?: { object?: Record<string, unknown> };
  };
  const type = event.type ?? "";
  const obj = (event.data?.object ?? {}) as Record<string, unknown>;

  let decision: { isPro: boolean; reason: string } | null = null;
  let userId: string | null = null;
  let customerId: string | null = null;
  let email: string | null = null;

  if (type === "checkout.session.completed") {
    userId = (obj.client_reference_id as string) ?? null;
    customerId = typeof obj.customer === "string" ? obj.customer : null;
    const details = (obj.customer_details ?? {}) as Record<string, unknown>;
    email = (details.email as string) ?? (obj.customer_email as string) ?? null;
    // Only a session that actually collected the money grants anything. An
    // unpaid session leaves the profile exactly as it was -- it is not a reason
    // to switch an existing member off.
    const paid = obj.payment_status === "paid" || obj.payment_status === "no_payment_required";
    decision = paid ? { isPro: true, reason: "checkout completed and paid" } : null;
  } else if (type === "customer.subscription.updated" || type === "customer.subscription.deleted") {
    customerId = typeof obj.customer === "string" ? obj.customer : null;
    const status = String(obj.status ?? "");
    const active = type !== "customer.subscription.deleted" && PRO_STATUSES.has(status);
    decision = { isPro: active, reason: `${type} with status=${status}` };
  } else {
    // A signed event we do not act on. 200 so Stripe stops resending it.
    return new Response(JSON.stringify({ received: true, ignored: type }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  }

  if (!decision) {
    return new Response(JSON.stringify({ received: true, no_change: true }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  }

  const profile = await findProfile({ userId, customerId, email });

  if (!profile) {
    // The money arrived but we cannot say whose account it belongs to. This is
    // the one case a person has to look at, so it is logged loudly rather than
    // swallowed. Still 200: retrying will not conjure a matching account.
    console.error(
      `[stripe-webhook] PAID BUT UNMATCHED event=${event.id} type=${type} ` +
      `customer=${customerId} email=${email} client_reference_id=${userId}`,
    );
    await audit("stripe.unmatched_payer", customerId, {
      event_id: event.id, type, email, client_reference_id: userId, livemode: event.livemode,
    }, email);
    return new Response(JSON.stringify({ received: true, matched: false }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  }

  const ok = await setPro(profile.id, decision.isPro, customerId);

  if (!ok) {
    // A real failure. 500 makes Stripe retry, which is what we want here.
    console.error(`[stripe-webhook] profile update FAILED event=${event.id} profile=${profile.id}`);
    await audit("stripe.update_failed", profile.id, { event_id: event.id, type }, profile.email);
    return new Response(JSON.stringify({ error: "could not update profile" }), {
      status: 500,
      headers: { "Content-Type": "application/json" },
    });
  }

  console.log(
    `[stripe-webhook] ${decision.isPro ? "PRO ON" : "PRO OFF"} profile=${profile.id} ` +
    `(${decision.reason}) event=${event.id}`,
  );
  await audit(
    decision.isPro ? "stripe.pro_granted" : "stripe.pro_revoked",
    profile.id,
    { event_id: event.id, type, reason: decision.reason, customer: customerId, livemode: event.livemode },
    profile.email,
  );

  return new Response(JSON.stringify({ received: true, matched: true, is_pro: decision.isPro }), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
});
