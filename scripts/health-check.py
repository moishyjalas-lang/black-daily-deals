#!/usr/bin/env python3
"""Daily self-check for blackfridaydealseveryday.com.

Written 26 Nov 2026, after a week in which three separate faults sat on the
live site unnoticed because nothing was watching:

  1. Every Amazon link carried a tracking ID that was not on the Associates
     account, so Amazon counted zero clicks for a week.
  2. Every unknown URL answered HTTP 200 with the homepage, so Google crawled
     an imaginary mirror of the site under /functions/v1/.
  3. Six affiliate anchors in shared.js carried rel="noreferrer", which strips
     the Referer header attribution is built on.

Each of those was invisible in a browser and obvious to a script. This is that
script. It checks the LIVE site, not the repo, because the repo being right is
not the thing that earns money.

Run:  python3 scripts/health-check.py
Exit: 0 all passed, 1 something is wrong.
"""

import ast
import glob
import os
import hashlib
import json
import pathlib
import random
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from site_config import ORIGIN  # noqa: E402

SITE = ORIGIN
ROOT = pathlib.Path(__file__).resolve().parent.parent
TIMEOUT = 30

# Changes every run, so the CDN can never hand this check a cached copy.
CACHE_BUST = f"{int(time.time())}-{random.randrange(1 << 30)}"

def tracked_files() -> list[pathlib.Path]:
    """Files git actually tracks - the only ones that reach the public repo.

    The first run of this check flagged the Rakuten password and the VAPID key
    inside .governor/subagents/*.md. Those are the governor plugin's local logs
    and .governor/.gitignore excludes all of them, so nothing was ever pushed.
    Scanning the working tree answered the wrong question; this answers
    "what is public".
    """
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT,
                             capture_output=True, text=True, timeout=60, check=True)
        return [ROOT / n for n in out.stdout.split("\0") if n]
    except Exception:                                         # noqa: BLE001
        return [f for f in ROOT.rglob("*")
                if f.is_file() and ".git" not in f.parts and ".governor" not in f.parts]


failures: list[str] = []
warnings: list[str] = []
passes = 0


def check(name: str, ok: bool, detail: str = "") -> bool:
    global passes
    if ok:
        passes += 1
        print(f"  pass  {name}")
    else:
        failures.append(f"{name}: {detail}")
        print(f"  FAIL  {name}  {detail}")
    return ok


def warn(name: str, detail: str) -> None:
    warnings.append(f"{name}: {detail}")
    print(f"  warn  {name}  {detail}")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Report the redirect instead of following it.

    urlopen follows redirects by default, which made the first version of check
    [9] chase a 301 all the way to the homepage and then report HTTP 200 -- it
    announced seven files were public when curl showed all seven correctly
    blocked. When the question is "what does this URL answer", the answer is
    the 301 itself.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_opener_follow = urllib.request.build_opener()
_opener_keep = urllib.request.build_opener(_NoRedirect)


def fetch(path: str, cache_bust: bool = True, follow: bool = True) -> tuple[int, str]:
    """Return (status, body). A 404 or a 301 is a real answer here, not an error."""
    url = path if path.startswith("http") else SITE + path
    if cache_bust:
        # Unique per run. A fixed token is one cacheable URL to Cloudflare,
        # which means this check can be served a copy of the site from hours
        # ago and report it as live. See content-check.py for where that bit.
        url += ("&" if "?" in url else "?") + "hc=" + CACHE_BUST
    req = urllib.request.Request(url, headers={"User-Agent": "EBF-health-check"})
    opener = _opener_follow if follow else _opener_keep
    try:
        with opener.open(req, timeout=TIMEOUT) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:                                    # noqa: BLE001
        return 0, f"{type(e).__name__}: {e}"


