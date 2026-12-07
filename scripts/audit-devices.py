#!/usr/bin/env python3
"""Check every page at seven real screen sizes, from a small iPhone to a wide monitor.

Why this exists
---------------
MJ has no smartphone, so nobody here can hold a phone and look at the site.
This script is the substitute: it opens each page at seven viewports, counts
what a visitor would actually see, and fails loudly when a control is missing,
too small to tap, or hidden underneath a popup.

What it measures, per page per size
-----------------------------------
  * sideways scrolling (the page is wider than the screen)
  * controls smaller than 24x24 CSS px  -- WCAG 2.2 SC 2.5.8, Level AA
  * controls under 44x44 -- Apple's Human Interface Guidelines figure, reported
    separately because it is a target to aim at, not a failure
  * controls covered by something else (the real cause of "the button does
    nothing on my phone")
  * which of our overlays is on screen
  * how many deal cards actually land per row

It takes a screenshot of every page at every size too, so the layout can be
looked at rather than guessed at.

Deliberately NOT an opinion about which popups should exist. MJ's instruction
of 6 Dec 2026 is that every popup stays. This script reports where each one
appears and whether it covers a control; it never recommends removing one.

Run:  python3 scripts/audit-devices.py [--pages 12] [--url https://...]
Exit code 1 if any hard failure is found, so CI can gate on it.
"""

import argparse
import json
import pathlib
import re
import sys
import urllib.request

# ---------------------------------------------------------------- viewports
# width x height in CSS pixels, and whether to emulate a touch screen.
# These are real device sizes, not round numbers: a bug at 375 is invisible
# at 400.
PROFILES = {
    "iphone-se":  dict(engine="webkit",   w=375,  h=667,  mobile=True),
    "iphone-15":  dict(engine="webkit",   w=393,  h=852,  mobile=True),
    "android":    dict(engine="chromium", w=412,  h=915,  mobile=True),
    "ipad-port":  dict(engine="webkit",   w=820,  h=1180, mobile=True),
    "ipad-land":  dict(engine="webkit",   w=1180, h=820,  mobile=True),
    "laptop":     dict(engine="chromium", w=1280, h=800,  mobile=False),
    "desktop":    dict(engine="chromium", w=1920, h=1080, mobile=False),
}

# Our own overlays, by the id each script gives its outer element.
OVERLAY_IDS = {
    "ebf-cc": "cookie gate",
    "ebf-tm": "TraceMark notice",
    "ebf-wel": "welcome card",
}

# Controls we accept as small: decorative or duplicated elsewhere.
# Keep this list short and justified -- it is how a real fault gets excused.
SMALL_OK = re.compile(
    r"^(skip to|close|×|✕|✕|x)$",
    re.I,
)

