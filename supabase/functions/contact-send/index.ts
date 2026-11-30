/* contact-send -- the contact form on /contact.
 *
 * Routes a message to one of two inboxes by what the sender picked:
 * brands, affiliate networks and press go to the business address, everyone
 * else to the help address. The sender is told which address before they
 * send, and again after, so nobody has to guess where their message went.
 *
 * Spam is kept out without a paid service and without a CAPTCHA, which we
 * will not put in front of a shopper reporting a broken price:
 *   - a honeypot field no real person can see
 *   - a minimum time on the page, because a bot posts in under a second
 *   - an origin check, so only our own pages can post here
 *   - a length cap and a link cap on the message body
 *
 * verify_jwt is off, same as sender-sync: there is no visitor to authenticate.
 * The Brevo key lives in the project's secrets and never reaches the browser.
 */

const ALLOWED_ORIGINS = [
  "https://blackfridaydealseveryday.com",
  "https://www.blackfridaydealseveryday.com",
];

const BREVO_SEND = "https://api.brevo.com/v3/smtp/email";

const BUSINESS = "ebfdailydeals@gmail.com";
const HELP = "hello@blackfridaydealseveryday.com";
/* Anything not in here goes to the help inbox, so a new reason added to the
   form lands with a person rather than nowhere. */
const TO_BUSINESS = new Set(["partnership", "affiliate", "press"]);

const REASON_LABEL: Record<string, string> = {
  partnership: "A brand or store that wants to work with us",
  affiliate: "An affiliate network or programme",
  press: "Press or media",
  problem: "Something on the site is wrong",
  price: "A price or deal looks incorrect",
  help: "Help with something else",
  privacy: "Privacy or data",
};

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

const esc = (s: string) =>
  s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

Deno.serve(async (req) => {
  const origin = req.headers.get("origin");
  const H = corsHeaders(origin);

  if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: H });
  if (req.method !== "POST") {
    return new Response(JSON.stringify({ sent: false, error: "POST only" }),
      { status: 405, headers: H });
  }
  if (origin && !ALLOWED_ORIGINS.includes(origin)) {
    return new Response(JSON.stringify({ sent: false, error: "bad origin" }),
      { status: 403, headers: H });
  }

  let b: Record<string, unknown>;
  try { b = await req.json(); }
  catch {
    return new Response(JSON.stringify({ sent: false, error: "bad json" }),
      { status: 400, headers: H });
  }

  const reason = String(b.reason ?? "").trim();
  const name = String(b.name ?? "").trim().slice(0, 120);
  const email = String(b.email ?? "").trim().slice(0, 200);
  const message = String(b.message ?? "").trim().slice(0, 4000);
  const honeypot = String(b.website ?? "").trim();
  const elapsed = Number(b.elapsed ?? 0);

  /* Quietly accept what a bot sends. Telling it which rule it tripped is how
     it learns to pass next time, so the reply is the same as a success. */
  const looksAutomated =
    honeypot.length > 0 ||
    (Number.isFinite(elapsed) && elapsed > 0 && elapsed < 1500) ||
    (message.match(/https?:\/\//g) || []).length > 6;
  if (looksAutomated) {
    return new Response(JSON.stringify({ sent: true }), { status: 200, headers: H });
  }

  if (!reason || !name || !email || !message) {
    return new Response(JSON.stringify({ sent: false, error: "missing fields" }),
      { status: 400, headers: H });
  }
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) {
    return new Response(JSON.stringify({ sent: false, error: "bad email" }),
      { status: 400, headers: H });
  }

  const to = TO_BUSINESS.has(reason) ? BUSINESS : HELP;
  const label = REASON_LABEL[reason] ?? reason;

  const key = Deno.env.get("BREVO_API_KEY");
  if (!key) {
    return new Response(JSON.stringify({ sent: false, error: "no mail key" }),
      { status: 500, headers: H });
  }

  /* Sent from our own verified sender, with the visitor as reply-to, so a
     reply goes straight back to them and the message does not look spoofed. */
  const r = await fetch(BREVO_SEND, {
    method: "POST",
    headers: { "api-key": key, "content-type": "application/json" },
    body: JSON.stringify({
      sender: { name: "EBF Contact Form", email: HELP },
      to: [{ email: to }],
      replyTo: { email, name },
      subject: `[${TO_BUSINESS.has(reason) ? "Business" : "Help"}] ${label} — ${name}`,
      htmlContent:
        `<p><b>${esc(label)}</b></p>` +
        `<p>From: ${esc(name)} &lt;${esc(email)}&gt;<br>` +
        `Routed to: ${esc(to)}</p><hr>` +
        `<p style="white-space:pre-wrap">${esc(message)}</p>`,
      textContent:
        `${label}\nFrom: ${name} <${email}>\nRouted to: ${to}\n\n${message}`,
    }),
  });

  if (!r.ok) {
    const detail = (await r.text()).slice(0, 300);
    console.error(`brevo ${r.status}: ${detail}`);
    return new Response(JSON.stringify({ sent: false, error: `mail ${r.status}` }),
      { status: 502, headers: H });
  }

  return new Response(JSON.stringify({ sent: true, to }), { status: 200, headers: H });
});
