#!/usr/bin/env python3
"""One plain-language report, in place of a pile of failure emails.

WHY
---
On 7 Dec MJ got five emails in one night, all from one job failing on one
file. Each said "Run failed" and a commit hash. None said what broke, whether
the site was stale, or whether it mattered. Five of those is not five times
the information -- it is noise that trains you to ignore the sixth.

What he asked for: "One clear daily report instead of a pile of failure
emails. It tells you what ran, what passed, and what broke and why, in plain
words."

WHAT THIS DOES AND DOES NOT REPLACE
-----------------------------------
Daily self-check already DOES the checking -- live site, dead links, a real
browser click-through, workflow drift, whether the scheduled work actually
did anything, the catalogue. That work is not duplicated here. This gathers
what those runs found, plus the state of the catalogue and the stores, and
says it in one place in sentences.

The pile of emails itself comes from GitHub's per-run failure notifications,
which are a setting on MJ's GitHub account and not something a script can
turn off. Named at the end of the report rather than silently left.

Run:  python3 scripts/daily-report.py          (prints, and writes the file)
"""

import importlib.util
import json
import pathlib
import subprocess
import sys
from datetime import datetime, timedelta, timezone

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "data" / "daily-report.txt"
REPO = "moishyjalas-lang/black-daily-deals"

WATCH = ["Refresh CJ products", "Refresh Rakuten products",
         "Daily self-check", "Morning briefing", "Pull request check"]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def runs_last_day():
    """What ran, and how it went. Needs gh; absent locally is not a failure."""
    out = {}
    for name in WATCH:
        try:
            raw = subprocess.run(
                ["gh", "run", "list", "--repo", REPO, "--workflow", name,
                 "--limit", "12", "--json", "conclusion,createdAt,displayTitle"],
                capture_output=True, text=True, timeout=45)
            rows = json.loads(raw.stdout or "[]")
        except Exception as exc:
            out[name] = {"error": str(exc)[:80]}
            continue
        cut = datetime.now(timezone.utc) - timedelta(hours=24)
        recent = [r for r in rows
                  if datetime.fromisoformat(
                      r["createdAt"].replace("Z", "+00:00")) >= cut]
        out[name] = {
            "ran": len(recent),
            "ok": sum(1 for r in recent if r["conclusion"] == "success"),
            "failed": [r for r in recent if r["conclusion"] == "failure"],
            "last": rows[0]["conclusion"] if rows else None,
        }
    return out


def catalogue():
    try:
        data = json.loads((ROOT / "data" / "catalog.json").read_text())
    except FileNotFoundError:
        return None
    items = data if isinstance(data, list) else (data.get("products") or [])
    rules = _load("offer_rules")
    shown, held = rules.partition(items)
    reasons = {}
    for _o, why in held:
        key = why.split("--")[0].strip()
        reasons[key] = reasons.get(key, 0) + 1
    was = sum(1 for p in items if p.get("original_price"))
    return {"total": len(items), "shown": len(shown), "held": len(held),
            "reasons": reasons, "with_was_price": was}


def stores():
    try:
        return json.loads((ROOT / "data" / "stores.json").read_text())
    except FileNotFoundError:
        return None


FAILED_SECTIONS = []


