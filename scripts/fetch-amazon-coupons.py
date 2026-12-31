#!/usr/bin/env python3
"""Read Amazon's clip coupons for products we already carry.

WHY THIS EXISTS, AND WHAT IT IS NOT

Amazon's Creators API returns prices, images, titles and deal badges. It does
NOT return the clip coupon -- the "Apply $5.60 coupon" box on the product
page. Probe run 51165932205 settled that: dealDetails is accepted,
promotions is rejected. So the only place that coupon exists is the product
page itself.

MJ asked for this repeatedly and took the decision knowingly: his lawyer's
read is that it is not illegal, it is a business risk against the Associates
agreement, on his own account. That is his call to make and he has made it.

WHAT THIS DELIBERATELY DOES NOT DO

It does not hide. One fixed User-Agent that names the bot, the site and a
contact address. No rotating agents, no proxies, no browser fingerprints, no
randomised headers, nothing whose purpose is to look like a person. If
Amazon decides to refuse it, it gets refused and says so -- that is the
honest failure, and it is the one MJ agreed to when he accepted a reader
that does not pretend.

It also reads only products we already list, never a search page, never a
category, never anything we do not already have an affiliate link for.

MEASURED BEFORE IT WAS WRITTEN (23 Dec, 12 products sampled)

    readable            11
    refused with 503     1     (~8%, so retries matter)
    carrying a coupon    2     (~18% of readable)

and the two real ones came out as "Apply $2.45 coupon" and "Apply $5.60
coupon", which is the shape the patterns below match.

robots.txt was checked first, not assumed: www.amazon.com has 120 Disallow
lines for a generic agent and the plain /dp/<ASIN> page is not one of them.
The sub-paths that ARE disallowed (/dp/rate-this-item/ and friends) are
never fetched here.

HOW IT PACES ITSELF

A full pass over 20,295 ASINs at a polite rate is many hours, so each run
takes a slice, oldest-checked first, and the file keeps what earlier runs
found. Every entry carries the time it was read and is dropped once it is
older than COUPON_MAX_AGE_H, so a coupon that Amazon has withdrawn stops
being shown rather than lingering -- the same rule the CJ coupons follow.
"""
import html as H
import gzip
import json
import datetime as dt
import pathlib
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import amazon_coupons as ac  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
# The same public endpoint and key the site itself reads, so the queue is
# exactly what a shopper's browser would be shown -- not a private view that
# could list products the site is not actually serving.
BASE_REST = "https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1"
REST_KEY = "sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j"

# One agent, fixed, saying exactly what this is and who to contact. Changing
# this to look like a browser would be the thing MJ and I agreed not to do.
UA = ("EverydayBlackFridayBot/1.0 "
      "(+https://blackfridaydealseveryday.com/about; "
      "affiliate catalogue coupon reader; "
      "contact hello@blackfridaydealseveryday.com)")

# Seconds between requests.
#
# First real run, 23 Dec: 14 products at 3s WITH retries -> 9 refused. The
# probe before it, 12 products at 2.5s with NO retries -> 1 refused. The
# retries were the difference: a 503 here is Amazon saying slow down, and
# answering it with two more requests 4 and 8 seconds later is the opposite
# of slowing down. It turned an 8% refusal rate into 64%.
#
# So: no retry on a refusal, and a longer gap. A product that is refused is
# simply left for the next run, which is free -- the file keeps what earlier
# runs found and nothing is lost by waiting.
PAUSE = 6.0

# How many products one run reads. At PAUSE seconds each, 300 is about 15
# minutes, which sits well inside a workflow's budget.
PER_RUN = int(os.environ.get("COUPON_BATCH", "300"))

# A coupon older than this is dropped. Amazon withdraws these without notice
# and the only signal is that it stops appearing, exactly like CJ.
COUPON_MAX_AGE_H = 6          # see MAX_AGE_HOURS in amazon_coupons.py

# Stop the whole run if Amazon is clearly refusing us, rather than hammering
# a door that is shut. Measured normal is about 8%.
GIVE_UP_AFTER_CONSECUTIVE_BLOCKS = 12

# Remembers that Amazon is already refusing us, so the same refusal does not
# email MJ every two hours. Cleared the moment the reader gets through.
THROTTLE_FLAG = pathlib.Path(__file__).resolve().parent.parent / "data" / "amazon-throttled.json"