# ---------------------------------------------------------------- 1. the tag
def check_amazon_tag() -> None:
    print("\n[1] Amazon tracking ID")
    cfg_path = ROOT / "data" / "config.json"
    cfg = json.loads(cfg_path.read_text())
    site = cfg.get("site", {})
    expected = site.get("affiliate_tag", "")
    if not check("a tag is configured", bool(expected), "data/config.json has no site.affiliate_tag"):
        return
    print(f"        expected: {expected}")

    # Internal consistency: no other Amazon tag may appear anywhere in the repo.
    pat = re.compile(r"tag=([A-Za-z0-9_-]+-\d{2})\b")
    strays: dict[str, list[str]] = {}
    for f in tracked_files():
        if not f.is_file() or "__pycache__" in f.parts:
            continue
        if f.suffix not in {".html", ".js", ".json", ".py", ".md", ".txt", ".xml"}:
            continue
        if f.name == "health-check.py":
            continue
        try:
            text = f.read_text(errors="ignore")
        except Exception:                                     # noqa: BLE001
            continue
        for tag in set(pat.findall(text)):
            if tag != expected:
                strays.setdefault(tag, []).append(str(f.relative_to(ROOT)))
    check("no other Amazon tag in the repo", not strays,
          "; ".join(f"{t} in {', '.join(sorted(v)[:4])}" for t, v in strays.items()))

    # The live site is what actually matters.
    for data_file in ("data/amazon-partners.json", "data/amazon-picks.json",
                      "data/amazon-categories.json"):
        status, body = fetch("/" + data_file)
        if status != 200:
            check(f"live {data_file} reachable", False, f"HTTP {status}")
            continue
        found = set(pat.findall(body))
        check(f"live {data_file} uses only {expected}",
              found in ({expected}, set()),
              f"found {sorted(found - {expected})}")

    verified = site.get("affiliate_tag_verified_against_account")
    if not verified:
        warn("tag verified against the Associates account",
             "data/config.json has no site.affiliate_tag_verified_against_account date - "
             "a tag can be perfectly consistent everywhere and still be the wrong "
             "account, which is exactly what happened on 19-26 Nov 2026")
    else:
        print(f"        last verified against the account: {verified}")


# -------------------------------------------------------- 2. unknown URLs 404
def check_unknown_urls_404() -> None:
    print("\n[2] Unknown URLs must not answer 200")
    for path in ("/this-page-does-not-exist-health-check",
                 "/wp-admin/",
                 "/deals/nonexistent-thing"):
        status, _ = fetch(path)
        check(f"404 for {path}", status == 404, f"got HTTP {status}")

    # Google indexed phantom pages under /functions/ during the catch-all bug
    # and still serves them in results, so a real visitor arrives on one. They
    # must reach the homepage, not a dead end; the 301 also tells Google to
    # swap the phantom URL for the homepage. follow=False so we see the
    # redirect itself rather than the homepage's 200 at the end of it.
    for path in ("/functions/v1/sender-sync",
                 "/functions/v1/search.html?cat=travel"):
        status, _ = fetch(path, follow=False)
        check(f"301 to home for {path}", status == 301, f"got HTTP {status}")


# ------------------------------------------------------- 3. real pages are up
def check_real_pages() -> None:
    print("\n[3] Real pages and every sitemap URL")
    for path in ("/", "/search", "/categories", "/membership", "/alerts",
                 "/privacy", "/standards", "/guides/"):
        status, _ = fetch(path)
        check(f"200 for {path}", status == 200, f"got HTTP {status}")

    status, body = fetch("/sitemap.xml")
    if not check("sitemap.xml reachable", status == 200, f"HTTP {status}"):
        return
    urls = re.findall(r"<loc>([^<]+)</loc>", body)
    check("sitemap is not empty", bool(urls), "no <loc> entries")
    bad = []
    for u in urls:
        st, _ = fetch(u)
        if st != 200:
            bad.append(f"{u} -> {st}")
    check(f"all {len(urls)} sitemap URLs return 200", not bad, "; ".join(bad[:5]))


# ------------------------------------------------------------ 4. canonicals
def check_canonicals() -> None:
    print("\n[4] Canonical tags")
    for path, want in (("/", f"{SITE}/"),
                       ("/categories", f"{SITE}/categories"),
                       ("/search", f"{SITE}/search"),
                       ("/privacy", f"{SITE}/privacy")):
        status, body = fetch(path)
        if status != 200:
            check(f"canonical on {path}", False, f"HTTP {status}")
            continue
        m = re.search(r'<link[^>]+rel="canonical"[^>]+href="([^"]+)"', body)
        got = m.group(1) if m else "<none>"
        check(f"{path} self-canonicalises", got == want, f"points at {got}")

    # The 404 page must not claim to be a page.
    status, body = fetch("/this-page-does-not-exist-health-check")
    if status == 404:
        check("404 page carries noindex",
              bool(re.search(r'name="robots"[^>]+noindex', body)),
              "no noindex on the 404 page")
        check("404 page claims no canonical",
              'rel="canonical"' not in body,
              "the 404 page has a canonical tag")


