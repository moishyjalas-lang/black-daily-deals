#!/usr/bin/env python3
"""
Refuse to publish a build that links to pages which do not exist.

Why this exists
---------------
On 3 Dec 2026 Google reported 54 "Not found (404)" pages. The cause was 898
internal links on our own department, type and category pages pointing at
/deal/<slug>-<id> pages that were never built: the eBay picks are not in
catalog.json, so build-deal-pages.py never makes a page for them, and the two
renderers that are supposed to link them straight out to the shop were testing
field names the pick data does not carry.

Both renderers had a comment explaining the trap. Neither comment was a check.
`health-check.py` runs daily and is thorough -- unknown URLs, canonicals, the
canonical host, affiliate rel attributes, secrets, every sitemap URL over the
network -- but it had nothing that walked our own links and asked whether the
page at the other end is there. So the one mistake nobody was watching for is
the one that happened, twice in two weeks.

This runs on the built tree, before anything is pushed. It needs no network: a
link either resolves to a file in this repo or it does not.

    python3 scripts/check-links.py            # after the build steps
    python3 scripts/check-links.py --quiet    # only the verdict and failures

Exit code 1 means do not publish.

False positives are the thing to fear
-------------------------------------
A checker that cries wolf gets switched off, and then it protects nothing. So
it models how Cloudflare Pages actually serves this repo rather than guessing:

  /                ->  index.html
  /foo             ->  foo.html        or  foo/index.html
  /foo/            ->  foo/index.html
  /foo.xml         ->  foo.xml         (served literally)

and it honours _redirects, so a link to a path that is deliberately redirected
is not reported as dead. Anything it cannot resolve AND no rule covers is a
real 404 for a real visitor.
"""
from __future__ import annotations

import argparse
import html
import pathlib
import re
import subprocess
import sys
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parent.parent

# Links we do not follow: other sites, and the schemes that are not pages.
EXTERNAL = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|//)", re.I)
SKIP_SCHEME = ("mailto:", "tel:", "javascript:", "data:", "sms:")

# href="..." and the handful of other attributes that name a page of ours.
HREF = re.compile(r"""(?:href|action)\s*=\s*["']([^"']+)["']""", re.I)

# Script and style blocks are not markup. The site builds cards in JavaScript
# with template literals -- href="/${d.affiliate_url}" and a dozen like it --
# and those are not links, they are strings waiting to be filled in at runtime.
# The first run of this checker reported all twelve as dead pages. A checker
# that fails every build is a checker somebody switches off, so they are cut
# out before anything is matched.
JSONLD = re.compile(r"(?is)<script[^>]+application/ld\+json[^>]*>(.*?)</script>")
SCRIPTY = re.compile(r"(?is)<(script|style|template|noscript)\b.*?</\1\s*>")

# A leftover placeholder from any templating language is not a path either.
PLACEHOLDER = re.compile(r"\$\{|\{\{|<%|\{%|%s\b|__[A-Z_]+__")

# Directories that are in the repo but are not the website. _redirects sends
# every one of these to the homepage, so a link into them is a redirect, not a
# dead end -- but nothing should be linking into them either, and that is
# health-check.py's job, not this one's.
NOT_WEBSITE = ("/claude/", "/docs/", "/scripts/", "/supabase/", "/.github/")


