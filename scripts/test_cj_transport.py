#!/usr/bin/env python3
"""A silent zero and a rejected token must never look the same.

WHAT WENT WRONG, 24 Dec 2026

CJ returned 0 products on three consecutive runs. Every store printed

    Tech For Less               0        0

with the reason column blank, and the run failed on "Only 0 products came back
-- refusing to overwrite the site." The guard did its job. Nobody could tell
why, and that is the bug: the catalogue was going stale while every workflow
reported honestly and said nothing useful.

The cause was in gql():

    try:    return json.loads(r.stdout)
    except: return {"_raw": r.stdout[:400]}

curl's exit code was never looked at, the HTTP status was never asked for, and
a non-JSON body became a dict with no "data" and no "errors" -- which the
caller read as "this store has no products" and broke out of the loop with no
reason recorded. A dead network, a rejected token, a rate-limit and a 502 HTML
page were all indistinguishable from an empty shelf.

WHAT THIS TESTS

interpret_cj_response() is the pure half, split out so it can be driven with
fake replies. CJ_PAT is a GitHub secret and is not on this machine, so the real
API cannot be called from here -- which is exactly why the failure modes have
to be testable without it.

The last two cases matter as much as the first five: a genuinely empty result
must NOT be reported as a failure, or every quiet store would cry wolf.
"""
import importlib.util
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

spec = importlib.util.spec_from_file_location("icj", HERE / "import-cj.py")
icj = importlib.util.module_from_spec(spec)
sys.modules["icj"] = icj
spec.loader.exec_module(icj)

interpret = icj.interpret_cj_response

passed = failed = 0


def check(label, got, want_error, must_mention=()):
    """want_error: True if this reply must be reported as a failure."""
    global passed, failed
    is_error = "_error" in got
    ok = (is_error == want_error)
    if ok and want_error:
        blob = got["_error"].lower()
        for word in must_mention:
            if word.lower() not in blob:
                ok = False
                break
    if ok:
        passed += 1
        detail = (got.get("_error") or "")[:58]
        print("  ok    %-42s %s" % (label, detail))
    else:
        failed += 1
        print("  FAIL  %-42s got=%s" % (label, json.dumps(got)[:80]))


def body(payload, status="200"):
    """curl is asked for the status on its own last line (-w)."""
    return payload + "\n" + status


print("interpret_cj_response() -- what did CJ actually say?\n")

# 1. the network never answered
check("curl exited non-zero",
      interpret(6, "", "curl: (6) Could not resolve host: ads.api.cj.com"),
      True, ("curl", "6"))

# 2. the token was rejected -- the one that needs a human
check("HTTP 401, token rejected",
      interpret(0, body('{"message":"Unauthorized"}', "401")),
      True, ("401",))

check("HTTP 403, forbidden",
      interpret(0, body('{"message":"Forbidden"}', "403")),
      True, ("403",))

# 3. rate limited -- retryable, but must still be said out loud
check("HTTP 429, rate limited",
      interpret(0, body('{"message":"Too Many Requests"}', "429")),
      True, ("429",))

# 4. a gateway or firewall page instead of JSON
check("HTTP 502 with an HTML body",
      interpret(0, body("<html><head><title>502 Bad Gateway</title></head></html>", "502")),
      True, ("502",))

check("HTTP 200 but the body is HTML",
      interpret(0, body("<!DOCTYPE html><html>Checking your browser</html>", "200")),
      True, ("json",))

# 5. CJ answered properly and said no
check("GraphQL errors array",
      interpret(0, body('{"errors":[{"message":"Invalid partnerId"}]}', "200")),
      True, ("invalid partnerid",))

# 6. AND THE OTHER HALF: a real, empty, successful answer is NOT a failure
check("valid reply, genuinely no products",
      interpret(0, body('{"data":{"products":{"totalCount":0,"count":0,"resultList":[]}}}', "200")),
      False)

check("valid reply with products",
      interpret(0, body('{"data":{"products":{"totalCount":1,"count":1,'
                        '"resultList":[{"title":"A thing"}]}}}', "200")),
      False)

# 7. the shape the caller depends on survives
good = interpret(0, body('{"data":{"products":{"resultList":[{"title":"A thing"}]}}}', "200"))
rows = ((good.get("data") or {}).get("products") or {}).get("resultList") or []
check("caller can still read resultList", {} if len(rows) == 1 else {"_error": "shape changed"}, False)

# 8. an empty body with a good status is still not JSON
check("empty body",
      interpret(0, body("", "200")),
      True, ("json",))


print("\nfailure_hint() -- does it send a human to the right place?\n")

hint = icj.failure_hint


