#!/usr/bin/env python3
"""The sign-up block, in one place, for every page that is not the homepage.

WHY THIS EXISTS
Until now the only sign-up form on the site was on the homepage. Everything
search traffic actually lands on -- 29 department hubs, 1,452 deal pages, the
guides -- had no way to subscribe at all. The email machinery behind it was
finished, scheduled and tested, and serving one subscriber.

The homepage keeps its own inline .newsletter / .nl-* version untouched: MJ
designed it and it works. This is the same design under ebf-sub-* names, so
the two can never collide, generated from one function rather than pasted into
three builders.

WHAT IT PROMISES
Only what exists today: one free email a week, daily for Everyday Plus, and
one-click unsubscribe. Nothing about early access, text alerts or exclusive
anything -- the $8 card has already had to be walked back once for promising
features that were never built, and a sign-up form is a worse place to do it,
because the promise is the reason somebody hands over an address.
"""

ICON = (
    '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" '
    'stroke="currentColor" stroke-width="2" stroke-linecap="round" '
    'stroke-linejoin="round" aria-hidden="true">'
    '<path d="M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2z"/>'
    '<polyline points="22,6 12,13 2,6"/></svg>'
)

ARROW = (
    '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" '
    'stroke="currentColor" stroke-width="2.5" stroke-linecap="round" '
    'stroke-linejoin="round" aria-hidden="true">'
    '<line x1="5" y1="12" x2="19" y2="12"/>'
    '<polyline points="12 5 19 12 12 19"/></svg>'
)


import asset_stamp


def _v(rel):
    """`?v=<hash>` for one asset. 30 Dec: a shared stamp was passed in and used
    for every asset on the page; one number cannot describe several files, and
    a fix shipped twice went unseen because the stamp never moved while the
    file behind it did."""
    return "?v=" + asset_stamp.stamp_of(rel)


def head_tags(asset_v: str = "", prefix: str = "/") -> str:
    """The stylesheet link for <head>. One shared file rather than 3.5KB of
    inline CSS repeated across 1,490 pages."""
    return f'<link rel="stylesheet" href="{prefix}css/subscribe.css{_v("css/subscribe.css")}">'


def script_tag(asset_v: str = "", prefix: str = "/") -> str:
    """The submit handler, deferred. Self-contained: it depends on nothing else
    on the page, because the pages this lands on load no shared.js."""
    return f'<script src="{prefix}js/subscribe.js{_v("js/subscribe.js")}" defer></script>'


def block(privacy_href: str = "/privacy") -> str:
    """The panel itself.

    A real <form> with a real <label>, so it works for a keyboard and a screen
    reader, and so a password manager or browser autofill recognises the field.
    The id is fixed because there is only ever one of these per page.
    """
    return (
        '<section class="ebf-sub" aria-labelledby="ebfSubTitle">\n'
        f'  <div class="ebf-sub__icon">{ICON}</div>\n'
        '  <div class="ebf-sub__text">\n'
        '    <div class="ebf-sub__title" id="ebfSubTitle">The week&rsquo;s best deals, by email</div>\n'
        '    <div class="ebf-sub__desc">One email a week, free &mdash; the biggest genuine price '
        'drops we have found, with what each one actually used to cost. '
        'Everyday Plus members get them daily. Unsubscribe in one click.</div>\n'
        '    <div class="ebf-sub__say" role="status" aria-live="polite"></div>\n'
        '  </div>\n'
        '  <form class="ebf-sub__form" novalidate>\n'
        '    <label class="ebf-sub__label" for="ebfSubEmail" '
        'style="position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap">'
        'Your email address</label>\n'
        '    <input class="ebf-sub__input" id="ebfSubEmail" name="email" type="email" '
        'placeholder="Enter your email address" autocomplete="email" required>\n'
        f'    <button class="ebf-sub__btn" type="submit">Subscribe{ARROW}</button>\n'
        '  </form>\n'
        '</section>'
    )


if __name__ == "__main__":
    print(head_tags("v=1"))
    print(script_tag("v=1"))
    print(block())