# Measured inside the page. Returns plain data only, never an element.
PROBE = r"""() => {
  const out = {
    scrollW: document.documentElement.scrollWidth,
    innerW: window.innerWidth,
    tiny: [], under44: [], covered: [], overlays: [], cols: null,
    inputsUnder16: [],
  };
  const label = el => (
    (el.getAttribute('aria-label') || el.innerText || el.value ||
     el.getAttribute('title') || el.tagName) || ''
  ).replace(/\s+/g, ' ').trim().slice(0, 48);

  const controls = document.querySelectorAll(
    'a[href], button, input:not([type=hidden]), select, textarea, summary, [role=button]'
  );
  controls.forEach(el => {
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || +cs.opacity === 0) return;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) return;
    const name = label(el);
    // WCAG 2.2 SC 2.5.8 exempts a link sitting inside a sentence -- you
    // cannot make a word in a paragraph 24px tall without wrecking the
    // text. Without this the audit reported 26-35 "failures" per page that
    // were all prose links, and the three real ones were lost in the list.
    const inline = el.tagName === 'A' &&
      /^(P|LI|SPAN|TD|DD|DT|FIGCAPTION|BLOCKQUOTE|H[1-6])$/.test(
        (el.parentElement || {}).tagName || '') &&
      (el.parentElement.textContent || '').trim().length >
        (el.textContent || '').trim().length + 12;

    if ((r.width < 24 || r.height < 24) && !inline) {
      out.tiny.push({ name, w: Math.round(r.width), h: Math.round(r.height) });
    } else if ((r.width < 44 || r.height < 44) && !inline) {
      out.under44.push({ name, w: Math.round(r.width), h: Math.round(r.height) });
    }
    // Is something sitting on top of it? Only meaningful for things on screen.
    if (r.top >= 0 && r.bottom <= window.innerHeight && r.left >= 0 && r.right <= window.innerWidth) {
      const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      if (hit && !el.contains(hit) && !hit.contains(el)) {
        out.covered.push({ name, by: label(hit) });
      }
    }
    // iOS Safari zooms the whole page when a font smaller than 16px is tapped.
    if (/^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName)) {
      const fs = parseFloat(cs.fontSize);
      if (fs && fs < 16) out.inputsUnder16.push({ name, px: fs });
    }
  });

  ['ebf-cc', 'ebf-tm', 'ebf-wel'].forEach(id => {
    const n = document.getElementById(id);
    if (!n) return;
    const cs = getComputedStyle(n);
    if (cs.display === 'none' || cs.visibility === 'hidden' || +cs.opacity === 0) return;
    const r = n.getBoundingClientRect();
    if (!r.height) return;
    out.overlays.push({
      id,
      share: Math.round((r.height / window.innerHeight) * 100),  // % of screen height
      coversPage: cs.position === 'fixed' && r.height >= window.innerHeight * 0.9,
    });
  });
  // Google One Tap renders in an iframe we do not own.
  if (document.querySelector('iframe[src*="accounts.google.com"], #credential_picker_container')) {
    out.overlays.push({ id: 'google-one-tap', share: null, coversPage: false });
  }

  // How many cards really land per row, read from their positions.
  const grid = document.querySelector('.ebf-today-grid, .ebf-offer-grid');
  if (grid) {
    const kids = [...grid.children].filter(k => k.getBoundingClientRect().height > 0);
    if (kids.length) {
      const top = Math.round(kids[0].getBoundingClientRect().top);
      out.cols = kids.filter(k => Math.abs(Math.round(k.getBoundingClientRect().top) - top) < 4).length;
    }
  }
  return out;
}"""