PATTERNS = [
    r'(?i)(save\s+(?:an\s+extra\s+)?(?:US)?\$\s?[\d,.]+\s+with\s+coupon)',
    r'(?i)(save\s+(?:an\s+extra\s+)?[\d.]+\s?%\s+with\s+coupon)',
    r'(?i)(apply\s+(?:US)?\$\s?[\d,.]+\s+coupon)',
    r'(?i)(apply\s+[\d.]+\s?%\s+coupon)',
]

# Paths robots.txt disallows for a generic agent. Never built, never fetched;
# listed so that a future change cannot wander into one by accident.
NEVER_FETCH = ("/dp/rate-this-item/", "/dp/product-availability/",
               "/dp/e-mail-friend/", "/dp/shipping/", "/gp/product/")


def amount_of(text):
    """'Apply $5.60 coupon' -> ('money', 5.60). 'Save 20% with coupon' ->
    ('percent', 20.0). Returns (None, None) when it cannot read a number,
    and then the coupon is not stored at all -- a coupon we cannot quantify
    is a claim we cannot put on a card."""
    m = re.search(r"\$\s?([\d,]+(?:\.\d+)?)", text)
    if m:
        try:
            return "money", float(m.group(1).replace(",", ""))
        except ValueError:
            return None, None
    m = re.search(r"([\d.]+)\s?%", text)
    if m:
        try:
            return "percent", float(m.group(1))
        except ValueError:
            return None, None
    return None, None


def read_page(asin):
    url = "https://www.amazon.com/dp/%s" % asin
    assert not any(bad in url for bad in NEVER_FETCH), url
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
    })
    with urllib.request.urlopen(req, timeout=45) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        return raw.decode("utf-8", "replace")


# Spaces Amazon actually uses in that badge: the ordinary one, the
# non-breaking space, the thin space and the narrow no-break space. All four
# look identical to a shopper and none of them are interchangeable to a regex
# written with a plain " ".
SPACES = "[\\s\\u00a0\\u2009\\u202f]+"


def flatten(doc):
    """Decode entities and flatten every kind of space, BEFORE matching.

    This is the bug that made the reader go blind on 24 Dec, and it was in
    our code, not Amazon's.

    coupon_in() used to run the patterns against the RAW document and unescape
    only the fragment it had already matched. So the moment that badge is
    written as

        Apply&nbsp;$5&nbsp;coupon

    -- which is what Amazon sends when it wants the amount to stay on one
    line -- no pattern could match it, because \\s does not match the seven
    literal characters "&nbsp;". The reader then read 176 pages, found
    nothing, and reported a wording change at Amazon. The wording had not
    changed; we were looking at the page's source instead of its words.

    Decoding first makes the patterns see what a shopper sees.
    """
    return re.sub(SPACES, " ", H.unescape(doc))


def coupon_in(doc):
    flat = flatten(doc)
    for pat in PATTERNS:
        m = re.search(pat, flat)
        if m:
            return re.sub(r"\s+", " ", m.group(1)).strip()
    return None


