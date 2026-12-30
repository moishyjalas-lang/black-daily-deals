#!/usr/bin/env python3
"""The consent gate and analytics tags, in one place, for every generated page.

WHY THIS EXISTS
---------------
Measured on the live site on 6 Dec 2026 with scripts/audit-devices.py:

    /              cookie-consent.js one-tap.js shared.js signin-extras.js ...
    /deals/auto/   (nothing)
    /type/         (nothing)
    /guides/       (nothing)
    /about/        (nothing)

2,407 of 2,561 pages carried the consent gate. The 154 that did not were the
department hubs, all 112 type pages, the guides index and the standalone
pages -- exactly the pages Google sends search traffic to, and exactly the
pages the deeper category tree will multiply.

Two consequences, both real:

1. ANALYTICS WERE BLIND THERE. Google Analytics only ever loads from inside
   cookie-consent.js, so a visit to a department hub was counted nowhere. The
   traffic figure MJ shows affiliate networks was undercounting by whatever
   share of visits landed on a hub and left from it.

2. NO CONSENT CHOICE WAS OFFERED THERE. A visitor arriving from Google onto a
   type page was never asked, and never able to answer.

Pasting the tags into six builders is how the drift happened in the first
place, so they live here and each builder calls one function. If a new page
family is added, it calls this too.

WHAT IS DELIBERATELY NOT HERE
-----------------------------
one-tap.js and signin-extras.js (Google One Tap and the welcome card) are NOT
included. They need the Supabase client stack, and adding a sign-in prompt to
154 pages that never had one would create new popups on pages MJ has not
looked at. MJ's instruction of 6 Dec 2026 is that the popups stay as they
are; that is about keeping the ones he has, not spreading them somewhere new
without him seeing it first. That stays his decision.

shared.js is not here either: it paints navigation and the partners strip, and
these pages already build their own.
"""


import asset_stamp


def _v(rel):
    return "v=" + asset_stamp.stamp_of(rel)


def overlay_tags(asset_v=None):
    """The consent gate plus the TraceMark notice, for a page <head>.

    `asset_v` is ignored and kept only so old callers still work. These two
    files now carry their OWN content hashes.

    30 Dec: a single shared stamp was passed in here and used for both files
    AND for every other asset on the page. One number cannot describe several
    files, and MJ shipped a coupon fix twice without seeing it because the
    page kept asking for a stamp that had not moved while the file behind it
    had. A stamp is a promise about one file's contents; only that file's hash
    can make it.

    Order matters: cookie-consent.js writes the answer that
    tracemark-notice.js waits for before showing itself.
    """
    return (
        # Two site-wide discovery files, added 9 Dec 2026. Neither is a
        # script and neither blocks anything.
        #
        # opensearch.xml lets Firefox, Edge and Safari offer this site's own
        # search from the address bar. Chrome registers site search engines
        # as inactive by default, so expect little there.
        #
        # manifest.json makes the site installable with its real name and
        # icons. The icons already existed at 192, 512 and maskable-512;
        # nothing was drawn for this.
        '<link rel="search" type="application/opensearchdescription+xml" '
        'title="EBF Daily Deals" href="/opensearch.xml">\n'
        '<link rel="manifest" href="/manifest.json">\n'
        '<script src="/js/cookie-consent.js?%s" defer></script>\n'
        '<script src="/js/tracemark-notice.js?%s" defer></script>'
        % (_v("js/cookie-consent.js"), _v("js/tracemark-notice.js"))
    )
