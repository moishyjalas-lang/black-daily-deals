#!/usr/bin/env python3
"""Did the scheduled jobs actually run? A job that stops never fails.

THE GAP THIS CLOSES

Six workflows here have no GitHub schedule. They are fired by Supabase Cron
through the GitHub API, which was a deliberate and good decision -- GitHub's
own schedule is best-effort and silently skips under load, while the Supabase
one is reliable and leaves a row in ops.workflow_dispatch_log.

But it put every scheduled job on this site behind one external trigger, and
nothing watches it. run-failed.yml catches a job that FAILS. Nothing catches
a job that never starts, because a job that never starts produces no failure,
no email, no annotation and no log. The site would simply stop being
refreshed, and the first symptom would be MJ noticing stale deals days later.

This is the watchdog on the watchdog.

WHY IT ASKS GITHUB AND NOT THE DISPATCH LOG

The log records that Supabase SENT the dispatch. That is intent. GitHub's run
history records that the workflow actually RAN, which is the thing that
matters -- a dispatch accepted and then dropped looks healthy in the log and
changes nothing on the site. Asking GitHub also means this needs no Supabase
credentials and keeps working if Supabase is the thing that is down.

THE TOLERANCES ARE MEASURED, NOT GUESSED

From 14 days of ops.workflow_dispatch_log on 23 Dec:

    refresh-products.yml    111 gaps, every one exactly 3.00h
    post-to-bluesky.yml      40 gaps, median 4.00h, max 16.00h
    post-to-facebook.yml     40 gaps, median 4.00h, max 16.00h
    health-check.yml         13 gaps, every one exactly 24.00h
    morning-briefing.yml     13 gaps, every one exactly 24.00h
    refresh-rakuten.yml      13 gaps, every one exactly 24.00h

The posters' 16-hour maximum is not drift -- it is the Friday-to-Saturday
quiet window, and a tolerance that ignored it would cry wolf every week. So
their limit sits above it with room to spare, and the rest get roughly double
their interval: long enough that one missed firing is not an alarm, short
enough that a dead trigger is caught the same day.
"""
import json
import os
import pathlib
import subprocess
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

REPO = "moishyjalas-lang/black-daily-deals"

# workflow file -> (how often it should run, how late is too late), in hours.
WATCHED = {
    "refresh-products.yml":  (3,  9),
    "post-to-bluesky.yml":   (4,  30),   # clears the 16h weekly quiet window
    "post-to-facebook.yml":  (4,  30),
    "health-check.yml":      (24, 50),
    "morning-briefing.yml":  (24, 50),
    "refresh-rakuten.yml":   (24, 50),
    # These two carry their own GitHub cron rather than the Supabase one, so
    # they are watched for a different reason: to catch a schedule someone
    # edits or comments out. That has happened once already -- health-check's
    # GitHub cron is commented out in its own file, which is correct now but
    # would be invisible if it were not.
    "refresh-coupons.yml":   (3,  11),
    "price-health.yml":      (6,  20),
    "backup-price-history.yml": (24, 50),
    "amazon-coupons.yml":    (2,  7),
    # The sweep that fills every shelf was NOT watched until 28 Dec, which
    # means the one job the whole catalogue depends on could have stopped
    # quietly. It now has three slots a day (07:43, 16:19, 00:11) with a
    # six-hour guard, so eight hours apart is the shape; twenty hours late
    # means two slots in a row did nothing.
    "amazon-topup.yml":      (8,  20),
    # The job that finds Amazon products we do not have yet. Supabase Cron
    # fires it every three hours since 1 Jan; eight hours silent means two
    # runs in a row did not start.
    "discover.yml":          (3,  8),
}

# HOW STALE IS THE DATA ITSELF, which is a different question from whether a
# job ran. A workflow can run, succeed, and still write nothing useful.
#
# MJ, 28 Dec: "Add a watchdog that alerts once if data goes over 3 hours
# stale."
#
# The measure is the NEWEST row, not the average. Most rows are deliberately
# older than three hours -- the price engine rechecks each id every seven
# hours by design, so on any healthy day only about a fifth of the catalogue
# was touched in the last three. What must never happen is the newest row
# ageing past three hours, because that means nothing at all is being
# written any more.
FRESH_LIMIT_HOURS = 3

