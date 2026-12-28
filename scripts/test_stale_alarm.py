#!/usr/bin/env python3
"""The staleness watchdog speaks once per outage, not once per look.

MJ, 28 Dec: "Add a watchdog that alerts once if data goes over 3 hours
stale." And, about his inbox: "I'm not in the mood of having my inbox full
of GitHub failed."

Those two sentences are the whole specification, and they pull against each
other. A watchdog that looks every three hours and shouts every time it
looks is the full inbox. One that shouts once and then forgets is a watchdog
that misses the second outage.

TWO BUGS THIS TEST CAUGHT WHILE IT WAS BEING WRITTEN, both of which looked
fine in the code:

1. The flag recorded only THAT it was stale, not that MJ had been told. So
   the second look alarmed, and the third, and the fourth: three emails for
   one episode.

2. Quietening the alarm set `stale = False`, which is also what the
   recover-and-clear branch tests. So suppressing the alarm deleted the
   flag, the next look started over, and a long outage alarmed again every
   other look. The assertions still passed -- it only showed up in the
   printed trace, as a "noted" where a "held" belonged. Hence the trace is
   checked here, not just the count.

The shape that is correct, and that this pins:

    look 1  stale   -> note it, say nothing          (a sweep takes ~2h and
    look 2  stale   -> ALARM, once                    can close a gap by
    look 3+ stale   -> held, silent                   itself, so one look is
    recovered       -> clear, silent                  not yet a problem)
"""
import contextlib
import importlib.util
import io
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
FLAG = HERE.parent / "data" / "stale-alarm.json"

spec = importlib.util.spec_from_file_location(
    "check_cron_alive", HERE / "check-cron-alive.py")
cca = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cca)

fails = []
_saved = FLAG.read_text(encoding="utf-8") if FLAG.exists() else None


def look(age):
    """One run of the watchdog with the data's age forced."""
    cca.newest_price_age_hours = lambda a=age: a
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = cca.main()
    out = buf.getvalue()
    if code == 1:
        shape = "ALARM"
    elif "Noting it" in out:
        shape = "noted"
    elif "already" in out:
        shape = "held"
    else:
        shape = "quiet"
    return code, shape


def episode(name, ages, want_emails, want_trace=None):
    if FLAG.exists():
        FLAG.unlink()
    emails, trace = 0, []
    for a in ages:
        code, shape = look(a)
        if code == 1:
            emails += 1
        trace.append(shape)
    if emails != want_emails:
        fails.append("%s: %d email(s), wanted %d  [%s]"
                     % (name, emails, want_emails, " ".join(trace)))
    elif want_trace and trace != want_trace:
        fails.append("%s: trace %s, wanted %s"
                     % (name, " ".join(trace), " ".join(want_trace)))


# One outage, however long, is one email -- and every look after the alarm
# must read "held". A "noted" in there means the flag was cleared while the
# data was still stale, which is bug 2 above.
episode("a long outage", [4, 5, 6, 7, 8, 9, 10, 11], 1,
        ["noted", "ALARM", "held", "held", "held", "held", "held", "held"])

# A single look over the line is not an outage. The sweep runs for nearly two
# hours; a gap that closes by the next look was never worth an email.
episode("a brief dip", [4, 0.5], 0, ["noted", "quiet"])

# But a SECOND outage after a real recovery is new, and must be heard.
episode("recovered, then stale again", [4, 5, 0.4, 4, 5], 2)

# Healthy is silent.
episode("never stale", [0.2, 0.3, 0.4], 0, ["quiet", "quiet", "quiet"])

# Supabase unreachable is not the same as data being stale, and must never
# be reported as though it were -- nor may the run claim the data is fresh.
episode("unreadable throughout", [None, None, None], 0)

# The boundary itself: 3.0h is inside the limit, 3.1h is not.
episode("exactly at the limit", [3.0, 3.0, 3.0], 0)
episode("just past the limit", [3.1, 3.1], 1)

if FLAG.exists():
    FLAG.unlink()
if _saved is not None:
    FLAG.write_text(_saved, encoding="utf-8")

if fails:
    print("FAIL  the staleness watchdog does not hold:")
    for line in fails:
        print("  - " + line)
    sys.exit(1)

print("OK  staleness watchdog: one email per outage, silent otherwise")