def hint_check(label, failures, must_say, must_not_say=(), maintenance=None):
    global passed, failed
    got = hint(failures, maintenance)
    ok = must_say.lower() in got.lower()
    for bad in must_not_say:
        if bad.lower() in got.lower():
            ok = False
    if ok:
        passed += 1
        print("  ok    %-42s %s" % (label, got[:50]))
    else:
        failed += 1
        print("  FAIL  %-42s %r" % (label, got[:70]))


# The one that matters most: an expired token must send him to a LOGIN,
# and must never be described as a rate limit he should wait out.
hint_check("401 -> says the token expired",
           [("Tech For Less", "CJ answered HTTP 401: Unauthorized")],
           "expired", must_not_say=("rate limited", "wait"))
hint_check("403 -> same",
           [("GameFly", "CJ answered HTTP 403: Forbidden")],
           "expired")
hint_check("429 -> says wait, not expired",
           [("Diecast", "CJ answered HTTP 429: Too Many Requests")],
           "rate limited", must_not_say=("expired",))
hint_check("HTML body -> says it is their end",
           [("DHGate", "CJ did not return JSON (HTTP 200): <html>")],
           "their end", must_not_say=("expired",))
hint_check("curl exit -> says the network",
           [("UNice", "curl exited 6: could not resolve host")],
           "network", must_not_say=("expired",))
hint_check("graphql -> says the query was rejected",
           [("Torras", "CJ GraphQL error: Invalid partnerId")],
           "rejected the query", must_not_say=("expired",))

# a mixed batch where auth is present must still lead with the token
hint_check("mixed, auth present -> still the token",
           [("A", "CJ answered HTTP 429: slow down"),
            ("B", "CJ answered HTTP 401: Unauthorized")],
           "expired")

# ---------------------------------------------------------------------------
# THE ONE THAT COST MJ A TRIP TO CJ'S LOGIN PAGE, 24 Dec.
#
# CJ's maintenance window answers 403 "Could not authenticate given token" --
# the same words a revoked token produces. The hint said the token had expired
# and he was most of the way to issuing a new one when he found CJ's notice:
# "the CJ Account Manager and data feeds are temporarily unavailable."
#
# The two causes have OPPOSITE actions: go and log in, versus do nothing and
# wait. So a 403 on its own must never pick one.
# ---------------------------------------------------------------------------
# must_not_say is the ACCUSATION, not the word: the maintenance line says
# "this is NOT an expired token", so banning the bare word would fail a
# correct message.
hint_check("403 + CJ is down -> blames maintenance",
           [("Tech For Less", "CJ answered HTTP 403: Could not authenticate given token")],
           "maintenance window", must_not_say=("most likely expired",),
           maintenance=True)
hint_check("403 + CJ is down -> tells him to do nothing",
           [("A", "CJ answered HTTP 403: x")], "do nothing", maintenance=True)

hint_check("403 + CJ is up -> then it IS the token",
           [("Tech For Less", "CJ answered HTTP 403: Could not authenticate given token")],
           "expired", maintenance=False)
hint_check("403 + cannot tell -> names BOTH, commits to neither",
           [("Tech For Less", "CJ answered HTTP 403: x")],
           "either")

# nothing recognisable: say nothing rather than guess
got = hint([("X", "something nobody has seen before")])
if got == "":
    passed += 1
    print("  ok    %-42s (stays quiet)" % "unknown failure -> no invented advice")
else:
    failed += 1
    print("  FAIL  %-42s %r" % ("unknown failure", got))


print("\ncj_in_maintenance() -- is CJ down, or is it us?\n")

maint = icj.cj_in_maintenance


def maint_check(label, prober, want):
    global passed, failed
    got = maint(prober)
    if got is want:
        passed += 1
        print("  ok    %-46s %s" % (label, got))
    else:
        failed += 1
        print("  FAIL  %-46s got %r want %r" % (label, got, want))


maint_check("503 from members.cj.com = down",
            lambda u: (503, "<h1>Maintenance</h1>"), True)
maint_check("200 with the notice still counts as down",
            lambda u: (200, "the CJ Account Manager and data feeds are "
                            "temporarily unavailable"), True)
maint_check("routine maintenance wording counts",
            lambda u: (200, "Due to planned routine maintenance"), True)
maint_check("plain 200 = CJ is up",
            lambda u: (200, "<html>Sign in</html>"), False)
# None is a THIRD answer: not knowing must never be read as "CJ is fine"
maint_check("unreachable = cannot tell, not 'up'",
            lambda u: (None, ""), None)
maint_check("a prober that throws = cannot tell",
            lambda u: (_ for _ in ()).throw(RuntimeError("boom")), None)
maint_check("an odd status = cannot tell",
            lambda u: (418, "teapot"), None)

print("\nrun health -- how many runs IN A ROW has a store been dark?\n")

upd, esc, rec = icj.update_run_health, icj.escalations, icj.recoveries
T = "2026-12-24T04:00:00Z"