# Where the staleness alarm remembers itself, so it speaks once and not every
# time it looks.
#
# The coupon reader learned this on 23 Dec: it emailed MJ four times in one
# day about the same condition, and the rule that came out of it was warn
# first, fail ONCE on the second look in a row, then stay quiet until it
# recovers. Same condition, same shape, same file pattern -- the only
# difference is which thing is being watched.
#
# "Alerts once" is MJ's own wording for this watchdog, and this is what makes
# it once rather than once every three hours.
STALE_FLAG = (pathlib.Path(__file__).resolve().parent.parent
              / "data" / "stale-alarm.json")
# The VIEW, not the table. The anon role's access to live_prices itself was
# revoked on purpose, so asking for the table returns an HTTP error that has
# nothing to do with how fresh anything is. live_prices_fresh is what the
# site's own cards read, which also makes this check the shopper's view.
LIVE_PRICES = ("https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1/"
               "live_prices_fresh"
               "?select=fetched_at&order=fetched_at.desc&limit=1")
REST_KEY = os.environ.get(
    "SUPABASE_PUBLISHABLE_KEY",
    "sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j")


def newest_price_age_hours():
    """Hours since the most recent price row. None if it cannot be read.

    Unreadable is not the same as stale: Supabase being unreachable from a
    runner is its own problem and says nothing about the data, so this
    returns None and the caller stays quiet rather than crying wolf.
    """
    req = urllib.request.Request(LIVE_PRICES, headers={
        "apikey": REST_KEY, "accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            rows = json.loads(r.read())
    except Exception as exc:                     # noqa: BLE001
        print("  could not read live_prices (%s) -- not treating that as "
              "stale data" % type(exc).__name__)
        return None
    if not rows:
        return None
    when = datetime.fromisoformat(
        str(rows[0]["fetched_at"]).replace("Z", "+00:00"))
    return (datetime.now(timezone.utc) - when).total_seconds() / 3600


def last_run(workflow):
    """When did this workflow last actually start? None if never."""
    r = subprocess.run(
        ["gh", "api",
         "repos/%s/actions/workflows/%s/runs?per_page=1" % (REPO, workflow),
         "--jq", ".workflow_runs[0].created_at // empty"],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        return False, (r.stderr or "").strip()[:200]
    s = r.stdout.strip()
    if not s:
        return None, "no runs recorded"
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")), ""
    except ValueError:
        return False, "could not read the timestamp: %r" % s


def main():
    now = datetime.now(timezone.utc)
    late, unknown, ok = [], [], []

    for wf, (every, limit) in sorted(WATCHED.items()):
        when, why = last_run(wf)
        if when is False or when is None:
            unknown.append((wf, why))
            continue
        hours = (now - when).total_seconds() / 3600
        if hours > limit:
            late.append((wf, hours, every, limit))
        else:
            ok.append((wf, hours, every))

    for wf, hours, every in sorted(ok, key=lambda x: -x[1]):
        print("  ok    %-24s ran %5.1fh ago (every %dh)" % (wf, hours, every))
    for wf, why in unknown:
        print("  ?     %-24s %s" % (wf, why))
    for wf, hours, every, limit in late:
        print("  LATE  %-24s ran %5.1fh ago (every %dh, limit %dh)"
              % (wf, hours, every, limit))

    # The data's own age, which a job running on time does not guarantee.
    stale = False
    age = newest_price_age_hours()
    if age is not None:
        shape = "ok   " if age <= FRESH_LIMIT_HOURS else "STALE"
        print("  %s %-24s newest price row is %4.1fh old (limit %dh)"
              % (shape, "live_prices", age, FRESH_LIMIT_HOURS))
        if age > FRESH_LIMIT_HOURS:
            stale = True

    # The flag carries TWO facts, not one: that it was stale last look, and
    # whether MJ has already been told. A first version tracked only the
    # first, so the second look alarmed, and so did the third and the fourth
    # -- three emails for one episode, which is the exact thing this is
    # supposed to prevent.
    flag = {}
    if STALE_FLAG.exists():
        try:
            flag = json.loads(STALE_FLAG.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            flag = {}
    was_stale = bool(flag)
    already_alarmed = bool(flag.get("alarmed"))

    is_stale = stale          # what is true of the data
    speak = False             # whether this run should raise it

    if stale and already_alarmed:
        print()
        print("The newest price row is %.1fh old, and this was already" % age)
        print("reported. Staying quiet until it recovers.")
    elif stale:
        if not was_stale:
            # First look. Say it, record it, do not fail -- a run in flight
            # can close a three-hour gap by itself, and the sweep takes
            # nearly two hours, so one look is not yet a problem.
            try:
                STALE_FLAG.write_text(json.dumps({
                    "since": datetime.now(timezone.utc).isoformat(),
                    "ageHours": round(age, 1),
                    "alarmed": False}) + "\n", encoding="utf-8")
            except OSError:
                pass
            print()
            print("The newest price row is %.1fh old. Noting it and looking"
                  % age)
            print("again next time rather than raising it now -- a sweep in")
            print("flight closes a gap like this by itself.")
        else:
            # Second look in a row. This is the one that speaks, once.
            try:
                STALE_FLAG.write_text(json.dumps({
                    "since": flag.get("since")
                    or datetime.now(timezone.utc).isoformat(),
                    "ageHours": round(age, 1),
                    "alarmed": True}) + "\n", encoding="utf-8")
            except OSError:
                pass
            speak = True
            print()
            print("ALERT: the newest price row is %.1f hours old." % age)
        print("Every scheduled job above may be running and still leave this")
        print("true: a run can succeed and write nothing. Nothing on the site")
        print("is wrong -- cards demote any price past 24 hours by themselves")
        print("and the live view drops a row the moment it expires -- but new")
        print("prices have stopped arriving, and that is worth one look.")

    if late:
        print()
        print("ALERT: %d scheduled job(s) have not run when they should have."
              % len(late))
        print("Nothing failed. They did not start, which produces no failure,")
        print("no email and no log -- which is the whole reason this check is")
        print("here.")
        print()
        if len(late) >= 3:
            print("Three or more at once means the trigger itself, not the")
            print("jobs. Most of these have no GitHub schedule: Supabase Cron")
            print("fires them through the GitHub API. Look there first --")
            print("Supabase -> Integrations -> Cron, and the rows in")
            print("ops.workflow_dispatch_log, whose http_status says whether")
            print("GitHub accepted the dispatch.")
        else:
            print("One or two means that job, not the trigger. Check whether")
            print("its schedule was edited, and whether its last run failed in")
            print("a way that left the next one blocked.")
        return 1

    if unknown:
        print()
        print("Could not read the run history for %d workflow(s) above."
              % len(unknown))
        print("Not treated as an alarm -- a renamed file reads the same way as")
        print("a dead one, and crying wolf on a rename would teach us to")
        print("ignore this check.")

    if not is_stale and was_stale and age is not None:
        try:
            STALE_FLAG.unlink()
            print("  data is moving again -- clearing the staleness flag")
        except OSError:
            pass

    if speak:
        # Reached only when every job ran on time and the data is still
        # frozen -- which is the case this check was blind to before, and the
        # one most likely to go unnoticed, because nothing anywhere failed.
        print()
        print("Every watched job ran inside its window, so this is not a dead")
        print("schedule. Something is running and writing nothing.")
        return 1

    print()
    if age is None:
        # Said plainly rather than folded into a pass. A check that reports
        # "all good" about something it could not read is worse than one that
        # says nothing, because it is believed.
        print("All %d watched job(s) have run inside their window. The data's"
              % len(ok))
        print("own age could NOT be read this time, so it is not vouched for.")
    else:
        print("All %d watched job(s) have run inside their window, and the"
              % len(ok))
        print("newest price row is %.1fh old (limit %dh)."
              % (age, FRESH_LIMIT_HOURS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