# ------------------------------------------------- 5. affiliate link hygiene
def check_canonical_host() -> None:
    """Every file in the repo must name the configured host, not the other one.

    Both www and the bare domain serve this site, so the one that is not
    site.canonical_origin must appear nowhere as a self-link. A page whose
    canonical names one host, linked from a sitemap that names the other, is
    worse than either choice made consistently -- and it is a mistake that
    deploys silently, because every page still loads.

    This runs against the files on disk, so a half-finished host change fails
    here rather than reaching Google. scripts/set-canonical-host.py is the
    fix: it rewrites the hand-written pages, and a rebuild does the rest.
    """
    print("\n[4b] Canonical host is consistent")
    other = ("https://www.blackfridaydealseveryday.com"
             if "//www." not in SITE
             else "https://blackfridaydealseveryday.com")

    offenders = []
    # The first version of this check globbed only the obvious places and
    # passed while .well-known/tdmrep.json still named the old host -- the one
    # file whose whole purpose is to state a URL correctly. Data files and
    # dot-folders are in the list now.
    for pat in ("*.html", "deals/*/index.html", "deal/*.html", "guides/*.html",
                "robots.txt", "llms.txt", "_headers", "sitemap*.xml",
                ".well-known/*.json", "data/*.json", "functions/*.js",
                "js/*.js", "scripts/ebay-*.js", "scripts/ebay-*.txt"):
        for f in ROOT.glob(pat):
            try:
                body = f.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if other in body:
                offenders.append(f.relative_to(ROOT).as_posix())

    check(f"no file names {other}",
          not offenders,
          f"{len(offenders)} file(s) do, e.g. " + ", ".join(sorted(offenders)[:4]))

    # And the pages that carry a canonical must all agree with the setting.
    wrong = []
    for f in sorted(ROOT.glob("*.html")):
        body = f.read_text(encoding="utf-8", errors="ignore")
        m = re.search(r'<link[^>]+rel="canonical"[^>]+href="(https://[^"/]+)', body)
        if m and m.group(1) != SITE:
            wrong.append(f"{f.name} -> {m.group(1)}")
    check("hand-written pages canonicalise to the configured host",
          not wrong, "; ".join(wrong[:4]))

    # A BARE host, with no scheme in front of it, is the version that slips
    # through. indexnow-ping.py held `HOST = "blackfridaydealseveryday.com"`
    # and survived the move to www untouched by every check above, because
    # they all grep for "https://". IndexNow answers a mismatched host with
    # 422 for the whole batch, so that one line would have silently ended the
    # site's only route into Bing's index.
    bare = other.split("://", 1)[-1]
    allowed = {
        # states both hosts on purpose: it is the thing that rewrites them
        "scripts/set-canonical-host.py",
        "scripts/health-check.py",
        # the host it redirects FROM, which is the point of the file
        "functions/_middleware.js",
    }
    stragglers = []
    for pat in ("scripts/*.py", "scripts/*.js", "functions/*.js", "js/*.js"):
        for f in ROOT.glob(pat):
            rel = f.relative_to(ROOT).as_posix()
            if rel in allowed:
                continue
            body = f.read_text(encoding="utf-8", errors="ignore")
            for quote in ('"', "'"):
                if quote + bare in body:
                    stragglers.append(rel)
                    break
    check(f"no script hardcodes the bare host {bare}",
          not stragglers, ", ".join(sorted(set(stragglers))[:4]))


