#!/usr/bin/env python3
"""A permanent record of every deal we have published OFF this site.

Why this exists
---------------
On 14 Dec 2026 Search Console reported mass 404s. The cause was that
build-sitemap.py advertised deal URLs that build-ended-pages.py had already
decided to delete. That was fixed by making the sitemap obey the same keep
rule.

Auditing for the same mistake elsewhere found it again, in a worse place.
build-feeds.py and build-pinterest-feeds.py publish deal URLs to third
parties, and neither knew the keep rule either. Measured that day:

    feeds/deals.xml  (RSS)      100 deal URLs,  47 would 404  (47%)
    feeds/deals.json            100 deal URLs,  47 would 404  (47%)
    feeds/pinterest/*.xml        63 deal URLs,  13 would 404  (21%)

A sitemap entry is a suggestion Google forgets. A Pinterest pin is permanent.
When the deal ends and the page is deleted, that pin points at nothing for as
long as the pin exists, and the platform notices which accounts send people to
dead ends.

The fix is the opposite of the sitemap fix
------------------------------------------
For the sitemap the answer was to publish fewer URLs, because Google indexes
slowly and an ephemeral deal is never worth indexing. Here that answer would
be wrong: posting fresh deals is the entire point of the site. Filtering them
out would leave nothing to post.

So instead of not publishing them, we commit to them. Anything that leaves
this site gets written down here, permanently, and worth_keeping() in
build-ended-pages.py treats being in this file as reason enough to leave a
page at that URL forever. The visitor following an old pin lands on "this deal
has ended" plus live deals in the same department, instead of a 404.

Cost of that promise, measured before making it: an ended-deal stub is about
3 KB. The repo already carries thousands of live deal pages at roughly 14 KB
each. Keeping a stub for everything we ever post is not a meaningful cost.

This file is append-only on purpose. The feed ledger in build-feeds.py drops
products that leave the catalogue so it cannot grow without limit -- correct
for its job, and exactly the wrong behaviour here. A promise we made to the
outside world does not expire because our catalogue moved on.
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
RECORD = ROOT / "data" / "published-outward.json"

_cache: dict | None = None


def _load() -> dict:
    global _cache
    if _cache is None:
        try:
            d = json.loads(RECORD.read_text(encoding="utf-8"))
            _cache = d.get("published", {}) if isinstance(d, dict) else {}
        except (OSError, json.JSONDecodeError):
            _cache = {}
    return _cache


def was_published(did) -> bool:
    """True if this deal has ever gone out in a feed or a post."""
    return str(did) in _load()


def count() -> int:
    return len(_load())


def record(ids, channel: str) -> int:
    """Write down deal ids now leaving the site. Returns how many are new.

    Existing entries are never overwritten: the date we first promised a URL
    to the outside world is the date that matters, not the most recent time
    the same deal happened to resurface in a feed.
    """
    known = _load()
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    added = 0
    for did in ids:
        key = str(did)
        if not key or key == "None":
            continue
        if key not in known:
            known[key] = {"first": today, "via": channel}
            added += 1
    if added:
        RECORD.parent.mkdir(parents=True, exist_ok=True)
        RECORD.write_text(
            json.dumps({
                "note": "Append-only. Every deal id here was published off "
                        "this site, so build-ended-pages.py must leave a page "
                        "at its URL forever. See scripts/published_outward.py.",
                "published": known,
            }, indent=0, sort_keys=True) + "\n",
            encoding="utf-8")
    return added