def _fetch(url):
    req = urllib.request.Request(
        url,
        # The CDN answers 403 to urllib's default agent. Learned the hard way:
        # an empty list made an earlier audit pass while checking nothing.
        headers={"User-Agent": "Mozilla/5.0 (compatible; EBF-device-audit)"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def page_list(base, limit):
    """Read the sitemap, so new pages are covered without editing this file.

    /sitemap.xml here is a sitemap INDEX: its <loc> entries are more .xml
    files, not pages. An earlier version of this script audited those XML
    files and reported every page as having zero controls -- a clean-looking
    run that checked nothing. So follow one level down and keep only real
    pages.
    """
    try:
        xml = _fetch(base.rstrip("/") + "/sitemap.xml")
    except Exception as exc:
        print("sitemap fetch failed: %s" % exc, file=sys.stderr)
        return []

    locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml)
    child_maps = [u for u in locs if u.lower().endswith(".xml")]
    urls = [u for u in locs if not u.lower().endswith(".xml")]
    for child in child_maps:
        try:
            urls += [u for u in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", _fetch(child))
                     if not u.lower().endswith(".xml")]
        except Exception as exc:
            print("child sitemap %s failed: %s" % (child, exc), file=sys.stderr)

    if not urls:
        print("sitemap gave no page URLs -- refusing to report a clean run",
              file=sys.stderr)
        return []
    # Cover one of each page SHAPE first. A short run that checks five
    # homepages proves nothing; five different shapes finds real faults.
    SHAPES = ("^$", r"^search", r"^deals/", r"^deal/", r"^plans/",
              r"^type/", r"^guides/", r"^store/")

    def shape_of(u):
        path = u.split("//", 1)[-1].split("/", 1)[-1]
        for i, pat in enumerate(SHAPES):
            if re.match(pat, path):
                return i
        return len(SHAPES)

    buckets = {}
    for u in sorted(set(urls)):
        buckets.setdefault(shape_of(u), []).append(u)

    ordered = []
    # round-robin across shapes, so the limit is spent on variety
    while len(ordered) < limit and any(buckets.values()):
        for shape in sorted(buckets):
            if buckets[shape] and len(ordered) < limit:
                ordered.append(buckets[shape].pop(0))
    return ordered


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="https://www.blackfridaydealseveryday.com")
    ap.add_argument("--pages", type=int, default=12)
    ap.add_argument("--shots", default="device-shots")
    args = ap.parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("playwright missing: pip install playwright && playwright install",
              file=sys.stderr)
        return 2

    pages = page_list(args.url, args.pages)
    if not pages:
        print("FAIL: no pages to audit", file=sys.stderr)
        return 1
    print("auditing %d pages x %d sizes" % (len(pages), len(PROFILES)))

    shots = pathlib.Path(args.shots)
    shots.mkdir(exist_ok=True)
    report, failures = {}, []

    with sync_playwright() as pw:
        for pname, prof in PROFILES.items():
            browser = getattr(pw, prof["engine"]).launch()
            for url in pages:
                slug = (url.split("//", 1)[-1].split("/", 1)[-1].strip("/")
                        .replace("/", "_") or "home")
                ctx = browser.new_context(
                    viewport={"width": prof["w"], "height": prof["h"]},
                    is_mobile=prof["mobile"], has_touch=prof["mobile"],
                )
                pg = ctx.new_page()
                try:
                    pg.goto(url, wait_until="domcontentloaded", timeout=45000)
                    # Long enough for the cookie gate and the notice to appear.
                    pg.wait_for_timeout(6000)
                    # Answer the consent gate the way a visitor does, THEN
                    # measure. Measuring before it is answered reported the
                    # desktop gate as "covering" the header on every page --
                    # true, and the whole point of a gate, so it drowned the
                    # real faults in noise. What matters is whether anything
                    # still covers a control once the visitor is past it.
                    try:
                        pg.click("#ebf-cc-accept", timeout=3500)
                        pg.wait_for_timeout(3500)   # let One Tap arrive too
                    except Exception:
                        pass  # no gate on this page, or already answered
                    data = pg.evaluate(PROBE)
                    pg.screenshot(path=str(shots / ("%s__%s.png" % (pname, slug))),
                                  full_page=False)
                except Exception as exc:
                    data = {"error": str(exc)[:200]}
                finally:
                    ctx.close()

                key = "%s %s" % (pname, slug)
                report[key] = data
                if "error" in data:
                    failures.append("%s: %s" % (key, data["error"]))
                    continue
                if data["scrollW"] > data["innerW"] + 1:
                    failures.append("%s: scrolls sideways (%dpx wide in a %dpx screen)"
                                    % (key, data["scrollW"], data["innerW"]))
                real_tiny = [t for t in data["tiny"] if not SMALL_OK.match(t["name"])]
                if real_tiny:
                    failures.append("%s: %d control(s) under 24px: %s"
                                    % (key, len(real_tiny),
                                       ", ".join(t["name"] for t in real_tiny[:4])))
                if data["covered"]:
                    failures.append("%s: %d control(s) covered: %s"
                                    % (key, len(data["covered"]),
                                       "; ".join("%s by %s" % (c["name"], c["by"])
                                                 for c in data["covered"][:3])))
                if prof["mobile"] and data["inputsUnder16"]:
                    failures.append("%s: %d field(s) under 16px -> iOS will zoom"
                                    % (key, len(data["inputsUnder16"])))
            browser.close()

    pathlib.Path("device-report.json").write_text(json.dumps(report, indent=2))

    # A compact table, because this is what gets read.
    print("\n%-22s %6s %5s %5s %7s  %s" %
          ("page @ size", "cols", "<24", "<44", "sideway", "overlays"))
    for key, d in report.items():
        if "error" in d:
            print("%-22s  ERROR %s" % (key, d["error"][:40]))
            continue
        print("%-22s %6s %5d %5d %7s  %s" % (
            key[:22], d["cols"], len(d["tiny"]), len(d["under44"]),
            "YES" if d["scrollW"] > d["innerW"] + 1 else "-",
            ",".join("%s%s" % (o["id"], "(FULL)" if o["coversPage"] else "")
                     for o in d["overlays"]) or "-"))

    print("\nscreenshots: %s/" % shots)
    if failures:
        print("\n%d FAILURE(S):" % len(failures))
        for f in failures:
            print("  - " + f)
        return 1
    print("\nno device failures found")
    return 0


if __name__ == "__main__":
    sys.exit(main())
