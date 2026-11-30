/**
 * One job: send everyone to the site's single canonical host.
 *
 * WHY THIS FILE EXISTS
 * Both www.blackfridaydealseveryday.com and blackfridaydealseveryday.com serve
 * the whole site, so Google sees two copies of every page. On a site this new
 * that wastes the crawl budget it has and splits whatever authority it earns.
 * MJ chose www as the main address.
 *
 * Cloudflare Pages cannot do this with `_redirects`: that file matches on the
 * PATH only and never sees the hostname. A Redirect Rule in the Cloudflare
 * dashboard can, and a Pages Functions middleware can. This is the middleware,
 * because it lives in the repository where it can be reviewed, deployed and
 * reverted like anything else, with nobody logging into a dashboard.
 *
 * THE BETTER IMPLEMENTATION, FOR LATER
 * A Cloudflare Redirect Rule (Rules -> Redirect Rules, "Static") does the same
 * thing at the edge, free and unmetered, without invoking a function at all.
 * This middleware runs on EVERY request and draws on the daily Functions
 * quota, which is 100,000 a day on the free plan -- far above current traffic,
 * and the right thing to swap out once the site is busy. When that rule
 * exists, DELETE THIS FILE. Two things doing one redirect is one too many.
 *
 * IT FAILS OPEN, ON PURPOSE
 * Middleware sits in front of every request on the site, so a mistake here is
 * not a broken redirect, it is a broken site. Everything below is wrapped so
 * that any error at all falls through to serving the page normally. The worst
 * case is that the redirect quietly stops happening, which somebody will
 * notice in Search Console. The worst case is never a white screen.
 */

const CANONICAL_HOST = "www.blackfridaydealseveryday.com";

/* Hosts this redirect applies to. Anything else -- a preview deployment on
 * *.pages.dev, a custom domain added later, localhost during development --
 * is left completely alone. A middleware that redirected preview builds to
 * production would make every preview useless. */
const REDIRECT_FROM = new Set(["blackfridaydealseveryday.com"]);

export async function onRequest(context) {
  try {
    const url = new URL(context.request.url);

    if (REDIRECT_FROM.has(url.hostname)) {
      url.hostname = CANONICAL_HOST;
      /* 301, because this is permanent and we want search engines to move
       * their index across rather than keep checking. The path, the query
       * string and the fragment all survive the hostname swap, so a deep link
       * someone shared still lands on the right page. */
      return Response.redirect(url.toString(), 301);
    }
  } catch (err) {
    /* Fall through to serving the page. Deliberately swallowed: see the note
     * at the top of this file. */
  }

  return context.next();
}
