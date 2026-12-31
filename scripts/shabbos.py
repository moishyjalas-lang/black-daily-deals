"""The Shabbos pause, one definition for every script that sends.

Build rule: "Shabbos pause respected by everything that sends." On 26 and 27
Dec the Facebook poster posted at 5:05pm Friday and twice on Saturday,
because nothing paused it.

The window is the one the digest and the alert emails already use, and the
database's ops.in_shabbos_window(): Friday noon to Saturday 8pm New York.
Wider than the real one on purpose -- erring long holds a Saturday-night
post; erring short would send on Shabbos, which is the one outcome that is
not acceptable.

The scheduler already refuses to start a sending job in this window. This is
the second guard, for a run started any other way.
"""
from datetime import datetime
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")


def in_window(at=None):
    t = (at or datetime.now(NY)).astimezone(NY)
    return (t.weekday() == 4 and t.hour >= 12) or (t.weekday() == 5 and t.hour < 20)


def stop_if_shabbos(what):
    """Call first thing in main(). Returns True (and says why) inside the window."""
    if in_window():
        print(f"Shabbos pause: {what} is not sent between Friday noon and "
              "Saturday 8pm New York. Nothing was sent.")
        return True
    return False