def check_affiliate_rel() -> None:
    print("\n[5] Affiliate link rel attributes")
    # Anchors built in shared.js render every product card on the site.
    src = (ROOT / "js" / "shared.js").read_text(errors="ignore")
    html_files = list(ROOT.glob("*.html")) + list((ROOT / "guides").glob("*.html"))
    blobs = [("js/shared.js", src)] + [
        (str(f.relative_to(ROOT)), f.read_text(errors="ignore")) for f in html_files
    ]
    # An opening <a> tag can span several lines (shared.js builds them from
    # concatenated strings), so match across newlines.
    anchor = re.compile(r"<a\b[^>]*?>", re.I | re.S)

    # Identify an affiliate link by where it POINTS, not by what it claims.
    # The old check read the rel attribute and skipped any anchor that did not
    # already say "sponsored" -- so a link missing the attribute entirely was
    # invisible to it. That is exactly the bug it existed to catch, and one
    # slipped through on index.html for weeks because of it.
    AFFILIATE_HREF = re.compile(
        r"affiliate_url"                      # the template variable
        r"|dpbolvw\.net|tkqlhce\.com"         # CJ click domains
        r"|anrdoezrs\.net|jdoqocy\.com|kqzyfj\.com"
        r"|linksynergy\.com"                  # Rakuten
        r"|amzn\.to|tag=[a-z0-9]+-20"         # Amazon
        r"|ebay\.us|rover\.ebay\.com",        # eBay Partner Network
        re.I,
    )

    missing_nofollow, has_noreferrer, unqualified = [], [], []
    total = 0
    for name, blob in blobs:
        for tag in anchor.findall(blob):
            if not AFFILIATE_HREF.search(tag):
                continue
            total += 1
            m = re.search(r'rel="([^"]*)"', tag, re.I)
            rels = m.group(1) if m else ""
            r = rels.lower()
            snippet = " ".join(tag.split())[:90]
            if "sponsored" not in r:
                unqualified.append(f'{name}: {snippet}')
                continue
            if "nofollow" not in r:
                missing_nofollow.append(f'{name}: rel="{rels}"')
            if "noreferrer" in r:
                has_noreferrer.append(f'{name}: rel="{rels}"')
    print(f"        {total} affiliate anchors found (matched by href, not by rel)")
    check("every affiliate link has rel=sponsored", not unqualified,
          "; ".join(unqualified[:4]) + "  (Google asks affiliates to qualify these)")
    check("every sponsored link also has nofollow", not missing_nofollow,
          "; ".join(missing_nofollow[:4]))
    check("no sponsored link has noreferrer", not has_noreferrer,
          "; ".join(has_noreferrer[:4]) + "  (it strips the Referer attribution needs)")


# --------------------------------------------------------- 6. secret leakage
def check_no_secrets() -> None:
    print("\n[6] Secrets must never be in this public repo (git-tracked files only)")
    # Hashes, not the secrets. A hash in a public repo gives nothing away.
    known = {
        "rakuten_ftp_password": "1f971facfd857146110331e0c69e379b3427a466d7e54ef8b028b8a5705b6a25",
        "vapid_private_key": "7b1673cf2f399e5c7b9fa47da50d98972d89fbee7e5cd3952ee0dce9f31df313",
    }
    token = re.compile(r"[A-Za-z0-9_\-]{20,}")
    leaked: list[str] = []
    patterned: list[str] = []
    bad_patterns = (re.compile(r"sb_secret_[A-Za-z0-9_\-]+"),
                    re.compile(r"service_role.{0,40}ey[A-Za-z0-9_\-]{20,}"))
    for f in tracked_files():
        if not f.is_file() or "__pycache__" in f.parts:
            continue
        if f.suffix not in {".html", ".js", ".json", ".py", ".md", ".txt", ".yml",
                            ".yaml", ".ts", ".sh", ".xml"}:
            continue
        if f.name == "health-check.py":
            continue
        try:
            text = f.read_text(errors="ignore")
        except Exception:                                     # noqa: BLE001
            continue
        rel = str(f.relative_to(ROOT))
        for t in set(token.findall(text)):
            h = hashlib.sha256(t.encode()).hexdigest()
            for label, want in known.items():
                if h == want:
                    leaked.append(f"{label} in {rel}")
        for p in bad_patterns:
            if p.search(text):
                patterned.append(rel)
    check("no known secret is committed", not leaked, "; ".join(sorted(set(leaked))))
    check("no service-role / secret key pattern", not patterned,
          "; ".join(sorted(set(patterned))[:4]))


