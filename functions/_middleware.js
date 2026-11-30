/**
 * Edge rules that have to see the hostname or the query string.
 *
 * Cloudflare Pages `_redirects` can do neither: it matches on the path alone.
 * Pages Functions middleware sees the whole URL, which is why these three
 * live here. A Cloudflare Redirect Rule would do the same work at the edge
 * for free; see the note at the bottom.
 *
 * IT FAILS OPEN, ON PURPOSE
 * Middleware sits in front of every request, so a mistake here is not a
 * broken redirect, it is a broken site. Everything below is wrapped so that
 * any error at all falls through to serving the page normally. The worst case
 * is a redirect quietly stopping, which shows up in Search Console. The worst
 * case is never a white screen.
 */

const CANONICAL_HOST = "www.blackfridaydealseveryday.com";

/* Hosts to send to the canonical one. Only the bare apex: *.pages.dev
 * previews and localhost are deliberately left alone, because middleware that
 * redirected every preview to production would make previews useless. */
const REDIRECT_FROM = new Set(["blackfridaydealseveryday.com"]);

/* The department hubs, fetched once per isolate and reused. Read from the
 * file the hub builder writes, so this can never name a department that has
 * no page -- a redirect to a 404 is worse than no redirect. */
let HUBS = null;
async function hubs(origin) {
  if (HUBS) return HUBS;
  const res = await fetch(new URL("/data/department-hubs.json", origin), {
    cf: { cacheTtl: 3600, cacheEverything: true },
  });
  if (!res.ok) return null;
  HUBS = new Set(await res.json());
  return HUBS;
}

export async function onRequest(context) {
  try {
    const url = new URL(context.request.url);

    /* 1. One host, so Google is not shown two copies of every page. */
    if (REDIRECT_FROM.has(url.hostname)) {
      url.hostname = CANONICAL_HOST;
      return Response.redirect(url.toString(), 301);
    }

    /* 2. /index.php -> /
     *
     * It answers 404, and Search Console says it is the MOST CLICKED page on
     * the site: 35 impressions and 6 clicks in three months, more than the
     * real homepage. Six people searched, chose us, and landed on an error.
     * Nothing on a static site should ever have served a .php URL; it is a
     * phantom Google picked up somewhere and kept. */
    if (url.pathname === "/index.php") {
      return Response.redirect(new URL("/", url).toString(), 301);
    }

    /* 3. /search?cat=<slug>  ->  /deals/<slug>/
     *
     * These were the best-performing pages on the whole site: ?cat=tools had
     * 37 impressions and ?cat=crafts 15, out of 163 across every page. Six
     * search URLs together carried 78 of them -- roughly half the site's
     * visibility in Google.
     *
     * They were noindexed on 30 Nov, correctly: the page renders its results
     * in the browser, so a crawler sees about 100 words of empty shell, and
     * Google had already reported it as a Soft 404. But noindex alone throws
     * the accumulated signal away and leaves the replacement starting from
     * nothing. A 301 hands it to the department hub instead, which is the
     * same subject, server-rendered, with real buying advice on it.
     *
     * Only a bare ?cat= is redirected. A query with ?q=, ?sub= or ?type= is
     * somebody actually using the search, and sending them to a department
     * page would throw away the filter they chose. */
    const isSearch = url.pathname === "/search" || url.pathname === "/search.html";
    if (isSearch) {
      const p = url.searchParams;
      const cat = (p.get("cat") || "").trim().toLowerCase();
      const onlyCat = cat && !p.get("q") && !p.get("sub") && !p.get("type") &&
        !cat.includes(",");
      if (onlyCat) {
        const known = await hubs(url.origin);
        if (known && known.has(cat)) {
          return Response.redirect(new URL(`/deals/${cat}/`, url).toString(), 301);
        }
      }
    }
  } catch (err) {
    /* Deliberately swallowed. See the note at the top. */
  }

  return context.next();
}

/* THE BETTER IMPLEMENTATION, FOR LATER
 * Rules 1 and 2 are plain static redirects and belong in a Cloudflare Redirect
 * Rule (Rules -> Redirect Rules), which runs at the edge, free and unmetered,
 * without invoking a function. Rule 3 needs the hub list, so it stays here.
 * This middleware runs on every request and draws on the Pages Functions
 * quota: 100,000 a day on the free plan, far above current traffic, and worth
 * swapping out once the site is busy. */
