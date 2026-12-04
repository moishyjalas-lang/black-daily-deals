#!/usr/bin/env python3
"""Publish the morning's posts as one plain-text page Grok can read.

Asked for by MJ on 4 Dec 2026: "I don't want to go into our website every
time. I just want to do it through Grok. I press one button, like a copy
button, and I go there and post it by myself."

The posts already exist. build-briefing.py writes five deals across five
places into data/briefing.json every morning, each with the text, the
tracking link and a rendered picture, and the morning workflow commits it.
What did not exist was a way to READ them without opening the posting hub.

So this is a renderer, not a new pipeline. It takes the briefing that is
already built and already checked, and lays it out as plain text at one
fixed address:

    https://blackfridaydealseveryday.com/posts/today.txt

MJ saves one instruction in Grok ("when I say posts, read that page and give
me each post on its own"), then types "posts", copies, and pastes wherever he
is posting. Nothing to log into.

Why plain text and not a nice page: the reader here is a language model, not
a person. Plain text with hard separators is the format least likely to be
mangled, truncated or re-flowed on the way in. A styled HTML page would look
better to a human and read worse to the thing that has to parse it.

Why the text is written HERE and not by Grok: the post bodies carry real
prices, a real saving and the #ad label the FTC requires. If Grok were asked
to write the post from a product name it would invent the numbers. It is the
delivery, not the author -- everything it is handed has already been through
the price check in build-briefing.py.

Deliberately not linked from anywhere on the site and not in the sitemap. It
is not a page for shoppers and it would read as thin, duplicated content to a
search engine. It is reachable by anyone who knows the URL, which is fine:
every word of it is about to be posted in public anyway.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRIEFING = ROOT / "data" / "briefing.json"
OUT_DIR = ROOT / "posts"
OUT = OUT_DIR / "today.txt"

# Friendly names, and the order MJ works through them. X and the Facebook
# groups come first because those are the two he posts by hand every day;
# Instagram is near the bottom because Pinterest now auto-publishes from it
# and he rarely needs to copy it.
SITE_ORDER = [
    ("x", "X (Twitter)"),
    ("facebook_group", "Facebook groups"),
    ("pinterest", "Pinterest"),
    ("instagram", "Instagram"),
    ("shorts", "YouTube Shorts"),
]

RULE = "=" * 72
THIN = "-" * 72


def human_date(iso: str) -> str:
    try:
        return dt.date.fromisoformat(iso).strftime("%A %-d %B %Y")
    except Exception:
        return iso or "unknown date"


def build() -> str:
    if not BRIEFING.exists():
        raise SystemExit(f"no briefing at {BRIEFING} - run build-briefing.py first")

    b = json.loads(BRIEFING.read_text())
    drafts = b.get("drafts") or []
    if not drafts:
        raise SystemExit("the briefing has no drafts in it - refusing to publish an empty feed")

    built_for = str(b.get("date") or "")
    today = dt.date.today().isoformat()

    lines: list[str] = []
    add = lines.append

    add("EVERYDAY BLACK FRIDAY - POSTS FOR " + human_date(built_for))
    add(RULE)
    add("")

    # The one thing that could cost him money: posting yesterday's price.
    # Said at the top, in words, before anything is copied.
    if built_for and built_for != today:
        add("!! THESE POSTS ARE NOT FROM TODAY.")
        add(f"!! They were written for {human_date(built_for)}; today is {human_date(today)}.")
        add("!! Prices move. Check the deal page before posting any of them.")
        add("")

    add(f"{len(drafts)} posts, from {b.get('deals', '?')} deals.")
    add("")
    add("HOW TO USE THIS PAGE")
    add("  Each post sits between two " + THIN[:12] + " lines.")
    add("  Copy the POST block exactly as it is, including the #ad and the link.")
    add("  The link is what pays us - a post without it earns nothing.")
    add("  IMAGE is the picture to attach. It is already made and sized.")
    add("")
    add("  Do not reword the prices or the saving. They were checked against the")
    add("  merchant when this was written, and '#ad' is required by law, not style.")
    add("")

    by_site: dict[str, list[dict]] = {}
    for d in drafts:
        by_site.setdefault(str(d.get("site_key") or "?"), []).append(d)

    # Known sites in MJ's working order, then anything new the briefing grew
    # since this file was written, so a site added later still shows up.
    ordered = [(k, n) for k, n in SITE_ORDER if k in by_site]
    ordered += [(k, k) for k in sorted(by_site) if k not in dict(SITE_ORDER)]

    for site_key, site_name in ordered:
        items = by_site[site_key]
        add("")
        add(RULE)
        add(f"  {site_name.upper()}  -  {len(items)} post(s)")
        add(RULE)
        for n, d in enumerate(items, 1):
            body = str(d.get("body") or "").strip()
            if not body:
                continue
            image = str(d.get("image_url") or "").strip()
            add("")
            add(f"{THIN}  {site_name} {n} of {len(items)}")
            add("POST:")
            add(body)
            add("")
            add("IMAGE: " + (image or "(none - post it as text)"))
            add(THIN)

    add("")
    add(RULE)
    add("Everyday Black Friday - blackfridaydealseveryday.com")
    add("Built " + dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        + " from data/briefing.json")
    add("Prices were correct when written and change without notice.")
    add(RULE)

    return "\n".join(lines) + "\n"


def main() -> None:
    text = build()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    posts = text.count("\nPOST:\n")
    print(f"posts feed: {posts} posts -> {OUT.relative_to(ROOT)} ({len(text)} bytes)")


if __name__ == "__main__":
    main()
