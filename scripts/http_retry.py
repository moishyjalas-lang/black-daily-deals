#!/usr/bin/env python3
"""Retry a request that failed for a reason that will pass.

WHY THIS EXISTS
---------------
MJ, 22 Dec: "Make a failed run alert me, and recover on its own when the
failure is temporary."

Most of what fails in these jobs is not temporary -- a staged run log, a
missing permission, a missing label -- and those are fixed at the cause, not
retried. But two things genuinely are temporary, and both turn a finished
run into a failure email:

  * Amazon's token endpoint. Every Amazon job starts by trading the client
    id and secret for a token. One copy of that call, no retry, and nothing
    downstream happens without it. A single connection reset there throws
    away the whole run before it has asked Amazon anything.

  * A 5xx or a reset mid-run. `search()` already turns 429 into a throttle
    the caller backs off from, but every other exception came back as an
    empty page, indistinguishable from "this search has no deals". Enough of
    those and the "only N products came back - refusing to overwrite the
    site" guard fires, which is correct behaviour on bad input and a failed
    run on a blip.

WHAT IT DOES NOT DO
-------------------
It does not retry a 4xx other than 429 and 408. A 401 is wrong credentials
and a 400 is a wrong request; retrying either just takes longer to fail, and
hides the real reason behind a timeout.

Usage:
    from http_retry import with_retry
    token = with_retry(lambda: get_token(cid, secret), what="Amazon token")
"""

import random
import sys
import time
import urllib.error

# 429 too many requests, 408 request timeout, and the 5xx family. Everything
# else is us, not them.
PASSING = {408, 429, 500, 502, 503, 504, 509, 522, 524}


def transient(exc) -> bool:
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code in PASSING
    if isinstance(exc, urllib.error.URLError):
        return True                      # DNS, refused, reset, unreachable
    if isinstance(exc, (TimeoutError, ConnectionError, OSError)):
        return True
    return False


def with_retry(call, what="request", tries=4, first_wait=2.0, log=print):
    """Run call(). Retry a transient failure with growing waits, then raise.

    Waits are 2s, 4s, 8s with a little jitter, so two jobs that were
    throttled at the same moment do not come back at the same moment.
    """
    last = None
    for attempt in range(1, tries + 1):
        try:
            return call()
        except Exception as exc:         # noqa: BLE001 - re-raised below
            last = exc
            if not transient(exc) or attempt == tries:
                raise
            wait = first_wait * (2 ** (attempt - 1))
            wait += random.uniform(0, wait / 2)
            log("    %s failed (%s) - waiting %.1fs, attempt %d of %d"
                % (what, type(exc).__name__, wait, attempt + 1, tries))
            sys.stdout.flush()
            time.sleep(wait)
    raise last