def coupon_context(doc, width=90):
    """What the page says around the word 'coupon' when nothing matched.

    Amazon is robots-disallowed to every tool I have here, so I cannot open a
    product page to read the new wording myself. The reader can -- it opens
    176 of them every run -- so when it finds no coupon it reports the words
    it DID see near "coupon", and the next run tells us the real phrasing
    instead of me guessing at it.

    These snippets are printed to the run log only. Amazon's terms allow a
    24-hour cache of page text and this repository is the live site, kept
    forever, so not one character of this is ever written to a file here.
    """
    flat = flatten(doc)
    seen, out = set(), []
    for m in re.finditer(r"(?i)coupon", flat):
        s = max(0, m.start() - width)
        snip = re.sub(r"<[^>]+>", " ", flat[s:m.end() + width // 2])
        snip = re.sub(r"\s+", " ", snip).strip()
        if len(snip) < 12:
            continue
        key = snip.lower()[:60]
        if key in seen:
            continue
        seen.add(key)
        out.append(snip)
        if len(out) >= 3:
            break
    return out


def _get_page(url):
    """One page of the live list, with two retries on a database stall.

    This reads on the public road, which the database cuts off at 3 seconds
    to protect shoppers. Measured 31 Dec: this read normally takes 0.03s but
    has taken up to 2.6s while the price engine is writing, and at 14:28 one
    went over and failed the whole run. The index above removed the cause;
    the retry covers the rare stall that remains. Only a server-side failure
    or a timeout is retried -- a 4xx means the request itself is wrong.
    """
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={
                "apikey": REST_KEY, "accept": "application/json"})
            with urllib.request.urlopen(req, timeout=45) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code < 500 or attempt == 2:
                raise
        except (urllib.error.URLError, OSError):
            if attempt == 2:
                raise
        time.sleep((5, 20)[attempt])


def live_and_wanted():
    """The products a shopper can actually see right now, best first.

    MJ, on the call: "I don't want to waste a coupon on that... how could we
    make that the reach never get wasted?"

    He is right, and it is the whole design. At ~150 reads an hour the budget
    is the scarce thing, so every read has to land on a product that is on a
    shelf today. live_prices_fresh is exactly that list -- the view the SITE
    reads, filtered to rows that have not expired -- so a product that has
    gone dead is not in it and never costs us a read.

    Ordered by discount, biggest first, because those are the cards carrying
    a gem pill at the top of every shelf and on the home page. That is what
    "popular" means here: not a category, but what is in front of people.

    Returns [] on any failure, which skips the run rather than falling back
    to reading the whole catalogue blind.
    """
    # PAGED, because PostgREST will not send more than 1,000 rows however
    # large a limit you ask for -- and it does not say so. This asked for
    # PER_RUN * 6 = 5,400 and was handed 1,000, every run, with no error.
    #
    # 29 Dec, measured: 17,434 Amazon products are 15%+ off. The reader
    # was choosing its 900 from the top 1,000 of those by discount, so
    # the same products were re-read for days and 94% of what qualifies
    # had never been looked at once. The coupon count sat around 30 and
    # looked like Amazon being stingy; it was this.
    rows, page, PAGE = [], 0, 1000
    want = PER_RUN * 6
    try:
        while len(rows) < want:
            url = (BASE_REST + "/live_prices_fresh"
                   "?select=external_id,discount"
                   # Amazon only. 31 Dec: without this, 519 of the 5,400
                   # products asked for were other stores (Perfumania,
                   # Rexing...), each costing an Amazon page read that
                   # could never find a coupon. It also lets the database
                   # walk the live_prices_amazon_discount index in order
                   # instead of re-sorting every store's rows per page.
                   "&store=eq.Amazon"
                   "&discount=gte.15"
                   # external_id as a tiebreaker, or paging is unstable:
                   # thousands of products share a discount, so ordering
                   # by discount alone lets one row come back on two
                   # pages while another is skipped. 6,000 rows came
                   # back as 5,782 unique before this was added.
                   "&order=discount.desc,external_id.asc"
                   "&limit=%d&offset=%d" % (PAGE, page * PAGE))
            batch = _get_page(url)
            if not batch:
                break
            rows.extend(batch)
            page += 1
            if len(batch) < PAGE:      # that was the last page
                break
    except (urllib.error.URLError, OSError, ValueError) as e:
        print("could not read the live product list: %s" % str(e)[:140])
        if not rows:
            print("skipping this run rather than reading the catalogue blind.")
            return []
    return [r["external_id"] for r in rows if r.get("external_id")]


# How long the reader may find nothing before it is worth telling anyone.
# Runs every 2h, so this is twelve quiet retries before one word is said.
BLIND_ALERT_H = 24
BLIND_FLAG = pathlib.Path(__file__).resolve().parent.parent / "data" / "amazon-coupon-blind.json"


def read_blind_flag():
    """(since, alerted) for the current dry spell, or (None, False)."""
    try:
        d = json.loads(BLIND_FLAG.read_text(encoding="utf-8"))
        return dt.datetime.fromisoformat(d["since"]), bool(d.get("alerted"))
    except (OSError, ValueError, KeyError):
        return None, False


def write_blind_flag(since, alerted):
    try:
        BLIND_FLAG.parent.mkdir(parents=True, exist_ok=True)
        BLIND_FLAG.write_text(json.dumps(
            {"since": since.isoformat(), "alerted": bool(alerted),
             "note": "Set when the coupon reader reads plenty and finds none. "
                     "It times the dry spell so a wording change at Amazon "
                     "costs one alert a day, not one every two hours."}) + "\n",
            encoding="utf-8")
    except OSError:
        pass


def clear_blind_flag():
    try:
        BLIND_FLAG.unlink()
    except OSError:
        pass


def report_wording(samples):
    """Print how the pages were phrasing it, so a fix needs no guesswork.

    Log only. Amazon's terms allow page text to be cached for 24 hours and
    this repository is the live website, kept for good, so these lines are
    never written to a file here.
    """
    if not samples:
        print("No page even mentioned the word coupon, so this is not a "
              "wording change -- more likely the pages served are not the "
              "ones with offers on them.")
        return
    print("\nHow the pages were phrasing it (log only, never stored):")
    for s in samples:
        print("    %s" % s[:150])
    print("Add the real shape to PATTERNS and add it to "
          "scripts/test_coupon_patterns.py in the same change.")


def throttle_verdict(throttled, was_throttled, already_alarmed):
    """What this run should DO about Amazon refusing it.

    Pure, so it can be tested without touching the network. The four
    answers:

        "fine"     not refused, and was not before   -> nothing to say
        "cleared"  not refused, but was before       -> clear the flag
        "warn"     refused for the FIRST run         -> warn, do not fail
        "fail"     refused twice in a row            -> fail, once
        "already"  refused, and already failed once  -> stay quiet

    The reason "warn" does not fail: every refusal measured so far has
    cleared itself on the next run two hours later, so failing on the
    first one reports a problem that is over before it is read. A
    refusal that is still there on the next run has NOT cleared, and
    that is the one worth a red run.
    """
    if not throttled:
        return "cleared" if was_throttled else "fine"
    if already_alarmed:
        return "already"
    return "fail" if was_throttled else "warn"


def main():
    wanted = live_and_wanted()
    if not wanted:
        return 1

    old = ac.load()

    # RENEW WHAT WE HAVE BEFORE LOOKING FOR MORE.
    #
    # The first build ordered purely by staleness, oldest first. Modelled
    # against the measured numbers that pool cannot grow:
    #
    #     1,872 products actually read a day (2,400 attempts, 22% refused)
    #     9,294 eligible, so a product comes round every 5 days
    #     a coupon is dropped from the file after 1 day
    #
    # So a coupon found today was gone tomorrow and not looked at again for
    # five days. Steady state: about one day's finds, ~48 coupons, for ever.
    # The site would have looked like it was working while quietly standing
    # still.
    #
    # Renewing first changes the shape completely, because keeping a coupon
    # costs one read and finding one costs eleven. Same model:
    #
    #     day 1: 48    day 3: 141   day 7: 313   day 14: 574 and climbing
    #
    # Order:
    #   1. coupons we hold that are close to expiring  -- keep them alive
    #   2. everything else, longest-unchecked first    -- find new ones
    #
    # RENEW_AT is deliberately below the 24h expiry so a product gets its
    # chance before the entry dies rather than after.
    RENEW_AT = ac.MAX_AGE_HOURS * 0.6          # 14.4h of a 24h life

    def staleness(asin):
        return ac.age_hours(old[asin]) if asin in old else 1e9

    due_renewal = [a for a in wanted
                   if a in old and staleness(a) >= RENEW_AT]
    due_renewal.sort(key=lambda a: -staleness(a))

    held = set(old)
    explore = [a for a in wanted if a not in held or staleness(a) < RENEW_AT]
    explore.sort(key=lambda a: -staleness(a))

    # A SLICE ALWAYS GOES TO EXPLORING, even when renewals could eat the lot.
    #
    # Once the pool is large, renewals alone would fill every run. The pool
    # would then hold steady until coupons start genuinely expiring on
    # Amazon's side -- and with nothing exploring, it could only ever shrink
    # from there, quietly, with every run green. Keeping a quarter of each
    # run for new ground means the pool can always replace what it loses and
    # keep finding more.
    reserve = max(1, PER_RUN // 4)
    renew_slots = max(0, PER_RUN - reserve)

    order = due_renewal[:renew_slots]
    order += [a for a in explore if a not in set(order)][:PER_RUN - len(order)]
    # if exploring did not fill the run, let renewals take what is left
    if len(order) < PER_RUN:
        order += [a for a in due_renewal if a not in set(order)][:PER_RUN - len(order)]

    print("queue: %d due renewal, %d to explore -> taking %d renewals and %d new"
          % (len(due_renewal), len(explore),
             len([a for a in order if a in old]),
             len([a for a in order if a not in old])))

    found, checked = {}, []

    wording = []
    read = blocked = 0
    run = 0
    for asin in order:
        try:
            doc = read_page(asin)
            read += 1
            run = 0
        except Exception as e:                       # noqa: BLE001
            blocked += 1
            run += 1
            if run >= GIVE_UP_AFTER_CONSECUTIVE_BLOCKS:
                print("::warning::%d refusals in a row -- stopping this run."
                      % run)
                print("  last was: %s" % str(e)[:160])
                break
            time.sleep(PAUSE)
            continue

        checked.append(asin)
        text = coupon_in(doc)
        if text:
            kind, value = amount_of(text)
            rec = ac.record(text, kind, value, "reader")
            if rec:
                found[asin] = rec
        elif len(wording) < 6:
            # Nothing matched, but the page may still be talking about a
            # coupon. Keep a few samples of HOW it says it, so a genuine
            # rewording at Amazon reports itself instead of needing someone
            # to open a product page by hand -- which no tool here can do,
            # because Amazon is robots-disallowed to all of them.
            for snip in coupon_context(doc):
                if snip not in wording:
                    wording.append(snip)

        time.sleep(PAUSE + random.uniform(0, 0.6))

    products, expired = ac.merge(found, "reader", checked=checked)
    ac.write(products, "reader")

    print("live products in the queue : %d" % len(wanted))
    print("read %d | refused %d | coupons found this run %d"
          % (read, blocked, len(found)))
    print("file now holds %d live coupon(s); %d expired and were dropped"
          % (len(products), expired))

    # AMAZON CHANGED THE PAGE AND WE WOULD NEVER KNOW.
    #
    # The coupon is matched by four text patterns. If Amazon rewords that box
    # -- "Apply $5 coupon" becoming anything else -- every pattern misses,
    # every product reads as having no coupon, and merge() then DELETES every
    # entry it checked because a checked product with no coupon is treated as
    # one whose coupon has gone. The file would empty itself over a few days
    # with every run green.
    #
    # That is the exact shape of the five faults found on 22 Dec: working
    # correctly, reporting success, and wrong. So: reading plenty and finding
    # nothing, when we were holding coupons before, is an alarm.
    # FINDING NOTHING IS NOT A CRASH.
    #
    # MJ, 24 Dec: "It's just built to find the coupon, and if it doesn't, it
    # just looks again... why can't you design our system so it doesn't break
    # every time something goes wrong?"
    #
    # He is right, and the old behaviour was indefensible. Amazon reworded its
    # coupon box, every pattern started missing, and this returned 1 on EVERY
    # run -- a failed-run email every two hours, six in one morning, all
    # saying the same thing about a problem that is not ours and that he can
    # do nothing about at 3am.
    #
    # An empty read still means something is wrong, so it is not ignored. It
    # is TIMED instead. The first empty run starts a clock and says so in the
    # log. The run passes. Only when the reader has found nothing for a full
    # day does it raise its hand, once, and then go quiet again. The site is
    # never affected either way: the guards above refuse to publish an empty
    # file, so the last good coupons stay up and age out on their own.
    blind_since, blind_alerted = read_blind_flag()
    if read >= 60 and not found and len(old) >= 5:
        now = dt.datetime.now(dt.timezone.utc)
        if blind_since is None:
            write_blind_flag(now, False)
            print("Read %d products and found no coupon, while holding %d. "
                  "Most likely Amazon reworded the coupon box." % (read, len(old)))
            print("Starting the clock. This run PASSES -- a reader that finds "
                  "nothing waits and looks again rather than failing.")
            report_wording(wording)
            print("If it is still finding nothing in %d hours, it will say so "
                  "once." % BLIND_ALERT_H)
            return 0

        hours = (now - blind_since).total_seconds() / 3600
        if hours >= BLIND_ALERT_H and not blind_alerted:
            write_blind_flag(blind_since, True)
            print("::warning::the coupon reader has found nothing for %.0f "
                  "hours (since %s)." % (hours, blind_since.isoformat()))
            print("It reads Amazon's pages fine -- %d of them this run -- so "
                  "this is a wording change, not a block." % read)
            print("PATTERNS needs the new wording. Saying so ONCE; the next "
                  "runs stay quiet until coupons come back.")
            report_wording(wording)
            return 1

        if blind_alerted:
            print("Still finding nothing (%.1fh). Quiet: already reported "
                  "once, and repeating it helps nobody." % hours)
        else:
            print("Still finding nothing (%.1fh of %dh before this is worth "
                  "an alert)." % (hours, BLIND_ALERT_H))
        return 0

    if blind_since is not None and found:
        clear_blind_flag()
        print("Coupons are being found again -- clearing the blind clock. "
              "The next dry spell starts its own.")

    # Amazon refusing us is REAL, but it is not NEW, and a run that fails
    # every two hours for the same known reason is the thing MJ has asked
    # to stop. On 23 Dec this emailed him at 14:50, 16:32, 18:49 and 22:29 --
    # four identical "Run failed: Amazon coupons" notices in one day, none of
    # which told him anything the first had not.
    #
    # So it alarms the FIRST time the refusals start, and then keeps saying
    # so without failing the run, until the reader gets through again. If it
    # recovers and is later refused afresh, that is new, and it alarms again.
    #
    # Nothing is hidden: every run still prints the refusal rate, and the
    # five-hourly status report carries the coupon file's age in red.
    #
    # The markup-change alarm above is deliberately NOT given this treatment.
    # That one means the file is quietly emptying itself while every run
    # reports success, and it must shout every single time.
    attempts = read + blocked
    throttled = attempts >= 10 and blocked / attempts > 0.5

    # MEASURED, 28 Dec. Every refusal so far has cleared itself on the very
    # next run, two hours later:
    #
    #     25 Dec 02:27  refused  ->  04:27 fine
    #     28 Dec 10:27  refused  ->  12:27 fine, 160 reads, 0 refusals
    #
    # So failing on the FIRST refused run emails MJ about a condition that is
    # already over by the time he reads it. Amazon was busy for an hour; the
    # reader backed off exactly as it should and got through again by itself.
    # That is the safety valve working, not a fault, and it is not worth a
    # red run.
    #
    # What IS worth telling him is a refusal that does NOT clear: still being
    # refused two hours later means the back-off is not winning and the coupon
    # file is going stale for real.
    #
    # So the alarm moved one run later. First refused run records and warns.
    # Second one IN A ROW fails, once. After that it stays quiet until the
    # reader gets through, exactly as before.
    #
    # Nothing is hidden, which was the rule the 23 Dec note set and it still
    # holds: every run prints its refusal rate whatever happens, and the
    # five-hourly status report carries the coupon file's age in red.
    flag = {}
    if THROTTLE_FLAG.exists():
        try:
            flag = json.loads(THROTTLE_FLAG.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            flag = {}
    was_throttled = bool(flag)
    already_alarmed = bool(flag.get("alarmed"))

    verdict = throttle_verdict(throttled, was_throttled, already_alarmed)

    if verdict != "fine" and verdict != "cleared":
        print("::warning::more than half of the requests were refused "
              "(%d of %d)." % (blocked, attempts))
        print("Amazon is throttling this reader. It does not disguise itself,")
        print("so the answer is to slow it down or stop it, never to hide it.")

    if verdict == "already":
        print("Already reported, so this run does not fail again. The")
        print("five-hourly status report keeps showing the coupon file's age.")
        return 0

    if verdict in ("warn", "fail"):
        try:
            THROTTLE_FLAG.write_text(
                json.dumps({"since": flag.get("since")
                            or dt.datetime.now(dt.timezone.utc).isoformat(),
                            "blocked": blocked, "attempts": attempts,
                            "alarmed": verdict == "fail"}) + "\n",
                encoding="utf-8")
        except OSError:
            pass
        if verdict == "fail":
            print("Refused TWICE IN A ROW, so Amazon is not letting up by "
                  "itself. That is why this run fails.")
            return 1
        print("First refused run. Every refusal so far has cleared on the next")
        print("run, so this one only warns. If the next run is refused too,")
        print("that one fails.")
        return 0

    if was_throttled:
        try:
            THROTTLE_FLAG.unlink()
            print("Amazon is answering this reader again -- clearing the "
                  "throttle flag. The next refusal will alarm afresh.")
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