# ----------------------------------------------------------- 7. data sanity
def check_data_files() -> None:
    print("\n[7] Live data files parse and are not empty")
    for name in ("data/amazon-partners.json", "data/ebay-picks.json",
                 "data/config.json", "data/departments.json",
                 "data/amazon-campaigns.json", "data/catalog.json",
                 "data/department-hubs.json"):
        status, body = fetch("/" + name)
        if status != 200:
            check(f"{name} reachable", False, f"HTTP {status}")
            continue
        try:
            obj = json.loads(body)
        except json.JSONDecodeError as e:
            check(f"{name} is valid JSON", False, str(e))
            continue
        if name == "data/ebay-picks.json":
            # Empty on purpose when no eBay listing was collected in the last
            # 7 days (scripts/promote-picks.py, MAX_AGE_DAYS): stale listings
            # are kept off the site rather than shown as "checked today".
            check(f"{name} parses as a list", isinstance(obj, list),
                  "expected a JSON list, got " + type(obj).__name__)
            continue
        check(f"{name} parses and has content", bool(obj),
              "parsed but empty")


def check_local_data_intact() -> None:
    """Every JSON file in data/ on disk must parse.

    Added 30 Nov 2026 after an import was interrupted mid-run. Nothing broke
    that time, but no script in this repo wrote atomically, so a kill a
    second later would have left a truncated catalogue that the next build
    would have shipped. scripts/safe_write.py stops that happening; this
    check is the belt to its braces, and it runs before anything is pushed.
    """
    print("\n[7b] Every data file on disk parses")
    here = pathlib.Path(__file__).resolve().parent.parent / "data"
    files = sorted(here.glob("*.json"))
    check("data/ has JSON files", bool(files), "none found")
    bad = []
    for f in files:
        try:
            json.loads(f.read_text(encoding="utf-8"))
        except Exception as e:
            bad.append(f"{f.name}: {str(e)[:60]}")
    check(f"all {len(files)} data files parse", not bad,
          "; ".join(bad[:3]))


def check_every_link_tracked() -> None:
    """Every affiliate link in our data must carry OUR tracking id.

    An untracked link still sells the product -- the shopper is served, the
    store is paid, and we earn nothing. A link carrying SOMEONE ELSE'S id is
    worse: we send the traffic and another publisher is paid for it. Neither
    shows up as an error anywhere, which is why this is checked rather than
    assumed.

    Written 30 Nov 2026 during the tracking audit. On Rakuten the id in the
    link is an encoded site id, not the raw SID, so the value below is ours
    (SID 4782524, site 622360): the feed files are named
    <advertiser>_4782524_mp.txt.gz and are served only to our own FTP login,
    so a link inside one is encoded for our account. If a future feed or a
    hand-made link ever carries a different id, this check fires -- that is
    the leak it exists to catch.

    No link is ever fetched. Fetching a CJ or Rakuten click URL registers a
    real click, and a click we did not earn is a false click on our record.
    """
    print("\n[7d] Every affiliate link is tracked to us")
    AMZ  = "everydaybl079-20"
    CJ   = "101933046"
    EBAY = "5339254662"
    RAK  = "AliXMDf02eI"
    CJ_HOSTS = ("dpbolvw.net", "tkqlhce.com", "anrdoezrs.net",
                "jdoqocy.com", "kqzyfj.com", "emjcd.com")
    bad, total = [], 0
    for f in sorted(glob.glob(str(ROOT / "data" / "*.json"))):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue                      # check_data_files owns parse errors
        items = d if isinstance(d, list) else (
            d.get("products") or d.get("items") or d.get("deals") or [])
        if not isinstance(items, list):
            continue
        for it in items:
            if not isinstance(it, dict):
                continue
            u = next((it[k] for k in ("url", "link", "affiliate_url", "buy_url")
                      if isinstance(it.get(k), str) and it[k].startswith("http")), None)
            if not u:
                continue
            name = os.path.basename(f)
            title = str(it.get("title") or it.get("name") or "?")[:40]
            if "amazon." in u:
                total += 1
                if ("tag=" + AMZ) not in u:
                    bad.append(f"{name}: Amazon link without our tag -- {title}")
            elif any(h in u for h in CJ_HOSTS):
                total += 1
                if CJ not in u:
                    bad.append(f"{name}: CJ link without PID {CJ} -- {title}")
            elif "ebay." in u:
                total += 1
                if ("campid=" + EBAY) not in u:
                    bad.append(f"{name}: eBay link without campid {EBAY} -- {title}")
            elif "linksynergy.com" in u:
                total += 1
                m = re.search(r"[?&]id=([^&]+)", u)
                if not m:
                    bad.append(f"{name}: Rakuten link with no id at all -- {title}")
                elif m.group(1) != RAK:
                    bad.append(f"{name}: Rakuten link carries id={m.group(1)}, "
                               f"not ours -- {title}")
    check(f"all {total} affiliate links carry our tracking", not bad,
          "; ".join(bad[:3]))


