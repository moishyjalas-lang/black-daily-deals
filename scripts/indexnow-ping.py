#!/usr/bin/env python3
"""Tell Bing, Yandex, Seznam, Naver and Yep which pages changed.

WHY THIS EXISTS
---------------
A new site's real problem is not that search engines cannot find it. It is that
they have no reason to come back often. Waiting to be re-crawled can take weeks.
IndexNow is a free, open protocol that inverts that: one HTTP POST says "these
URLs changed, come look". Microsoft, Yandex, Seznam, Naver and Yep all consume
the same feed, so a single call reaches five indexes.

Google is NOT a participant. Nothing here affects Google. Google is reached
through the sitemap and ordinary crawling. This is specifically about the other
half of the search world -- which matters more than it sounds, because Bing's
index is what answers Copilot and most of DuckDuckGo.

WHAT IT WILL NOT DO
-------------------
Bing is explicit that IndexNow does not guarantee crawling or indexing, that
resubmitting unchanged URLs is misuse, and that the crawls it triggers count
against the site's normal crawl quota. So this script submits a URL only when
that URL is genuinely new or genuinely changed. A 200 response means only that
the endpoint received the list -- never that anything was indexed. Do not read
a 200 here as a result.

HOW "CHANGED" IS DECIDED
------------------------
The sitemap already carries a <lastmod> per URL. This stores a fingerprint of
(url, lastmod) from the previous run in data/indexnow-state.json and submits:

  * URLs present now but absent last time        -> new
  * URLs whose lastmod moved                     -> changed
  * URLs absent now but present last time        -> gone (worth a look, so the
                                                    engine sees the 404 or the
                                                    noindex and drops it)

Everything else is left alone, deliberately.

The key is public on purpose. Ownership is proved by hosting the key at
/<key>.txt, so the key is not a secret and belongs in this repository. There is
nothing to leak and nothing to rotate.

USAGE
    python3 scripts/indexnow-ping.py            # submit what changed
    python3 scripts/indexnow-ping.py --dry-run  # show what would be submitted
    python3 scripts/indexnow-ping.py --all      # submit every indexable URL
                                                # (first run / after a reset)
"""
from __future__ import annotations

import json
import pathlib
import re
import sys
import urllib.error
import urllib.request

import sys as _sys
import pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent))
from site_config import ORIGIN  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
SITEMAP = ROOT / "sitemap.xml"
STATE = ROOT / "data" / "indexnow-state.json"
# Derived from site.canonical_origin, never written out. IndexNow returns
# 422 when a submitted URL does not belong to the declared host, so a
# stale value here does not warn -- it rejects every URL in the batch.
# This was hardcoded as the bare apex and survived the move to www
# precisely because it has no https:// in front of it, which is what
# every check was grepping for.
HOST = ORIGIN.split("://", 1)[-1]
ENDPOINT = "https://api.indexnow.org/IndexNow"

# A single POST may carry up to 10,000 URLs.
BATCH = 10_000

# Submitting the whole site every time is the one thing Bing asks you not to do.
# If a build ever changes more URLs than this, that is a build bug (a stamp
# moving on every page, say), not real news, so stop rather than spam.
SANITY_LIMIT = 2_500


def find_key() -> str | None:
    """The key file is the one at the site root whose name matches its contents."""
    for f in sorted(ROOT.glob("*.txt")):
        stem = f.stem
        if not re.fullmatch(r"[0-9a-zA-Z-]{8,128}", stem):
            continue
        try:
            if f.read_text(encoding="utf-8").strip() == stem:
                return stem
        except OSError:
            continue
    return None


