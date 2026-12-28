#!/usr/bin/env python3
"""The coupon reader's refusal alarm has to fire for real problems only.

Amazon refuses this reader sometimes. The reader is built to notice, back
off and say so -- that part has always worked. The question this test pins
down is WHEN a refusal should turn the run red and email MJ.

The measured history, which is the whole reason the rule is what it is:

    25 Dec 02:27   refused  ->  04:27 got through
    28 Dec 10:27   refused  ->  12:27 got through, 160 reads, 0 refusals

Both cleared themselves on the very next run, two hours later. Failing on
the first refused run therefore emailed him about something that had
already fixed itself -- twice. Before that, on 23 Dec, it was worse: four
identical failure emails in one day.

But a refusal that is STILL there on the next run has not cleared, and that
one matters: the back-off is not winning and the coupon file is going stale.

So: first refused run warns, second one in a row fails once, then quiet.
The two cases below are the ones to keep true -- a blip must cost zero
emails, and a refusal that does not clear must cost exactly one.
"""
import importlib.util
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    "fetch_amazon_coupons", HERE / "fetch-amazon-coupons.py")
coupons = importlib.util.module_from_spec(spec)
spec.loader.exec_module(coupons)
verdict = coupons.throttle_verdict

fails = []


def check(name, got, want):
    if got != want:
        fails.append(f"{name}: got {got!r}, wanted {want!r}")


# --- the five answers, one by one ------------------------------------
check("not refused, never was",
      verdict(False, False, False), "fine")
check("got through after one refusal",
      verdict(False, True, False), "cleared")
check("got through after alarming",
      verdict(False, True, True), "cleared")
check("first refused run",
      verdict(True, False, False), "warn")
check("refused twice in a row",
      verdict(True, True, False), "fail")
check("refused, already alarmed",
      verdict(True, True, True), "already")


def replay(runs):
    """Walk a sequence of runs and count how many would email MJ."""
    flag = alarmed = False
    emails = 0
    for refused in runs:
        answer = verdict(refused, flag, alarmed)
        if answer == "fail":
            emails += 1
        if answer in ("warn", "fail"):
            flag = True
            alarmed = alarmed or answer == "fail"
        elif answer in ("fine", "cleared"):
            flag = alarmed = False
    return emails


# --- 28 Dec, the run that emailed him --------------------------------
# Refused once, through on the next run. He should hear nothing: by the
# time an email lands the reader is already working again.
check("a refusal that clears on the next run costs no email",
      replay([True, False]), 0)

# Same shape, 25 Dec.
check("25 Dec, same shape, no email",
      replay([True, False, False]), 0)

# --- a refusal that does not clear ------------------------------------
# This is the one he needs to know about, and he needs to be told once,
# not once every two hours.
check("a refusal that does not clear costs exactly one email",
      replay([True, True, True, True, False]), 1)

# Recovering and then being refused afresh is new, so it alarms again --
# but only on the second run of the new spell, same as the first.
check("refused afresh after recovering alarms again, once",
      replay([True, True, False, True, True]), 2)

# A single refused run inside an otherwise healthy day stays quiet.
check("isolated refusals on a healthy day stay quiet",
      replay([False, True, False, True, False, True, False]), 0)

if fails:
    print("FAIL  the coupon refusal alarm does not hold:")
    for line in fails:
        print("  - " + line)
    sys.exit(1)

print("OK  refusal alarm: a blip stays quiet, a refusal that does not "
      "clear fails once")
