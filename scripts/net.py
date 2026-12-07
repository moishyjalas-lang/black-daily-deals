#!/usr/bin/env python3
"""One way to call an outside service. Time-limited, budgeted, retried.

WHY THIS EXISTS
---------------
7 Dec 2026: the CJ refresh sat 35+ minutes on one step and the run had to be
abandoned. Nothing was wrong with the step's code. Each curl was capped at
--max-time 120, but check-approved.py makes one call per advertiser and
NOTHING capped the total. Twenty slow answers is forty minutes, and the only
remaining ceiling was GitHub's six-hour kill, by which time the site is stale
and the next refresh is queued behind a job nobody is watching.

A survey of the importers the same day found the shape of the problem:

    19 outside call sites across 6 scripts.
    3 of them had any timeout at all.
    0 had a retry.
    0 had a total budget.

So a slow service could hang a run, and a single blip could fail one — the
two opposite faults, both from the same gap.

THE THREE RULES THIS ENFORCES
-----------------------------
1. Every call has a deadline. No call waits forever.
2. Every RUN has a budget. Fifty well-behaved calls that are each merely slow
   must not add up to an abandoned refresh. When the budget is gone the caller
   is told, cleanly, and can publish what it already has.
3. Retry only what retrying can fix. A timeout, a dropped connection, a 429
   or a 5xx is the service having a moment. A 401 or a 404 is an answer, and
   asking again just wastes the budget.

WHAT IT DELIBERATELY DOES NOT DO
--------------------------------
It does not replace each importer's transport. check-approved.py calls curl
through subprocess for its own reasons; import-cj.py uses urllib. Rewriting
those is a change with no upside and real risk. This wraps whatever the
caller already does, so adoption is one line per call site and the behaviour
under test stays the behaviour in production.
"""

import random
import time
import urllib.error

__all__ = ["Budget", "BudgetSpent", "attempts", "is_transient"]


class BudgetSpent(Exception):
    """The run's total time budget is gone. Not an error in the service."""


class Budget:
    """A run's total allowance for talking to the outside world.

    Per-call timeouts cannot express "this whole job must finish". A budget
    can, and it is the thing that was missing on 7 Dec.

        budget = Budget(360, "check-approved")
        for attempt in attempts(budget, label="advertiser %s" % aid):
            ...

    `remaining()` is also useful as a per-call timeout, so the last call
    cannot overshoot the budget it is spending from.
    """

    def __init__(self, total_seconds, label=""):
        self.total = float(total_seconds)
        self.label = label
        self.started = time.monotonic()
        self.calls = 0
        self.retries = 0

    def spent(self):
        return time.monotonic() - self.started

    def remaining(self):
        return max(0.0, self.total - self.spent())

    def exhausted(self):
        return self.remaining() <= 0

    def check(self):
        if self.exhausted():
            raise BudgetSpent(
                "%s: the %.0fs budget for outside calls is gone after %d call(s). "
                "Stopping here rather than running on. Whatever has already been "
                "collected is still good." % (self.label, self.total, self.calls))

    def timeout_for(self, want):
        """A per-call timeout that cannot outlive the budget."""
        return max(1.0, min(float(want), self.remaining()))

    def summary(self):
        return ("%s: %d call(s), %d retr%s, %.0fs of %.0fs used"
                % (self.label, self.calls, self.retries,
                   "y" if self.retries == 1 else "ies",
                   self.spent(), self.total))


def is_transient(exc=None, status=None):
    """Is this worth asking again, or is it the answer?

    Retrying a 404 does not make the page exist. Retrying a 503 often works.
    """
    if status is not None:
        # 429 = being asked to slow down. 5xx = their side is unwell.
        return status == 429 or 500 <= int(status) <= 599
    if exc is None:
        return False
    if isinstance(exc, urllib.error.HTTPError):
        return is_transient(status=exc.code)
    # A URLError wraps a socket problem: refused, reset, DNS, timed out.
    if isinstance(exc, (urllib.error.URLError, TimeoutError, ConnectionError)):
        return True
    return isinstance(exc, OSError)


def attempts(budget, tries=3, base=1.5, label=""):
    """Yield attempt numbers, with backoff between them, inside the budget.

    Use it around whatever call the caller already makes:

        for attempt in attempts(budget, label="CJ advertisers page 2"):
            try:
                body = curl(url, timeout=budget.timeout_for(30))
                break                      # worked: leave the loop
            except Exception as exc:
                if not is_transient(exc):
                    raise                  # a real answer, not a blip
                if attempt == LAST:
                    raise

    The loop ends on its own when the tries run out, so a caller that forgets
    to break still terminates. Sleeps are jittered, because every importer
    retrying in lockstep is how a service that was recovering gets knocked
    over again.
    """
    for attempt in range(1, int(tries) + 1):
        budget.check()
        budget.calls += 1
        yield attempt
        # Reached only when the caller did NOT break: the attempt failed.
        if attempt < tries:
            budget.retries += 1
            pause = min(base * (2 ** (attempt - 1)), 20.0)
            pause += random.uniform(0, pause * 0.25)      # jitter
            if pause >= budget.remaining():
                budget.check()                            # raises BudgetSpent
                return
            if label:
                print("  retry %d/%d for %s in %.1fs"
                      % (attempt, tries - 1, label, pause))
            time.sleep(pause)
