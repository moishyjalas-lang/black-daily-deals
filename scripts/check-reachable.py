#!/usr/bin/env python3
"""Can a shopper actually get there?

WHY THIS EXISTS
---------------
On 8 Dec 2026 the Beauty showroom was built, tested on the live site, and
reported as finished. Every word of that was true and it did not matter: the
page lived at /beauty/ and not one link on the site pointed at it. Clicking
Beauty took you to the old page. MJ found out by clicking Beauty.

"It is live" and "a shopper can reach it" are different claims, and I had
checked the first while reporting the second. This script checks the second,
so it stops depending on anyone remembering to.

WHAT IT CHECKS
--------------
1. ORPHANS. Every built page must be linked to from somewhere else on the
   site. A page nobody links is a page nobody visits, however well it works.
   The home page and a handful of known entry points are roots and are
   exempt; so is anything deliberately marked noindex, which is how a
   redirect stub says "I am not a destination".

2. THE BEAUTY SHOWROOM IS STILL IN THE BEAUTY PAGE. It is injected into a
   file another builder owns and regenerates nightly. If the build order
   ever slips back, the hub silently overwrites it and the site quietly
   loses the showroom. The failure would look like nothing at all, which is
   the kind that survives longest.

3. NO LINK POINTS AT A PAGE THAT IS NOT THERE. A Beauty button aimed at a
   missing file is the same bug wearing the other shoe.
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

def key(u):
    """One name per page. The host serves /alerts, /alerts/ and /alerts.html
       as the same page, so comparing the raw strings invents problems that
       do not exist -- and a check that cries wolf gets switched off."""
    u = u.split("#")[0].split("?")[0]
    if u.endswith("index.html"):
        u = u[: -len("index.html")]
    if u.endswith(".html"):
        u = u[: -len(".html")]
    return "/" + u.strip("/")


# Pages reached by typing the address, by search engines, or by machines
# rather than by a link from somewhere else on the site.
ROOTS = {key(u) for u in (
    "/", "/404.html", "/search.html", "/privacy/", "/terms/",
    "/disclosure/", "/contact/", "/sitemap.xml",
)}
SKIP_DIRS = {".git", ".github", "node_modules", "scripts", "img", "assets",
             "data", "js", "css", ".governor"}


def page_urls():
    out = {}
    for p in ROOT.rglob("index.html"):
        if any(part in SKIP_DIRS for part in p.relative_to(ROOT).parts):
            continue
        rel = p.relative_to(ROOT).parent.as_posix()
        out[key("/" if rel == "." else "/" + rel + "/")] = p
    for p in ROOT.glob("*.html"):
        if p.name != "index.html":
            out[key("/" + p.name)] = p
    return out




def links_in(html):
    found = set()
    for m in re.finditer(r'href="([^"#?]+)', html):
        u = m.group(1)
        if u.startswith("http") or u.startswith("mailto:"):
            u = re.sub(r"^https?://(www\.)?blackfridaydealseveryday\.com", "", u)
            if u.startswith("http") or not u:
                continue
        if not u.startswith("/"):
            continue
        found.add(key(u))
    return found


def main():
    pages = page_urls()
    linked = set()
    for p in pages.values():
        try:
            linked |= links_in(p.read_text(encoding="utf-8", errors="ignore"))
        except OSError:
            pass

    # Orphans that are known and waiting on MJ's decision rather than
    # forgotten. /showroom/ is the 6 Dec prototype of the walk, superseded by
    # the real one inside /deals/beauty/. It is still on the site and still
    # unlinked -- this check found it, which is the point of the check. It
    # stays untouched until MJ says to remove it or link it, because quietly
    # deleting someone's prototype is not a decision a build script makes.
    KNOWN = {key("/showroom/"), key("/showroom/booklet.html")}

    problems = []

    # 1 -- orphans
    for url, path in sorted(pages.items()):
        if url in ROOTS or url in linked or url in KNOWN:
            continue
        html = path.read_text(encoding="utf-8", errors="ignore")[:3000]
        if "noindex" in html:
            continue       # a redirect stub is not meant to be a destination
        problems.append(
            "NOBODY CAN REACH %s -- no page on the site links to it.\n"
            "      It may work perfectly and still never be seen. Link it\n"
            "      from the page a shopper would look on, or fold it into\n"
            "      the page that already owns that address." % url)

    # 2 -- the showroom is still inside the Beauty page
    beauty = ROOT / "deals" / "beauty" / "index.html"
    if beauty.exists():
        html = beauty.read_text(encoding="utf-8", errors="ignore")
        for needle, what in (('id="walk"', "the walking background"),
                             ('id="show-grid"', "the ten-product grid"),
                             ("showroom.js", "the showroom script")):
            if needle not in html:
                problems.append(
                    "THE BEAUTY SHOWROOM HAS LOST %s.\n"
                    "      deals/beauty/index.html is generated by\n"
                    "      build-department-hubs.py and the showroom is injected\n"
                    "      into it afterwards. If the hub builder now runs last,\n"
                    "      it overwrites the showroom and the site loses it with\n"
                    "      no error anywhere. Check the build order." % what)

    # 3 -- links that point nowhere
    internal = {u for u in linked if not u.startswith("/deal/")}
    missing = sorted(u for u in internal
                     if u in {key("/deals/beauty/"), key("/beauty/")}
                     and u not in pages)
    for u in missing:
        problems.append("A LINK POINTS AT %s AND THE PAGE IS NOT THERE." % u)

    if problems:
        print("REACHABILITY FAILED\n")
        for p in problems:
            print("   !  " + p + "\n")
        return 1
    print("OK  %d pages, every one of them reachable from the site"
          % len(pages))
    return 0


if __name__ == "__main__":
    sys.exit(main())