def check_scripts_resolve_helpers() -> None:
    """No script may call a shared helper it never imported.

    Added 30 Nov 2026 after a real break. The atomic-write change swapped
    `path.write_text(...)` for `write_text(path, ...)` in import-rakuten.py
    but the import line never landed. py_compile passed, because the name is
    only undefined at run time, and the nightly Rakuten refresh died with
    NameError: name 'write_text' is not defined.

    A syntax check is not a run check. This walks the AST instead and fails
    if a bare helper call has no matching import.
    """
    print("\n[7c] Scripts import the helpers they call")
    here = pathlib.Path(__file__).resolve().parent
    helpers = ("write_text", "write_json")
    bad = []
    checked = 0
    for f in sorted(here.glob("*.py")):
        if f.name == "safe_write.py":
            continue
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except SyntaxError as e:
            bad.append(f"{f.name}: will not parse ({e})")
            continue
        used, bound = set(), set()
        for n in ast.walk(tree):
            if isinstance(n, ast.Name):
                (used if isinstance(n.ctx, ast.Load) else bound).add(n.id)
            elif isinstance(n, (ast.Import, ast.ImportFrom)):
                for a in n.names:
                    bound.add((a.asname or a.name).split(".")[0])
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef,
                                ast.ClassDef)):
                bound.add(n.name)
        checked += 1
        for h in helpers:
            if h in used and h not in bound:
                bad.append(f"{f.name}: calls {h}() but never imports it")
    check(f"all {checked} scripts resolve their helpers", not bad,
          "; ".join(bad[:3]))


# -------------------------------------------- 8. the database's own Amazon tags
def check_db_tags() -> None:
    """The site renders the `deals` table live, so its tags matter as much as
    the JSON files'.

    On 26 Nov nine rows in that table still carried tag=blackdailydeals-20, the
    tracking ID from the project's first name. Seven were featured and four were
    deal-of-the-day, so they sat in the most prominent slots on the site paying
    an account nobody was watching. The JSON files were all clean, which is why
    checking only those was not enough.

    Read through the public REST endpoint with the publishable key, which is
    public by design and already shipped in every visitor's browser.
    """
    print("\n[8] Amazon tags inside the deals table")
    cfg_js = (ROOT / "js" / "supabase-config.js").read_text(errors="ignore")
    url = re.search(r'url:\s*"([^"]+)"', cfg_js)
    key = re.search(r'publishableKey:\s*"([^"]+)"', cfg_js)
    if not check("supabase-config.js has url and publishable key", bool(url and key)):
        return
    expected = json.loads((ROOT / "data" / "config.json").read_text())["site"]["affiliate_tag"]
    endpoint = f"{url.group(1)}/rest/v1/deals?select=ext_id,affiliate_url"
    req = urllib.request.Request(endpoint, headers={
        "apikey": key.group(1),
        "Authorization": f"Bearer {key.group(1)}",
        "User-Agent": "EBF-health-check",
    })
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            rows = json.loads(r.read().decode())
    except Exception as e:                                    # noqa: BLE001
        check("deals table readable", False, f"{type(e).__name__}: {e}")
        return
    check("deals table readable", True)
    print(f"        {len(rows)} rows")
    pat = re.compile(r"tag=([A-Za-z0-9_-]+-\d{2})\b")
    wrong = []
    for row in rows:
        for tag in set(pat.findall(row.get("affiliate_url") or "")):
            if tag != expected:
                wrong.append(f"{row.get('ext_id')} -> {tag}")
    check(f"every deals row uses only {expected}", not wrong,
          "; ".join(wrong[:6]) + (f" (+{len(wrong)-6} more)" if len(wrong) > 6 else ""))


