import { VAPID_PUBLIC_FALLBACK } from "./vapid-public.ts";
const SUPABASE_URL = Deno.env.get("SUPABASE_URL")!;
const SERVICE_KEY  = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;

/* The public key is public by design -- it ships in the site's JavaScript so a
   browser can subscribe. The private key lives encrypted in Supabase Vault and
   is fetched with the service role, through a function the site cannot call. */
export const VAPID = {
  subject:    Deno.env.get("VAPID_SUBJECT") ?? "mailto:hello@blackfridaydealseveryday.com",
  publicKey:  Deno.env.get("VAPID_PUBLIC_KEY") ??
    VAPID_PUBLIC_FALLBACK,
  privateKey: Deno.env.get("VAPID_PRIVATE_KEY") ?? "",
};

export function rest(path: string, init: RequestInit = {}) {
  return fetch(`${SUPABASE_URL}/rest/v1/${path}`, {
    ...init,
    headers: {
      apikey: SERVICE_KEY,
      Authorization: `Bearer ${SERVICE_KEY}`,
      "Content-Type": "application/json",
      ...(init.headers ?? {}),
    },
  });
}
export async function restJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const r = await rest(path, init);
  if (!r.ok) throw new Error(`${path} -> ${r.status} ${await r.text()}`);
  const t = await r.text();
  return (t ? JSON.parse(t) : []) as T;
}

export async function vapidPrivateKey(): Promise<string> {
  if (VAPID.privateKey) return VAPID.privateKey;
  const v = await restJson<string>("rpc/get_app_secret", {
    method: "POST", body: JSON.stringify({ p_name: "vapid_private_key" }),
  });
  VAPID.privateKey = typeof v === "string" ? v : "";
  if (!VAPID.privateKey) throw new Error("vapid_private_key is not in the vault");
  return VAPID.privateKey;
}