def build():
    now = datetime.now(timezone.utc)
    L = []
    add = L.append

    def section(title, fn):
        # One broken section must not take the whole report with it, and must
        # not disappear quietly either: it prints what broke, in the report.
        try:
            fn()
        except Exception as exc:
            add("")
            add("%s -- THIS SECTION FAILED TO BUILD" % title)
            add("  %s: %s" % (type(exc).__name__, str(exc)[:200]))
            add("  The rest of this report is still correct. Fix scripts/daily-report.py.")
            FAILED_SECTIONS.append(title)
    add("EBF DAILY DEALS -- daily report")
    add(now.strftime("%A %d %B %Y, %H:%M UTC"))
    add("=" * 62)

    add("")
    add("DID THE SCHEDULED WORK RUN?")
    jobs = runs_last_day()
    trouble = []
    for name, r in jobs.items():
        if "error" in r:
            add("  %-26s could not check (%s)" % (name, r["error"]))
            continue
        if r["ran"] == 0:
            add("  %-26s did not run in the last 24h" % name)
            continue
        bad = len(r["failed"])
        add("  %-26s %d ran, %d passed%s"
            % (name, r["ran"], r["ok"], (", %d FAILED" % bad) if bad else ""))
        for f in r["failed"][:3]:
            when = f["createdAt"].replace("T", " ")[5:16]
            trouble.append("%s -- the %s UTC run" % (name, when))

    if trouble:
        add("")
        add("WHAT BROKE")
        for t in trouble:
            add("  * " + t)
    else:
        add("")
        add("Nothing failed in the last 24 hours.")

    c = catalogue()
    if c:
        add("")
        add("THE DEALS")
        add("  %d products in the catalogue" % c["total"])
        add("  %d would be shown, %d held back" % (c["shown"], c["held"]))
        for why, n in sorted(c["reasons"].items(), key=lambda kv: -kv[1])[:5]:
            add("      %4d  %s" % (n, why))
        pct = round(c["with_was_price"] * 100 / c["total"]) if c["total"] else 0
        add("  %d of %d (%d%%) carry a previous price we can stand behind."
            % (c["with_was_price"], c["total"], pct))
        if pct < 50:
            add("      Products without one can never show a discount, which")
            add("      is what keeps most departments out of Google.")

    try:
        tray = json.loads((ROOT / "data" / "needs-a-look.json").read_text())
        rows = tray.get("rows") or []
    except (FileNotFoundError, json.JSONDecodeError):
        rows = []
    if rows:
        add("")
        add("NEEDS A LOOK")
        add("  %d product(s) were set aside because their prices could not be"
            % len(rows))
        add("  read. They are NOT on the site. Everything else from those")
        add("  stores published normally.")
        by_store = {}
        for r in rows:
            by_store.setdefault(r.get("store") or "?", []).append(r)
        for store, items in sorted(by_store.items(), key=lambda kv: -len(kv[1])):
            add("")
            add("  %s -- %d" % (store, len(items)))
            for r in items[:6]:
                add("      %s" % (r.get("title") or "")[:52])
                add("          was %s, now %s, discount %s"
                    % (r.get("retail") or "-", r.get("sale") or "-",
                       r.get("discount") or "(blank)"))
            if len(items) > 6:
                add("      ... and %d more" % (len(items) - 6))

    # data/stores.json is the store registry since 22 Dec (Job 1): one entry
    # per store with its importer and a status. It used to be a generated
    # screen with a "counts" block; this section read that shape and crashed
    # on every run from 22 to 31 Dec, which nobody saw because the report
    # step may not fail the build. section() below now shows a crash instead.
    def stores_section():
        reg = stores()
        if not reg:
            return
        rows = reg.get("stores") or []
        by = {}
        for x in rows:
            by.setdefault(x.get("status") or "unknown", []).append(x)
        add("")
        add("THE STORES")
        add("  %d stores: %s" % (len(rows), ", ".join(
            "%d %s" % (len(v), k) for k, v in sorted(by.items()))))
        for x in rows:
            if x.get("status") != "live":
                add("      %-24s %s" % ((x.get("name") or x.get("slug") or "?")[:24],
                                       (x.get("status") or "?")[:46]))
    section("THE STORES", stores_section)

    add("")
    add("-" * 62)
    add("The per-run failure emails from GitHub are a notification setting on")
    add("the GitHub account, not something this script can switch off. To stop")
    add("them: github.com/settings/notifications -> Actions -> send only for")
    add("failed workflows, or turn email off and rely on this report.")
    return "\n".join(L)


def main():
    text = build()
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(text)
    print(text)
    print("\nwritten to %s" % OUT.relative_to(ROOT))
    if FAILED_SECTIONS:
        # Shows as a warning on the run page and marks this step red, without
        # failing the whole self-check (the step has continue-on-error).
        print("::warning::daily report: section(s) failed to build: "
              + ", ".join(FAILED_SECTIONS))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