def led_check(label, cond):
    global passed, failed
    if cond:
        passed += 1
        print("  ok    %s" % label)
    else:
        failed += 1
        print("  FAIL  %s" % label)


# a first failure is a blip and must NOT shout
l1 = upd({}, ["GameFly"], [("Tech For Less", "CJ answered HTTP 502: ...")], T)
led_check("1st failure counts 1", l1["stores"]["Tech For Less"]["consecutive_failures"] == 1)
led_check("1st failure does not escalate", esc(l1) == [])
led_check("a healthy store sits at 0", l1["stores"]["GameFly"]["consecutive_failures"] == 0)

# second still a blip
l2 = upd(l1, ["GameFly"], [("Tech For Less", "CJ answered HTTP 502: ...")], T)
led_check("2nd failure counts 2", l2["stores"]["Tech For Less"]["consecutive_failures"] == 2)
led_check("2nd failure does not escalate", esc(l2) == [])

# third is nine hours dark: shout
l3 = upd(l2, ["GameFly"], [("Tech For Less", "CJ answered HTTP 401: Unauthorized")], T)
led_check("3rd failure counts 3", l3["stores"]["Tech For Less"]["consecutive_failures"] == 3)
e = esc(l3)
led_check("3rd failure DOES escalate", len(e) == 1 and e[0][0] == "Tech For Less" and e[0][1] == 3)
led_check("escalation carries the latest reason", "401" in e[0][2])

# one good run clears it completely -- no lingering alarm
l4 = upd(l3, ["Tech For Less", "GameFly"], [], T)
led_check("a success resets the count", l4["stores"]["Tech For Less"]["consecutive_failures"] == 0)
led_check("alarm stops immediately", esc(l4) == [])
led_check("recovery is reported once", rec(l3, l4) == [("Tech For Less", 3)])

# and does not keep reporting the recovery forever
l5 = upd(l4, ["Tech For Less", "GameFly"], [], T)
led_check("recovery is not repeated next run", rec(l4, l5) == [])

# several stores at once, which is what a dead CJ looks like
l6 = upd({}, [], [("A", "HTTP 401"), ("B", "HTTP 401"), ("C", "HTTP 401")], T)
for _ in range(2):
    l6 = upd(l6, [], [("A", "HTTP 401"), ("B", "HTTP 401"), ("C", "HTTP 401")], T)
led_check("all three escalate together", len(esc(l6)) == 3)

# THE BUG THAT SHIPPED, 24 Dec: a failed store was appended to `report` twice
# -- once with its error, once clean -- so it reached the ledger as BOTH ok and
# failed. The ok pass reset the count to 0 and the failure pass raised it to 1,
# every single run. Twenty-two stores sat at 1 through a wall of 403s and the
# escalation could never fire. If a name is in both lists, failure wins.
both = upd({"stores": {"A": {"consecutive_failures": 2, "last_ok": "earlier"}}},
           ["A"], [("A", "CJ answered HTTP 403: ...")], T)
led_check("a store in BOTH lists counts as failed",
          both["stores"]["A"]["consecutive_failures"] == 3)
led_check("...and keeps its real last_ok, not now",
          both["stores"]["A"]["last_ok"] != T)
led_check("...and escalates", len(esc(both)) == 1)

# a ledger that has never been written must not crash
led_check("missing ledger is survivable", upd(None, ["X"], [], T)["stores"]["X"]["consecutive_failures"] == 0)
led_check("escalations on empty ledger", esc({}) == [] and esc(None) == [])


print("\nthe COUPON importer has the same blind spot -- and the same fix\n")

spec_c = importlib.util.spec_from_file_location("icc", HERE / "import-cj-coupons.py")
icc = importlib.util.module_from_spec(spec_c)
sys.modules["icc"] = icc
spec_c.loader.exec_module(icc)
describe = icc.describe


def desc_check(label, args, want_body, want_err_has):
    global passed, failed
    body, err = describe(*args)
    ok = (body.strip() == want_body) and (want_err_has.lower() in err.lower())
    if ok:
        passed += 1
        print("  ok    %-44s %s" % (label, (err or "(no error)")[:44]))
    else:
        failed += 1
        print("  FAIL  %-44s body=%r err=%r" % (label, body[:30], err[:50]))


desc_check("good XML passes through",
           (0, "<links><link/></links>\n200", ""), "<links><link/></links>", "")
desc_check("403 is named, not swallowed",
           (0, "Could not authenticate given token\n403", ""), "", "403")
desc_check("401 is named",
           (0, "Unauthorized\n401", ""), "", "401")
desc_check("502 is named",
           (0, "<html>502</html>\n502", ""), "", "502")
desc_check("curl failure is named",
           (6, "", "curl: (6) Could not resolve host"), "", "curl exited 6")
desc_check("an empty 200 body is not an error",
           (0, "\n200", ""), "", "")

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