def _urls_from(xml: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for block in re.findall(r"<url>(.*?)</url>", xml, re.S):
        loc = re.search(r"<loc>\s*([^<\s]+)\s*</loc>", block)
        if not loc:
            continue
        mod = re.search(r"<lastmod>\s*([^<\s]+)\s*</lastmod>", block)
        out[loc.group(1)] = mod.group(1) if mod else ""
    return out


def read_sitemap() -> dict[str, str]:
    """url -> lastmod, following a sitemap index down to its children.

    sitemap.xml is an index, not a url list, so the URLs live one level down in
    sitemap-main.xml / sitemap-guides.xml / sitemap-deals.xml. Children are read
    from disk rather than fetched, so this works before a deploy.
    """
    if not SITEMAP.exists():
        return {}
    xml = SITEMAP.read_text(encoding="utf-8", errors="ignore")

    if "<sitemapindex" in xml:
        out: dict[str, str] = {}
        children = re.findall(r"<sitemap>.*?<loc>\s*([^<\s]+)\s*</loc>.*?</sitemap>",
                              xml, re.S)
        for child_url in children:
            name = child_url.rsplit("/", 1)[-1]
            f = ROOT / name
            if not f.exists():
                print(f"  child sitemap missing on disk, skipped: {name}")
                continue
            found = _urls_from(f.read_text(encoding="utf-8", errors="ignore"))
            print(f"  {name}: {len(found)} URLs")
            out.update(found)
        return out

    return _urls_from(xml)


def load_state() -> dict[str, str]:
    if not STATE.exists():
        return {}
    try:
        data = json.loads(STATE.read_text(encoding="utf-8"))
        return data.get("urls", {}) if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(urls: dict[str, str]) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(
        json.dumps({"urls": urls}, indent=0, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def submit(key: str, urls: list[str]) -> bool:
    """POST one batch. Returns True when the endpoint accepted the list."""
    payload = json.dumps(
        {"host": HOST, "key": key, "keyLocation": f"https://{HOST}/{key}.txt",
         "urlList": urls}
    ).encode("utf-8")
    req = urllib.request.Request(
        ENDPOINT, data=payload,
        headers={"Content-Type": "application/json; charset=utf-8"},
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            code = r.status
    except urllib.error.HTTPError as e:
        code = e.code
    except Exception as e:                                   # network, DNS, TLS
        print(f"  could not reach IndexNow: {e}")
        return False

    # 200 accepted. 202 accepted, key validation pending. Both are fine.
    if code in (200, 202):
        print(f"  HTTP {code} -- {len(urls)} URL(s) accepted for crawling")
        return True
    meaning = {
        400: "bad request (malformed URL list)",
        403: "key not accepted yet. If the key file was published in the\n              last minute or two this is normal -- IndexNow has to fetch\n              and validate it first. Check it is live at the keyLocation,\n              then run again.",
        422: "a URL did not belong to this host, or the key did not match",
        429: "too many requests -- backing off",
    }.get(code, "unexpected response")
    print(f"  HTTP {code} -- {meaning}. Nothing was submitted.")
    return False


def main() -> int:
    dry = "--dry-run" in sys.argv
    every = "--all" in sys.argv

    key = find_key()
    if not key:
        print("No IndexNow key file found at the site root.")
        print("Create one: a file <key>.txt whose contents are exactly <key>.")
        return 1
    print(f"IndexNow key: {key}")

    now = read_sitemap()
    if not now:
        print("sitemap.xml has no URLs. Nothing to do.")
        return 1
    print(f"sitemap: {len(now)} URLs")

    if every:
        changed = sorted(now)
        print(f"--all: submitting every one of {len(changed)} URLs")
    else:
        before = load_state()
        new = [u for u in now if u not in before]
        moved = [u for u in now if u in before and before[u] != now[u]]
        gone = [u for u in before if u not in now]
        changed = sorted(set(new) | set(moved) | set(gone))
        print(f"  new: {len(new)}   changed: {len(moved)}   gone: {len(gone)}")
        if not before:
            print("  (no previous state -- treating every URL as new)")

    if not changed:
        print("Nothing changed since the last run. Submitting nothing, by design.")
        return 0

    # The sanity limit used to mean "refuse, and do not save state". That is a
    # one-way trap, and on 7 Dec 2026 the site was caught in it: 4,019 URLs
    # over the limit, refused, state unsaved -- so the next run saw the same
    # 4,019 plus whatever moved since, refused again, and grew. Once over the
    # line it could never get back under it, and nothing was submitted to any
    # search engine for as long as that lasted.
    #
    # The guard's intent was right: a build stamp moving on every page is not
    # news and should not be announced. But that case has a signature, and it
    # is not merely "a lot of URLs". A stamp sweep touches almost everything
    # already known and brings almost nothing new. Real growth brings new URLs.
    # So test for the signature rather than the volume, and in BOTH outcomes
    # save state, so the count cannot accumulate into a permanent block.
    if not every and len(changed) > SANITY_LIMIT:
        known = len(before) or 1
        sweep = len(moved) > 0.90 * known and len(new) < 0.05 * len(changed)
        if sweep:
            print(f"\n{len(changed)} URLs changed, but {len(moved)} of them are pages")
            print(f"already known and only {len(new)} are new. That is the signature of")
            print("a build stamp moving on every page, not of real news.")
            print("Submitting nothing -- but saving state, so this cannot pile up")
            print("into a backlog that never clears.")
            save_state(now)
            return 0
        print(f"\n{len(changed)} URLs changed, over the {SANITY_LIMIT} soft limit,")
        print(f"but {len(new)} are new pages and only {len(moved)} are re-stamps, so")
        print("this is real growth rather than a sweep. Submitting all of it.")

    if dry:
        print(f"\n--dry-run: would submit {len(changed)} URL(s). First 10:")
        for u in changed[:10]:
            print(f"  {u}")
        return 0

    ok = True
    for i in range(0, len(changed), BATCH):
        batch = changed[i : i + BATCH]
        print(f"submitting {len(batch)} URL(s)...")
        if not submit(key, batch):
            ok = False

    if ok:
        save_state(now)
        print("\nState saved. Next run submits only what moves after this.")
    else:
        print("\nSubmission failed, so state was NOT saved -- the next run will")
        print("retry the same URLs rather than silently skipping them.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
