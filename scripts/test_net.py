#!/usr/bin/env python3
"""Offline proof that scripts/net.py behaves. No network, runs in ~2 seconds.

Every check here is one of the faults that actually happened or was one step
away on 7 Dec. A test that does not correspond to a real failure is a test
nobody maintains.
"""

import importlib.util
import pathlib
import sys
import time
import urllib.error

spec = importlib.util.spec_from_file_location(
    "net", pathlib.Path(__file__).resolve().parent / "net.py")
net = importlib.util.module_from_spec(spec)
spec.loader.exec_module(net)

passed = failed = 0


def ok(label, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print("  FAIL  %s %s" % (label, detail))


print("budget")
b = net.Budget(10, "t")
ok("starts with ~all of it", 9.0 < b.remaining() <= 10.0, b.remaining())
ok("nothing spent yet", b.spent() < 1.0)
ok("not exhausted", not b.exhausted())
b.check()                                   # must not raise

spent = net.Budget(0.001, "t")
time.sleep(0.01)
ok("exhausted when time is up", spent.exhausted())
try:
    spent.check()
    ok("check() raises when spent", False)
except net.BudgetSpent as exc:
    ok("check() raises when spent", True)
    ok("and says so in words", "budget" in str(exc).lower())

# The 7 Dec fault in miniature: a per-call timeout that outlives the budget.
b2 = net.Budget(5, "t")
ok("per-call timeout is clamped to the budget", b2.timeout_for(120) <= 5.0,
   b2.timeout_for(120))
ok("and is not inflated when the call wants less", b2.timeout_for(2) == 2.0)
ok("never returns zero", net.Budget(0.001, "t").timeout_for(30) >= 1.0)

print("what is worth retrying")
ok("429 yes", net.is_transient(status=429))
ok("500 yes", net.is_transient(status=500))
ok("503 yes", net.is_transient(status=503))
ok("404 no", not net.is_transient(status=404))
ok("401 no", not net.is_transient(status=401))
ok("403 no -- Banggood's 'Not have permission' is an answer",
   not net.is_transient(status=403))
ok("200 no", not net.is_transient(status=200))
ok("timeout yes", net.is_transient(TimeoutError("timed out")))
ok("connection reset yes", net.is_transient(ConnectionResetError()))
ok("HTTPError 503 yes", net.is_transient(
    urllib.error.HTTPError("u", 503, "busy", {}, None)))
ok("HTTPError 404 no", not net.is_transient(
    urllib.error.HTTPError("u", 404, "gone", {}, None)))
ok("a plain bug is not transient", not net.is_transient(ValueError("bug")))

print("attempts")
b3 = net.Budget(30, "t")
seen = [n for n in net.attempts(b3, tries=3, base=0.01)]
ok("gives every attempt when none succeed", seen == [1, 2, 3], seen)
ok("counts the calls", b3.calls == 3, b3.calls)
ok("counts the retries", b3.retries == 2, b3.retries)

b4 = net.Budget(30, "t")
got = []
for n in net.attempts(b4, tries=3, base=0.01):
    got.append(n)
    break                                    # the success path
ok("stops when the caller breaks", got == [1], got)
ok("no retry counted on success", b4.retries == 0, b4.retries)

# The loop must end by itself even if a caller forgets to break, or a run
# that is out of time would spin.
b5 = net.Budget(0.05, "t")
n = 0
try:
    for _ in net.attempts(b5, tries=50, base=0.03):
        n += 1
except net.BudgetSpent:
    pass
ok("a spent budget stops the loop", n < 50, n)

# Backoff must actually wait, or "retry" just means "fail three times fast".
b6 = net.Budget(30, "t")
began = time.monotonic()
for _ in net.attempts(b6, tries=2, base=0.4):
    pass
waited = time.monotonic() - began
ok("backoff waits between tries", waited >= 0.4, "%.2fs" % waited)
ok("but not absurdly", waited < 3.0, "%.2fs" % waited)

print("summary line")
s = net.Budget(10, "check-approved").summary()
ok("names the job", "check-approved" in s, s)

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
