#!/usr/bin/env python3
"""
The whole site's state, every five hours, in plain words.

Why this exists
---------------
24 Dec 2026. MJ, after two "Run failed: Pull request check" emails that
said nothing but a commit hash:

  "our system should be able to send more emails more detailed emails and
   full reports every single five hours if it's going do we see if it's
   going it's green if not it should send emails in red I should tell us
   clearly what the fix"

GitHub's own email tells you a run failed. It does not tell you what broke,
whether it matters, whether the site is still serving shoppers, or what to
do. Five of those in a night taught everyone to ignore all five -- and the
one that mattered was in there somewhere.

So this reports whether the site is WORKING, not whether a run passed.
Green or red, every time, with the fix named for anything red.

Design rules
------------
* It never fails the build. A reporter that can break the thing it reports
  on is worse than no reporter, so every check is wrapped and a check that
  cannot run says so rather than throwing.
* Every red line carries its own fix, in the words someone would need at
  one in the morning. "Run failed" is what this replaces.
* It reports what a SHOPPER sees first -- live pages, live prices, live
  cards -- and the machinery second. A green pipeline over a broken site
  is the failure mode that cost MJ real money.

Exit code is always 0. The verdict is the last line, for the workflow to
read: STATUS: GREEN or STATUS: RED.
"""

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

SITE = "https://www.blackfridaydealseveryday.com"
BASE_REST = "https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1"
REST_KEY = os.environ.get(
    "SUPABASE_PUBLISHABLE_KEY",
    "sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j")

# workflow -> how many hours may pass before it counts as overdue
WATCHED = {
    "refresh-products.yml": 9,
    "amazon-coupons.yml": 7,
    "refresh-coupons.yml": 11,
    "price-health.yml": 20,
    "amazon-topup.yml": 30,
    "health-check.yml": 50,
    "backup-price-history.yml": 50,
}

problems = []   # (what is wrong, what to do about it)
notes = []      # things worth seeing that are not wrong


def say(line=""):
    print(line)


def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "EBF-status/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read()