# ------------------------------------------- 9. internal files stay off the web
def check_internal_files_blocked() -> None:
    """Pages serves the repo root, so a new internal folder is public the moment
    it is committed. On 26 Nov /claude/affiliate-targets.md -- our brand target
    list and CJ application queue -- was answering 200 to anyone.

    Those three claude/ files have since been deleted from the repo outright and
    gitignored; they are kept in the private claude.ai Project instead. They stay
    on this list anyway, because the point is to catch the day something puts
    them back.
    """
    print("\n[9] Internal files must not be served publicly")
    for path in ("/claude/affiliate-targets.md",
                 "/claude/cj-apply-queue.json",
                 "/docs/BUILD-PLAN.md",
                 "/supabase/seed.sql",
                 "/supabase/functions/alerts-sweep/index.ts",
                 "/scripts/import-cj.py",
                 "/.github/workflows/refresh-products.yml"):
        status, _ = fetch(path, cache_bust=False, follow=False)
        check(f"not public: {path}", status != 200,
              "answering 200 - this file is on the public web")

    # and the things that are public on purpose must stay up
    for path in ("/api/v1/deals.json", "/feeds/deals.xml", "/showroom/booklet",
                 "/llms.txt", "/robots.txt"):
        status, _ = fetch(path, cache_bust=False, follow=False)
        check(f"still public: {path}", status in (200, 301, 308),
              f"got HTTP {status}")


# --------------------------------------------- 10. the repo must stay private
def check_repo_private() -> None:
    """The repository was public until 27 Nov 2026.

    Blocking the internal folders on the website was only half the fix, because
    the repo is a second front door: everything ever committed is readable there
    whatever the website serves. It is private now. This notices if that is ever
    undone -- by someone, or by a tool, or by accident.

    Uses the gh CLI when it is authenticated. In CI that is GITHUB_TOKEN; on a
    machine without gh this warns rather than fails, because being unable to
    check is not the same as the repo being public.
    """
    print("\n[10] The repository must stay private")
    try:
        out = subprocess.run(
            ["gh", "api", "repos/moishyjalas-lang/black-daily-deals",
             "--jq", ".private"],
            capture_output=True, text=True, timeout=45)
    except FileNotFoundError:
        warn("repo visibility", "gh is not installed here, so visibility was not checked")
        return
    val = (out.stdout or "").strip()
    if out.returncode != 0 or val not in ("true", "false"):
        warn("repo visibility",
             "could not read it: " + ((out.stderr or "").strip()[:160] or "no answer"))
        return
    check("the repository is private", val == "true",
          "IT IS PUBLIC AGAIN - every file ever committed is readable by anyone")


def main() -> int:
    print("=" * 66)
    print("EBF Daily Deals - daily self-check")
    print(SITE)
    print("=" * 66)
    for fn in (check_amazon_tag, check_unknown_urls_404, check_real_pages,
               check_canonicals, check_canonical_host,
               check_affiliate_rel, check_no_secrets,
               check_data_files, check_local_data_intact,
               check_scripts_resolve_helpers, check_every_link_tracked,
               check_db_tags, check_internal_files_blocked,
               check_repo_private):
        try:
            fn()
        except Exception as e:                                # noqa: BLE001
            failures.append(f"{fn.__name__} crashed: {type(e).__name__}: {e}")
            print(f"  FAIL  {fn.__name__} crashed: {e}")

    print("\n" + "=" * 66)
    print(f"{passes} passed, {len(failures)} failed, {len(warnings)} warnings")
    if warnings:
        print("\nWarnings (not failures, but worth a look):")
        for w in warnings:
            print(f"  - {w}")
    if failures:
        print("\nFAILURES:")
        for f in failures:
            print(f"  - {f}")
        print("\nThe site has a problem. Fix it before anything else.")
        return 1
    print("\nEverything checked out.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
