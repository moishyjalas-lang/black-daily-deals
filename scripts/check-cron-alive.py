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
import subprocess
import sys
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
}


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

    print()
    print("All %d watched job(s) have run inside their window." % len(ok))
    return 0


if __name__ == "__main__":
    sys.exit(main())
