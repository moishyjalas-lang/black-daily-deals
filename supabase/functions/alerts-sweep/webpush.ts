/* Web Push, implemented directly against the specs.
 *
 * RFC 8291 (aes128gcm payload encryption) and RFC 8292 (VAPID).
 *
 * Written out rather than pulled from a library on purpose: this runs on a
 * schedule with nobody watching, it signs with our private key, and a
 * surprise upstream change would break alerts silently. Everything here is
 * Web Crypto, which Deno provides natively, so there is nothing to install
 * and nothing that can shift under us.
 */

const enc = new TextEncoder();

export function b64uToBytes(s: string): Uint8Array {
  const pad = "=".repeat((4 - (s.length % 4)) % 4);
  const bin = atob((s + pad).replace(/-/g, "+").replace(/_/g, "/"));
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export function bytesToB64u(b: Uint8Array): string {
  let s = "";
  for (const x of b) s += String.fromCharCode(x);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function concat(...parts: Uint8Array[]): Uint8Array {
  const n = parts.reduce((a, p) => a + p.length, 0);
  const out = new Uint8Array(n);
  let o = 0;
  for (const p of parts) { out.set(p, o); o += p.length; }
  return out;
}

async function hmac(key: Uint8Array, data: Uint8Array): Promise<Uint8Array> {
  const k = await crypto.subtle.importKey(
    "raw", key, { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return new Uint8Array(await crypto.subtle.sign("HMAC", k, data));
}

/* HKDF-Expand for one block or less, which is all this protocol ever needs. */
async function expand(prk: Uint8Array, info: Uint8Array, len: number) {
  const t = await hmac(prk, concat(info, new Uint8Array([1])));
  return t.slice(0, len);
}

/* ---- VAPID ------------------------------------------------------------ */

/* The private key is a raw 32-byte scalar and the public key a raw 65-byte
   uncompressed point. Web Crypto wants a JWK, so rebuild one from both. */
async function vapidSigningKey(pubRaw: Uint8Array, privRaw: Uint8Array) {
  if (pubRaw.length !== 65 || pubRaw[0] !== 0x04) {
    throw new Error("VAPID public key must be a 65-byte uncompressed point");
  }
  if (privRaw.length !== 32) {
    throw new Error("VAPID private key must be 32 bytes");
  }
  return await crypto.subtle.importKey("jwk", {
    kty: "EC", crv: "P-256",
    x: bytesToB64u(pubRaw.slice(1, 33)),
    y: bytesToB64u(pubRaw.slice(33, 65)),
    d: bytesToB64u(privRaw),
    ext: true,
  }, { name: "ECDSA", namedCurve: "P-256" }, false, ["sign"]);
}

export async function vapidHeader(
  endpoint: string, subject: string, pubB64u: string, privB64u: string,
): Promise<string> {
  const aud = new URL(endpoint).origin;
  const header = bytesToB64u(enc.encode(JSON.stringify({ typ: "JWT", alg: "ES256" })));
  const body = bytesToB64u(enc.encode(JSON.stringify({
    aud,
    exp: Math.floor(Date.now() / 1000) + 12 * 60 * 60, // 12h; spec caps at 24
    sub: subject,
  })));
  const signed = enc.encode(header + "." + body);
  const key = await vapidSigningKey(b64uToBytes(pubB64u), b64uToBytes(privB64u));
  // ES256 signatures from Web Crypto are already raw r||s, which is what JWT wants.
  const sig = new Uint8Array(
    await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, key, signed));
  return `vapid t=${header}.${body}.${bytesToB64u(sig)}, k=${pubB64u}`;
}

/* ---- Payload encryption (RFC 8291) ------------------------------------ */

export async function encryptPayload(
  plaintext: string, uaPublicB64u: string, authSecretB64u: string,
): Promise<Uint8Array> {
  const uaPublic = b64uToBytes(uaPublicB64u);   // 65 bytes
  const authSecret = b64uToBytes(authSecretB64u); // 16 bytes

  // Fresh sender keypair for every message -- never reused.
  const asKeys = await crypto.subtle.generateKey(
    { name: "ECDH", namedCurve: "P-256" }, true, ["deriveBits"]) as CryptoKeyPair;
  const asPublic = new Uint8Array(
    await crypto.subtle.exportKey("raw", asKeys.publicKey));

  const uaKey = await crypto.subtle.importKey(
    "raw", uaPublic, { name: "ECDH", namedCurve: "P-256" }, false, []);
  const shared = new Uint8Array(await crypto.subtle.deriveBits(
    { name: "ECDH", public: uaKey }, asKeys.privateKey, 256));

  // IKM is bound to both public keys, so a captured message cannot be
  // replayed against a different subscription.
  const prkKey = await hmac(authSecret, shared);
  const keyInfo = concat(enc.encode("WebPush: info\0"), uaPublic, asPublic);
  const ikm = await expand(prkKey, keyInfo, 32);

  const salt = crypto.getRandomValues(new Uint8Array(16));
  const prk = await hmac(salt, ikm);
  const cek = await expand(prk, enc.encode("Content-Encoding: aes128gcm\0"), 16);
  const nonce = await expand(prk, enc.encode("Content-Encoding: nonce\0"), 12);

  const aesKey = await crypto.subtle.importKey(
    "raw", cek, { name: "AES-GCM" }, false, ["encrypt"]);
  // 0x02 is the final-record delimiter; this protocol sends a single record.
  const padded = concat(enc.encode(plaintext), new Uint8Array([2]));
  const ct = new Uint8Array(await crypto.subtle.encrypt(
    { name: "AES-GCM", iv: nonce }, aesKey, padded));

  const rs = new Uint8Array(4);
  new DataView(rs.buffer).setUint32(0, 4096);
  return concat(salt, rs, new Uint8Array([asPublic.length]), asPublic, ct);
}

export interface PushSub { endpoint: string; p256dh: string; auth: string; }

/* Returns the HTTP status so the caller can retire a dead subscription.
   404 and 410 mean the endpoint is gone for good. */
export async function sendPush(
  sub: PushSub, payload: string,
  vapid: { subject: string; publicKey: string; privateKey: string },
  ttlSeconds = 24 * 60 * 60,
): Promise<number> {
  const body = await encryptPayload(payload, sub.p256dh, sub.auth);
  const auth = await vapidHeader(
    sub.endpoint, vapid.subject, vapid.publicKey, vapid.privateKey);
  const r = await fetch(sub.endpoint, {
    method: "POST",
    headers: {
      Authorization: auth,
      "Content-Encoding": "aes128gcm",
      "Content-Type": "application/octet-stream",
      TTL: String(ttlSeconds),
      Urgency: "normal",
    },
    body,
  });
  return r.status;
}
