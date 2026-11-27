# deals-search — the shopper's connector

A public, read-only MCP server. Somebody inside Claude, Grok or ChatGPT can
search our deals and get live prices, and every link they get back points at
our own page.

This is the opposite of `grok-hub`: that one is private and writes drafts,
this one is public and only reads.

    https://ncdmhmgkurfphdrjvhin.supabase.co/functions/v1/deals-search

No sign-in. A deal search that asks you to log in is a deal search nobody uses,
and we collect nothing about the shopper that would need one.

## Tools

| Tool | What it does |
|---|---|
| `search_deals` | Live discounts by search term or category. Needs one of them. |
| `get_deal` | One deal by id. |
| `list_categories` | Category names only, so a shopper can browse. |

It also serves an MCP Apps UI resource (`ui://ebf/deals.html`) — the EBF logo,
a search box, and scrollable deal cards. Hosts that support MCP Apps render it;
hosts that do not still get the same answer as text.

## The four rules this server keeps

1. **Every link is ours.** Never a retailer, never an affiliate link. The
   shopper reaches the store through our page, which is also what keeps us
   inside Amazon's terms everywhere else.
2. **Every price is live.** Read from the catalog at the moment of the call,
   with `checked_at` attached. An assistant answering from its training data
   quotes prices months stale — that is the entire reason this exists.
3. **You can shop here, you cannot sweep the shop.** Max 10 results, no paging,
   no blank searches, no totals, and a rate limit.
4. **Nothing a caller sends can break anything.** Every input is length-capped
   and clamped, the catalog is read-only, and the only database object this
   server can reach is one counter.

Amazon items never reach a shopper through this server: we may not republish
their prices or photos.

## Rate limiting

Counted in the database (`public.bump_rate`), not in memory. An in-memory map
does not work here — Supabase runs many instances, so a caller lands on a fresh
one with an empty map. That was tested: 25 rapid calls all got through before
the counter was moved into Postgres.

The limit itself lives in `site_settings.public_api_rate_per_min` (currently
120/min) so it can be tuned without redeploying. It is deliberately loose:
Claude and ChatGPT call connectors from their own shared infrastructure, so a
tight per-IP limit would throttle real shoppers rather than scrapers. The caps
in rule 3 are the real protection; this is only a backstop against hammering.

It fails open if the database is unreachable — a shopper should not lose search
because a counter is down.

## Honest limitation

The catalog this serves is already public at `/data/catalog.json`, because the
site is static and the browser loads it. The caps here protect the endpoint,
not the data. If we ever want the catalog itself to stop being downloadable in
one request, the site has to stop loading it that way — that is a change to the
website, not to this server.

## The source

The deployed source is in Supabase. To pull it down:

    supabase functions download deals-search --project-ref ncdmhmgkurfphdrjvhin
