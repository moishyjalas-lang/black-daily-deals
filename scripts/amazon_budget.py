"""The shared Amazon call budget, for the GitHub jobs.

WHY, 31 Dec 2026

Every call to Amazon's Creators API on this account -- the price engine
every 5 minutes, and the GitHub jobs (shelf check, discovery, top-up, the
partner price refresh) -- comes out of one daily allowance from Amazon. The
engine alone is sized to about 12,670 calls a day; the jobs called the same
account on top with nobody counting. That is how the account gets throttled,
and a throttled engine means stale homepage prices.

Now one budget lives in the database (ops.amazon_take). The engine takes
from it before each run. Each job takes from it here, ten calls at a time,
through the signed ingest door, and gives back what it did not use. The jobs
together may use a capped share (ops.amazon_budget.jobs_max); the engine has
the rest, so a job can never starve the homepage.

HOW A JOB USES IT

    import amazon_budget
    budget = amazon_budget.Budget("shelf-check")
    for chunk in ...:
        if not budget.spend():          # False: today's share is used up
            print("Amazon budget reached; run again to carry on")
            break
        call_amazon(chunk)
        if throttled: budget.throttled()
    budget.close()                      # gives back what was not used

spend() returning False is NOT "Amazon has no such product". A job must stop
asking and keep what it has, exactly as it does when it runs out of time.

SHARES, 31 Dec 2026

The jobs' 3,000 calls were first come, first served. On 31 Dec the shelf check
spent 2,505 of them re-reading products already on shelves, and the discovery
and partner price runs after it were refused every call. MOST_PER_RUN below is
the most one run of a job may spend. Over a day, with the top-up three times,
discovery eight and the partner prices about six:

    1,050 top-up + 650 shelf check + 960 discovery + 306 partner = 2,966

Run outside GitHub (by hand, with no identity), it does not refuse: it
counts locally and says so, because nobody can take from the shared budget
without the signed identity.
"""
import atexit
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ingest  # noqa: E402

CHUNK = 10   # calls taken from the database at a time

# The most one run may spend. Discovery and partner prices size themselves.
MOST_PER_RUN = {"amazon-topup": 350, "shelf-check": 650}


class Budget:
    def __init__(self, source):
        self.source = source
        self.held = 0          # taken from the database, not yet spent
        self.spent = 0
        self.throttles = 0
        self.exhausted = False
        self.most = MOST_PER_RUN.get(source)
        self.shared = ingest.available()
        if not self.shared:
            print(f"[amazon budget] {source}: no GitHub identity, counting locally only")
        atexit.register(self.close)

    def _take(self, want):
        out = ingest.call({"op": "amazon.take", "source": self.source, "want": want})
        return int(out.get("granted") or 0)

    def spend(self, n=1):
        """True if n calls may be made now. False once the share is used up."""
        if self.most is not None and self.spent + n > self.most:
            if not self.exhausted:
                print(f"[amazon budget] {self.source}: this run's {self.most} "
                      f"calls are spent; the rest is for the other jobs")
            self.exhausted = True
            return False
        if not self.shared:
            self.spent += n
            return True
        if self.exhausted:
            return False
        if self.held < n:
            try:
                self.held += self._take(max(CHUNK, n - self.held))
            except Exception as exc:   # budget unreachable: be safe, do not call
                print(f"[amazon budget] {self.source}: budget unreachable ({exc}); stopping")
                self.exhausted = True
                return False
        if self.held < n:
            self.exhausted = True
            print(f"[amazon budget] {self.source}: today's share is used up "
                  f"after {self.spent} call(s)")
            return False
        self.held -= n
        self.spent += n
        return True

    def throttled(self):
        self.throttles += 1

    def close(self):
        if not self.shared or (self.held <= 0 and self.throttles <= 0):
            return
        try:
            ingest.call({"op": "amazon.note", "source": self.source,
                         "unused": self.held, "throttled": self.throttles})
            self.held, self.throttles = 0, 0
        except Exception as exc:
            print(f"[amazon budget] {self.source}: could not give back ({exc})")
