#!/usr/bin/env python3
"""Did the scheduled work actually achieve anything?

The other seventeen checks in the daily self-check all inspect the live site:
links, tags, canonicals, secrets, tracking. Every one of them passed on 3 Dec
2026 while the deal digest had run five days straight and sent to nobody, the
weekly digest had never run at all, and five consecutive digests carried an
identical subject line. Nothing was wrong with the site. Everything was wrong
with the machinery, and nothing was watching the machinery.

That is bug-register Class A -- "verified the action, not the result" -- and
this script is the check for it.

All the real work is in public.job_health() in the database, because only the
database can see cron.job_run_details. This reads it through PostgREST with
the publishable key, which is public by design and already sits in the site's
JavaScript, so no new secret had to be created for CI.

Exit codes:
  0  healthy, or warnings only
  1  at least one critical finding -- the workflow fails and GitHub emails the
     repository owner, which is the alerting path that already works
  2  could not reach the database (reported, but never fails the build: an
     outage at Supabase is not a fault in our site, and a check that fails on
     someone else's downtime teaches people to ignore it)
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

PROJECT = "ncdmhmgkurfphdrjvhin"
# Public by design -- it is served in the site's own JS. It grants nothing
# beyond what the anon role may already do, and job_health() returns no
# personal data: no addresses, no names, no subscriber counts.
ANON_KEY = "sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j"
URL = f"https://{PROJECT}.supabase.co/rest/v1/rpc/job_health"
TIMEOUT = 30


def fetch() -> list[dict]:
    req = urllib.request.Request(
        URL,
        data=b"{}",
        headers={
            "apikey": ANON_KEY,
            "Authorization": f"Bearer {ANON_KEY}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    try:
        findings = fetch()
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        print(f"  !  could not reach the job-health endpoint: {e}")
        print("     Not failing the build: an outage upstream is not a fault here.")
        return 2
    except json.JSONDecodeError as e:
        print(f"  !  job-health returned something that is not JSON: {e}")
        return 2

    if not isinstance(findings, list):
        print(f"  !  unexpected shape from job_health(): {findings!r}")
        return 2

    critical = [f for f in findings if f.get("severity") == "critical"]
    warn = [f for f in findings if f.get("severity") == "warn"]

    for f in critical:
        print(f"  FAIL  [{f.get('area')}] {f.get('detail')}")
    for f in warn:
        print(f"  warn  [{f.get('area')}] {f.get('detail')}")

    if not findings:
        print("  ok    every scheduled job has run recently and produced a result")

    print()
    print(f"Scheduled-work check: {len(critical)} critical, {len(warn)} warning(s).")

    if critical:
        print()
        print("A job ran and achieved nothing, or stopped running altogether.")
        print("Look at digest_runs and cron.job_run_details for the detail.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
