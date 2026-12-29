#!/usr/bin/env python3
"""
Keep a page alive when a deal ends.

build-deal-pages.py wipes deal/ and rebuilds it from the current catalog, so
the moment a product drops out of a feed its page disappears. That is wrong in
three ways at once:

  * every post we ever published pointing at it becomes a dead link
  * Google has the URL indexed and starts reporting mass 404s
  * a shopper who saved the page gets nothing, not even an explanation

389 pages went that way in two days before this was caught.

So: remember every deal page we have ever published, and when the product is
gone, leave a short honest page at the same URL saying the deal has ended, with
a way back into live deals. No price is shown -- a stale price is worse than
no price.

  python3 scripts/build-ended-pages.py           # after build-deal-pages.py
  python3 scripts/build-ended-pages.py --recover # also mine git for pages
                                                 # already deleted
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import pathlib
# This module is also loaded by path from build-sitemap.py and
# check-links.py, where scripts/ is not on sys.path, so put it there.
import sys as _sys
_sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import published_outward  # noqa: E402
from pathlib import Path

import sys
import pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from site_config import ORIGIN  # noqa: E402
from safe_write import write_json_stable  # noqa: E402
# "What kind of thing is this", from the title alone -- the same classifier
# stamp-types.py and build-amazon-types.py use, so an ended page offers the
# same type a live shelf would.
import product_types as pt  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "deal"
CATALOG = ROOT / "data" / "catalog.json"
ARCHIVE = ROOT / "data" / "ended-deals.json"
SITE = ORIGIN
ID_RE = re.compile(r"^(?P<slug>.+)-(?P<id>[a-z0-9]+)$")
HISTORY = ROOT / "data" / "price-history.json"

# ---------------------------------------------------------------------------
# WHICH ENDED DEALS KEEP A PAGE
#
# This archive was built after "389 pages went that way in two days" -- indexed
# URLs going dark and a visitor concluding the site did not exist. That was the
# right call for pages Google was actively sending people to.
#
# It is the wrong call for all 6,300 of them. Checked 6 Dec 2026: 119 carry
# recorded price history, 6,189 carry nothing but the words "this deal has
# ended". Google's thin-affiliation policy describes that second group exactly,
# and a site that is mostly empty pages is judged on the average.
#
# So the rule is now: an ended deal keeps its page only if we have something of
# our own to say about it -- a recorded price history. Everything else is
# removed, and the address returns a real 404, which is what tells Google to
# drop it. 404.html detects a /deal/ path and says "This deal is used up"
# rather than a bare error, so a person who still arrives is looked after.
#
# The 119 are not really dead deals: they are the first product records, and
# they are what the site should eventually be built around.
# ---------------------------------------------------------------------------
HISTORY_DAYS = 14
_HIST = None


def _history():
    global _HIST
    if _HIST is None:
        try:
            raw = json.loads(HISTORY.read_text(encoding="utf-8"))
            _HIST = raw.get("products", raw) if isinstance(raw, dict) else {}
        except Exception:
            _HIST = {}          # unreadable: keep every page, never mass-delete
    return _HIST


def worth_keeping(did) -> bool:
    """True when we hold price data of our own for this product, OR when we
    have published this deal off the site."""
    # Published off-site beats every other consideration. A pin, a post or a
    # feed entry is a promise to someone outside, and it does not expire when
    # our price history happens to be thin. Checked first and deliberately
    # before the history file, so a missing history file cannot change it.
    if published_outward.was_published(did):
        return True
    if not _history():
        return True             # no history file -> keep everything, fail safe
    rec = _history().get(str(did))
    if not rec:
        return False
    if len(rec.get("points") or []) >= 2:
        return True
    try:
        first = dt.datetime.fromisoformat(rec["first"]).date()
        return (dt.datetime.now(dt.timezone.utc).date() - first).days >= HISTORY_DAYS
    except Exception:
        return False


_known_ids = None


def _ids():
    """Every product id we know of, live or ended."""
    global _known_ids
    if _known_ids is None:
        ids = set()
        try:
            cat = json.loads((ROOT / "data" / "catalog.json").read_text(
                encoding="utf-8"))
            ids |= {str(p.get("id")) for p in cat if p.get("id")}
        except Exception:
            pass
        try:
            arch = json.loads(ARCHIVE.read_text(encoding="utf-8"))
            ids |= {str(e.get("id")) for e in arch.get("ended", [])
                    if e.get("id")}
        except Exception:
            pass
        _known_ids = ids
    return _known_ids


def deal_id_from_path(path) -> str | None:
    """The product id out of a deal page filename.

    build-deal-pages.py writes "{slug(title)}-{id}.html" and pastes the id in
    raw -- and ids are not always digits on the end. Real examples that broke
    a regex written for this: "m5357356-rs7", "a1800124", "414768156". A
    pattern that reads the trailing token gets those wrong, silently, and a
    wrong id means worth_keeping() answers about the wrong product.

    So match against ids we actually know, longest first, instead of guessing
    at the shape of one.
    """
    stem = pathlib.Path(path).stem
    known = _ids()
    best = None
    for i in known:
        if stem.endswith("-" + i) and (best is None or len(i) > len(best)):
            best = i
    return best


def is_ended_stub(path) -> bool:
    """Only ever delete a page this script itself wrote. A live deal page has
    no noindex; an ended stub always does. Checked before every unlink."""
    try:
        return 'content="noindex,follow"' in path.read_text(
            encoding="utf-8", errors="replace")
    except Exception:
        return False


def read_archive() -> dict:
    if not ARCHIVE.exists():
        return {}
    try:
        d = json.loads(ARCHIVE.read_text())
    except Exception:
        return {}
    # entries from the first version of check-dead-deals.py carry only an id.
    # They cannot render a page, so drop them: the git recovery below refills
    # them with a filename and a real title.
    out = {}
    for e in d.get("ended", []):
        if not (e.get("id") and e.get("file")):
            continue
        # Clean a title polluted by the repeating-suffix bug. The archive is
        # rewritten at the end of main(), so this heals the stored copy too.
        if e.get("title"):
            e["title"] = strip_ended_suffix(e["title"])
        out[e["id"]] = e
    return out


ENDED_SUFFIX_RE = re.compile(r"(?:\s*[-–—]\s*deal ended)+\s*$", re.I)


def strip_ended_suffix(t: str) -> str:
    """Remove every trailing "- deal ended" PAGE has already added.

    PAGE writes "<title>{title} - deal ended | Everyday Black Friday</title>".
    scan_live_pages() then reads that same file back on the next run to
    remember the title before build-deal-pages.py wipes deal/, and the result
    is stored in data/ended-deals.json. title_from_html() used to strip only
    the " | Everyday Black Friday" tail, so the "- deal ended" part survived
    into the stored title and PAGE appended a second one, then a third.

    Measured 15 Dec 2026 before this fix: of 2,580 ended stubs on disk, 471
    carried "deal ended" six times in the title and the worst carried it 145
    times. It grew by one every refresh, so it was unbounded.

    Applied on both read paths -- here and when the archive is loaded -- so a
    title already polluted is cleaned the next time it is read, with no
    one-time migration. The anchored, repeating pattern only ever matches the
    tail PAGE wrote, so a product genuinely called "... deal ended" mid-title
    keeps its name.
    """
    return ENDED_SUFFIX_RE.sub("", t).strip()


def title_from_html(html: str) -> str:
    m = re.search(r"<title>(.*?)</title>", html, re.S | re.I)
    if not m:
        return ""
    t = re.sub(r"\s+", " ", m.group(1)).strip()
    for tail in (" | Everyday Black Friday", " - Everyday Black Friday"):
        if t.endswith(tail):
            t = t[: -len(tail)]
    return strip_ended_suffix(t)


def scan_live_pages() -> dict:
    """Pages on disk right now, so we remember them before the next wipe."""
    found = {}
    if not OUT.exists():
        return found
    for f in OUT.glob("*.html"):
        m = ID_RE.match(f.stem)
        if not m:
            continue
        found[m.group("id")] = {
            "id": m.group("id"),
            "file": f.name,
            "title": title_from_html(f.read_text(errors="ignore")) or m.group("slug").replace("-", " "),
        }
    return found


def recover_from_git() -> dict:
    """Pages already deleted. Their last version is still in git history."""
    out = {}
    paths = subprocess.run(
        ["git", "log", "--diff-filter=D", "--name-only", "--format=%H", "--", "deal/"],
        cwd=ROOT, capture_output=True, text=True).stdout.splitlines()

    commit = None
    seen = set()
    for line in paths:
        line = line.strip()
        if not line:
            continue
        if re.fullmatch(r"[0-9a-f]{40}", line):
            commit = line
            continue
        if not line.startswith("deal/") or line in seen or not commit:
            continue
        seen.add(line)
        stem = Path(line).stem
        m = ID_RE.match(stem)
        if not m:
            continue
        did = m.group("id")
        if did in out:
            continue
        # the version just before the delete still has the real title
        html = subprocess.run(["git", "show", f"{commit}^:{line}"],
                              cwd=ROOT, capture_output=True, text=True).stdout
        out[did] = {
            "id": did,
            "file": Path(line).name,
            "title": title_from_html(html) or m.group("slug").replace("-", " "),
        }
    return out


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} — deal ended | Everyday Black Friday</title>
<meta name="robots" content="noindex,follow">
<!-- No canonical here, deliberately. Until 6 Dec 2026 this page carried
     noindex AND rel=canonical pointing at the homepage. John Mueller:
     "You shouldn't mix noindex and rel=canonical as they're very
     contradictory pieces of information for us." noindex says do not
     index this; a canonical to the homepage says index that instead and
     treat this as a duplicate of it -- which it is not. Thousands of
     unrelated ended products all claiming to duplicate the homepage is
     also a poor duplicate claim in its own right.
     A noindex page needs no canonical. One clear signal is better than
     two that disagree. -->
<meta name="description" content="This deal has ended. See today's live deals at Everyday Black Friday.">
<style>
 :root{{--bg:#0f0c08;--gold:#d5a047;--soft:#a87e38;--ink:#e8e0d2;--mut:#968f7e;--line:#2a2219}}
 *{{box-sizing:border-box}}
 body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 'DM Sans',system-ui,sans-serif}}
 .wrap{{max-width:620px;margin:0 auto;padding:40px 20px}}
 a{{color:var(--gold)}}
 .logo{{width:52px;height:52px;border-radius:13px;display:block;margin-bottom:22px}}
 h1{{font-size:23px;line-height:1.3;margin:0 0 6px}}
 .prod{{color:var(--mut);font-size:15px;margin:0 0 26px}}
 .box{{border:1px solid #6d4b2b;border-radius:12px;padding:15px 17px;color:#d58a47;font-weight:600;margin-bottom:26px}}
 .btn{{display:inline-block;background:var(--gold);color:#120f0a;font-weight:700;text-decoration:none;border-radius:10px;padding:12px 20px;margin-right:10px}}
 .alt{{display:inline-block;border:1px solid var(--line);color:var(--ink);text-decoration:none;border-radius:10px;padding:12px 20px}}
 footer{{margin-top:40px;padding-top:18px;border-top:1px solid var(--line);color:var(--mut);font-size:13px}}
</style>
</head>
<body data-ptype="{ptype}">
<div class="wrap">
  <a href="{site}/"><img class="logo" src="/assets/logo-ebf-128.png" alt="Everyday Black Friday"></a>
  <h1>This deal has ended</h1>
  <p class="prod">{title}</p>
  <div class="box">The store no longer lists this one, so we have taken the price down rather than show you something that is no longer true.</div>
  <p>
    <a class="btn" href="/">See today's deals</a>
    <a class="alt" href="/categories">Browse categories</a>
  </p>

  <!-- MJ, 24 Dec: "they don't get a 404. They see 'this one's gone, here are
       similar deals on sale now.' Then they stay on the site instead of
       leaving."

       The page was already honest and already answered 200 rather than 404 --
       but it was a dead end: zero cards and four links. This fills it with
       live deals of the SAME TYPE, classified from the product's own title,
       using the block already built for the type pages. If the feed is silent
       the section removes itself and this is the plain page it was. -->
  <section class="section type-amazon" id="type-amazon" hidden>
    <h2 class="type-amazon-head">Still on sale</h2>
    <p class="type-amazon-sub">Live prices, checked as this page opened.</p>
    <div id="type-amazon-body"></div>
  </section>

  <footer>
    &copy; 2026 Everyday Black Friday. As an Amazon Associate and affiliate partner, we may earn a
    commission when you buy through our links — at no extra cost to you.
  </footer>
</div>
<!-- Consent gate. Loads Google Analytics only if the visitor allows it. -->
<script defer src="/js/cookie-consent.js?v=8da3086f"></script>
<script defer src="/js/tracemark-notice.js?v=862e7e42"></script>
<script defer src="/js/signin-extras.js?v=55fab4be"></script>
<link rel="stylesheet" href="/css/ebf-card.css?v=8b9e1094">
<script defer src="/js/ebf-card.js?v=3806c9b0"></script>
<script defer src="/js/keep-fresh.js?v=9e7865bb"></script><script src="/js/deal-timer.js?v=41437134" defer></script>
<script defer src="/js/amazon-feed.js?v=1c9a7dae"></script>
<script defer src="/js/type-amazon.js?v=f3a8429e"></script>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--recover", action="store_true",
                    help="also mine git history for pages already deleted")
    args = ap.parse_args()

    live_ids = {str(i.get("id")) for i in json.loads(CATALOG.read_text())}
    archive = read_archive()

    known = scan_live_pages()
    if args.recover:
        rec = recover_from_git()
        print(f"recovered {len(rec)} deleted page names from git history")
        for k, v in rec.items():
            known.setdefault(k, v)

    today = dt.date.today().isoformat()
    for did, info in known.items():
        if did in live_ids:
            archive.pop(did, None)        # it came back: let the real page win
            continue
        e = archive.get(did, {})
        archive[did] = {
            "id": did,
            "file": info["file"],
            "title": info["title"],
            "noticed_at": e.get("noticed_at", today),
        }

    OUT.mkdir(parents=True, exist_ok=True)
    written = removed = kept = repaired = 0
    for did, e in archive.items():
        if did in live_ids:
            continue
        p = OUT / e["file"]
        if worth_keeping(did):
            kept += 1
            # Classify the product's own title so the page can offer live
            # deals of the same TYPE rather than a generic "browse" link.
            # The record keeps only id, file, title and noticed_at, so the
            # title is all there is to go on -- which is enough, because it
            # is what the type classifier reads anyway.
            ptype = ""
            try:
                got = pt.classify_type(e["title"], None, None, None)
                if got and got.get("type"):
                    ptype = got["type"]
            except Exception:                       # noqa: BLE001
                ptype = ""
            want = PAGE.format(title=e["title"], site=SITE, ptype=ptype)
            if not p.exists():
                p.write_text(want, encoding="utf-8")
                written += 1
            elif is_ended_stub(p) and p.read_text(
                    encoding="utf-8", errors="replace") != want:
                # Repair a stub this script wrote earlier whose title carries
                # the repeating "- deal ended" suffix. Guarded by
                # is_ended_stub so a live deal page is never overwritten, and
                # by the content comparison so an unchanged stub is not
                # rewritten on every run.
                p.write_text(want, encoding="utf-8")
                repaired += 1
        elif p.exists() and is_ended_stub(p):
            p.unlink()                    # 404 from here on; see the note above
            removed += 1

    # write_json_stable: rebuilt every run, and the only thing that
    # changed between most runs was its timestamp -- a rebase conflict
    # waiting for two jobs to overlap. See scripts/safe_write.py; that
    # is what killed the Rakuten run on 22 Dec, on a field nothing reads.
    write_json_stable(ARCHIVE, {
        "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "live": len(live_ids),
        "ended": sorted(
            [e for i, e in archive.items() if i not in live_ids],
            key=lambda x: x["noticed_at"], reverse=True),
    })

    print(f"live deals: {len(live_ids)} | ended with history kept: {kept} "
          f"(new pages {written}, titles repaired {repaired}) "
          f"| ended without history removed: {removed} "
          f"| archive: {sum(1 for i in archive if i not in live_ids)}")


if __name__ == "__main__":
    main()