def tracked_html() -> list[pathlib.Path]:
    """Only files git tracks: those are the ones that reach the live site."""
    try:
        out = subprocess.run(["git", "ls-files", "-z", "*.html"],
                             cwd=ROOT, capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return sorted(ROOT.rglob("*.html"))
    return [ROOT / n for n in out.stdout.split("\0") if n.endswith(".html")]


def redirect_rules() -> tuple[set[str], list[str]]:
    """(exact paths, wildcard prefixes) from _redirects."""
    exact: set[str] = set()
    prefixes: list[str] = []
    f = ROOT / "_redirects"
    if not f.exists():
        return exact, prefixes
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 2 or not parts[0].startswith("/"):
            continue
        src = parts[0]
        if src.endswith("/*"):
            prefixes.append(src[:-1])      # "/claude/*" -> "/claude/"
        elif src.endswith("*"):
            prefixes.append(src[:-1])
        else:
            exact.add(src)
    return exact, prefixes


def resolves(path: str) -> bool:
    """Would Cloudflare Pages serve something for this absolute path?"""
    p = path.split("?")[0].split("#")[0]
    if not p.startswith("/"):
        return False
    p = urllib.parse.unquote(p)
    rel = p.lstrip("/")

    if p == "/" or rel == "":
        return (ROOT / "index.html").is_file()
    if p.endswith("/"):
        return (ROOT / rel / "index.html").is_file()

    target = ROOT / rel
    # a literal file: sitemap.xml, llms.txt, an image, a PDF
    if target.is_file():
        return True
    # extensionless clean URL: foo -> foo.html, or foo/index.html
    if (ROOT / (rel + ".html")).is_file():
        return True
    if (target / "index.html").is_file():
        return True
    return False


def internal_links(page: pathlib.Path) -> set[str]:
    """Absolute site paths this page links to."""
    try:
        text = page.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return set()
    # Structured data (JSON-LD) is read by search engines, and its links are
    # as real to them as any href. It sits inside <script>, which is skipped
    # below, so it is collected first. 1 Jan 2027: department item lists
    # named 51 /deal/ pages that had never existed and nothing noticed.
    out: set[str] = set()
    for block in JSONLD.findall(text):
        for u in re.findall(r'"(?:url|item)"\s*:\s*"https://www\.blackfridaydealseveryday\.com(/[^"]*)"', block):
            out.add(u)
    text = SCRIPTY.sub(" ", text)
    here = "/" + page.relative_to(ROOT).as_posix()
    base = here.rsplit("/", 1)[0] + "/"

    for raw in HREF.findall(text):
        v = html.unescape(raw).strip()
        if not v or v.startswith("#"):
            continue
        low = v.lower()
        if low.startswith(SKIP_SCHEME) or EXTERNAL.match(v):
            continue            # another site, or not a page
        if PLACEHOLDER.search(v):
            continue            # a template string, not a path
        if v.startswith("/"):
            out.add(v)
        else:
            # relative, resolved against the directory this page sits in
            out.add(urllib.parse.urljoin(base, v))
    return out


def will_outlive_its_deal(path):
    """Mirror of build-sitemap.py: would a page remain at this URL after the
    deal ends? Imported from build-ended-pages.py so there is exactly one
    definition of the keep rule in the repo."""
    import importlib.util
    global _WK
    try:
        _WK
    except NameError:
        spec = importlib.util.spec_from_file_location(
            "_bep", str(ROOT / "scripts" / "build-ended-pages.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _WK = mod.worth_keeping
        globals()["_DEAL_ID"] = mod.deal_id_from_path
    did = _DEAL_ID(path)
    return True if did is None else bool(_WK(did))


def sitemap_locs() -> list[tuple[str, str]]:
    """(path, which sitemap) for every <loc> in every sitemap we publish."""
    found: list[tuple[str, str]] = []
    for f in sorted(ROOT.glob("sitemap*.xml")):
        try:
            body = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for loc in re.findall(r"<loc>([^<]+)</loc>", body):
            loc = html.unescape(loc.strip())
            if loc.endswith(".xml"):
                continue                      # a child sitemap, checked itself
            path = urllib.parse.urlsplit(loc).path or "/"
            found.append((path, f.name))
    return found


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    exact, prefixes = redirect_rules()

    def covered(p: str) -> bool:
        bare = p.split("?")[0].split("#")[0]
        if bare in exact or bare.rstrip("/") in exact:
            return True
        return any(bare.startswith(pre) for pre in prefixes)

    pages = tracked_html()
    if not args.quiet:
        print(f"[1] Internal links  ({len(pages)} tracked HTML pages)")

    dead: dict[str, list[str]] = {}
    seen = 0
    for page in pages:
        for link in internal_links(page):
            seen += 1
            if resolves(link) or covered(link):
                continue
            dead.setdefault(link, []).append(page.relative_to(ROOT).as_posix())

    into_internals = sorted(
        {l for l in dead if any(l.startswith(d) for d in NOT_WEBSITE)})

    ok = True
    if dead:
        ok = False
        print(f"\n::error::{len(dead)} internal link(s) point at a page that "
              f"does not exist")
        for link, where in sorted(dead.items())[:40]:
            print(f"   {link}")
            print(f"      linked from {where[0]}"
                  + (f" and {len(where) - 1} other page(s)" if len(where) > 1 else ""))
        if len(dead) > 40:
            print(f"   ... and {len(dead) - 40} more")
    elif not args.quiet:
        print(f"    OK  {seen} link instances, every one resolves")

    if into_internals:
        print(f"\n::warning::{len(into_internals)} link(s) point into a folder "
              f"that is not part of the website: "
              f"{', '.join(into_internals[:5])}")

    locs = sitemap_locs()
    if not args.quiet:
        print(f"\n[2] Sitemap entries  ({len(locs)} URLs)")
    bad_locs = [(p, f) for p, f in locs if not resolves(p)]
    if bad_locs:
        ok = False
        print(f"\n::error::{len(bad_locs)} sitemap URL(s) have no page. We are "
              f"telling Google to crawl pages we did not build")
        for p, f in bad_locs[:30]:
            print(f"   {p}   (in {f})")
        if len(bad_locs) > 30:
            print(f"   ... and {len(bad_locs) - 30} more")
    elif not args.quiet:
        print(f"    OK  every sitemap URL has a page on disk")

    # A page existing today is not the same as a page existing next week.
    # build-ended-pages.py deletes an ended deal unless worth_keeping() says we
    # hold price history for it, so a deal URL that fails that rule is one we
    # have already decided to destroy. Submitting it is how Search Console
    # ended up reporting mass 404s on 14 Dec 2026: 4,124 of 5,349 submitted
    # deal URLs were doomed. "Has a page on disk" could never catch that,
    # because at the moment of checking the page is there.
    doomed = []
    for path_, which in locs:
        if "/deal/" not in path_:
            continue
        # Sitemap URLs are extensionless clean URLs (/deal/foo), so the file
        # is foo.html. Resolve the same way resolves() does, or every deal is
        # silently skipped and this check passes without testing anything.
        rel = path_.lstrip("/")
        f = ROOT / (rel + ".html")
        if not f.is_file():
            f = ROOT / rel / "index.html"
        if not f.is_file():
            f = ROOT / rel
        if not f.is_file():
            continue
        if not will_outlive_its_deal(f):
            doomed.append((path_, which))
    if doomed:
        ok = False
        print(f"\n::error::{len(doomed)} deal URL(s) are in a sitemap but "
              f"build-ended-pages.py will let them 404 when the deal ends. "
              f"Submitting a page we plan to delete is what caused the "
              f"14 Dec mass-404 report. Keep one rule, not two")
        for p_, w in doomed[:10]:
            print(f"   {p_}   (in {w})")
        if len(doomed) > 10:
            print(f"   ... and {len(doomed) - 10} more")
    elif not args.quiet:
        print(f"    OK  every submitted deal is one we will keep a page for")

    print()
    if ok:
        print("PASS  nothing links to a page that does not exist")
        return 0
    print("FAIL  do not publish this build")
    return 1


if __name__ == "__main__":
    sys.exit(main())