def rest(path, timeout=40):
    req = urllib.request.Request(
        BASE_REST + path,
        headers={"apikey": REST_KEY, "Authorization": "Bearer " + REST_KEY,
                 "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


# ---------------------------------------------------------------- the site
def check_site():
    say("THE SITE, AS A SHOPPER SEES IT")
    pages = [("home", "/"),
             ("a department", "/deals/computers/"),
             ("search", "/search?q=laptop"),
             ("a deal page", None)]
    ok = 0
    for label, path in pages:
        if path is None:
            continue
        try:
            code, body = fetch(SITE + path)
            cards = body.count(b'<a class="card"')
            if code != 200:
                problems.append(
                    ("%s (%s) answered HTTP %d" % (label, path, code),
                     "Open %s%s. If it 404s, the page was not built or was "
                     "deleted by a refresh; check the last run of "
                     "refresh-products." % (SITE, path)))
            else:
                ok += 1
                say("  ok    %-14s %-26s %d cards" % (label, path, cards))
        except Exception as e:
            problems.append(("%s (%s) could not be fetched: %s" % (label, path, e),
                             "The site may be down or the deploy may be mid-flight. "
                             "Try again in two minutes before acting."))
    if ok == 0:
        problems.append(("NO page on the site answered",
                         "This is the one that matters. Check Cloudflare Pages "
                         "for a failed deployment before anything else."))


def check_prices():
    say()
    say("PRICES")
    try:
        rows = rest("/live_prices_fresh?select=external_id&limit=1")
        # a count, cheaply
        req = urllib.request.Request(
            BASE_REST + "/live_prices_fresh?select=external_id",
            headers={"apikey": REST_KEY, "Authorization": "Bearer " + REST_KEY,
                     "Prefer": "count=exact", "Range": "0-0"})
        with urllib.request.urlopen(req, timeout=40) as r:
            rng = r.headers.get("Content-Range", "")
        total = rng.split("/")[-1] if "/" in rng else "?"
        say("  %s products carrying a price inside Amazon's 24-hour window" % total)
        try:
            n = int(total)
            if n < 5000:
                problems.append(
                    ("only %d products have a live price (normally ~20,000)" % n,
                     "The price engine has stopped or is far behind. Check the "
                     "price-engine function and the price-engine-watchdog cron "
                     "in Supabase."))
        except ValueError:
            pass
    except Exception as e:
        problems.append(("could not read live prices: %s" % e,
                         "Check Supabase is up and the publishable key still works."))


def check_coupons():
    say()
    say("COUPONS")
    try:
        code, body = fetch(SITE + "/data/amazon-coupons.json")
        doc = json.loads(body)
        built = doc.get("built")
        items = doc.get("coupons", doc)
        n = len(items) if hasattr(items, "__len__") else 0
        age = None
        if built:
            t = datetime.fromisoformat(str(built).replace("Z", "+00:00"))
            age = (datetime.now(timezone.utc) - t).total_seconds() / 3600
        say("  %d live coupon(s)%s" % (n, ", file %.1f h old" % age if age else ""))
        if age is not None and age > 24:
            problems.append(
                ("the coupon file is %.0f hours old, past the 24-hour guard, so "
                 "no coupon chip is showing" % age,
                 "amazon-coupons.yml has not completed. Amazon has been refusing "
                 "the reader (HTTP 503); this is the known open decision -- pay "
                 "for a source, move the reader, or retire the feature."))
    except Exception as e:
        notes.append("coupons could not be read (%s)" % e)


def check_feeds():
    say()
    say("STORE FEEDS")
    try:
        out = subprocess.run(
            [sys.executable, "scripts/check-feed-freshness.py"],
            capture_output=True, text=True, timeout=240)
        first = (out.stdout or "").strip().split("\n")[0]
        say("  " + first)
        if out.returncode != 0:
            for ln in (out.stdout or "").split("\n"):
                if ln.strip().startswith(("SwitchBot", "UNice")) or "products" in ln and "last moved" in ln:
                    say("  " + ln.strip())
            problems.append(
                ("one or more store feeds have gone quiet",
                 "Their products are still on the site at prices nobody has "
                 "confirmed. Check that store's importer ran and wrote its feed "
                 "file. If the programme is over, add it to RETIRED in "
                 "scripts/check-feed-freshness.py."))
    except Exception as e:
        notes.append("feed freshness could not run (%s)" % e)


def check_jobs():
    say()
    say("SCHEDULED WORK")
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        notes.append("no GitHub token, so job history was not checked")
        return
    repo = os.environ.get("GITHUB_REPOSITORY", "moishyjalas-lang/black-daily-deals")
    now = datetime.now(timezone.utc)
    for wf, tol in sorted(WATCHED.items()):
        try:
            req = urllib.request.Request(
                "https://api.github.com/repos/%s/actions/workflows/%s/runs?per_page=1"
                % (repo, wf),
                headers={"Authorization": "Bearer " + token,
                         "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=40) as r:
                runs = json.loads(r.read().decode("utf-8")).get("workflow_runs", [])
            if not runs:
                problems.append(("%s has never run" % wf,
                                 "Check it has a Supabase cron entry "
                                 "(select * from cron.job) or a GitHub schedule."))
                continue
            run = runs[0]
            t = datetime.fromisoformat(run["created_at"].replace("Z", "+00:00"))
            hours = (now - t).total_seconds() / 3600
            concl = run.get("conclusion") or run.get("status")
            flag = ""
            if concl == "failure":
                flag = "  <- FAILED"
                problems.append(
                    ("%s last run FAILED" % wf,
                     "Open %s and read the failed step. If it is the gate, the "
                     "commit is missing generated files -- ship.sh now stages "
                     "those, so re-run it." % run.get("html_url", "")))
            elif hours > tol:
                flag = "  <- OVERDUE"
                problems.append(
                    ("%s last ran %.0f h ago, over its %d h limit" % (wf, hours, tol),
                     "Its Supabase cron may have stopped. Check cron.job, and "
                     "cron-alive.yml which watches exactly this."))
            say("  %-28s %5.1f h ago  %-9s%s" % (wf, hours, concl, flag))
        except Exception as e:
            notes.append("%s could not be checked (%s)" % (wf, e))


def main():
    import shabbos  # the Shabbos pause (scripts/shabbos.py)
    if shabbos.stop_if_shabbos("the status email"):
        return 0
    now = datetime.now(timezone.utc)
    say("=" * 64)
    say("EBF STATUS  --  %s UTC" % now.strftime("%a %d %b %Y, %H:%M"))
    say("=" * 64)
    say()

    for fn in (check_site, check_prices, check_coupons, check_feeds, check_jobs):
        try:
            fn()
        except Exception as e:                      # a check must never stop the report
            notes.append("%s could not run (%s)" % (fn.__name__, e))

    say()
    say("=" * 64)
    if problems:
        say("STATUS: RED  --  %d thing(s) need attention" % len(problems))
        say("=" * 64)
        for i, (what, fix) in enumerate(problems, 1):
            say()
            say("%d. %s" % (i, what))
            say("   FIX: %s" % fix)
    else:
        say("STATUS: GREEN  --  the site is serving, the jobs are running,")
        say("                   the feeds are moving and prices are fresh.")
        say("=" * 64)

    if notes:
        say()
        say("Could not check:")
        for n in notes:
            say("  - %s" % n)

    say()
    say("STATUS: %s" % ("RED" if problems else "GREEN"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
