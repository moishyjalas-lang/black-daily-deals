"""Write a file so it is never left half-finished.

Why this exists
---------------
On 30 Nov 2026 a long CJ import was interrupted part-way through. It happened
to be killed during the API fetch, before the write, so nothing broke. That
was luck. Every script in this repo wrote straight into data/ with
Path.write_text(), and if the kill had landed a second later, the site's
catalogue would have been a truncated file: valid JSON up to the cut, garbage
after it, and the next build would have shipped it.

A build that is interrupted should leave the last good file in place, not a
broken one.

How it works
------------
Write to a temporary file in the SAME directory, flush it to disk, then
os.replace() it over the target. On POSIX that rename is atomic: a reader
either sees the whole old file or the whole new one, never a mixture. Same
directory matters, because os.replace is only atomic within one filesystem.

Use it for anything a later build reads or the site serves:

    from safe_write import write_text, write_json
    write_json(ROOT / "data" / "catalog.json", merged)
    write_text(OUT / "page.html", html)
"""
import json
import os
import re
import tempfile
from pathlib import Path


def write_text(path, text, encoding="utf-8"):
    """Replace `path` with `text`, atomically. Returns the Path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(
        dir=str(path.parent), prefix="." + path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        # Leave the existing file untouched and take the scratch file away.
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


def write_json(path, obj, indent=1, sort_keys=False):
    """Serialise first, then write atomically.

    Serialising before touching the target matters: if `obj` cannot be
    serialised, the old file is still there, unread and unharmed.
    """
    text = json.dumps(obj, indent=indent, ensure_ascii=False,
                      sort_keys=sort_keys) + "\n"
    return write_text(path, text)


def write_json_stable(path, obj, stamp_keys=("updated", "generated",
                                             "generated_at", "built_at",
                                             "checked_at")):
    """Write `obj`, but leave the file alone when only its timestamp moved.

    WHY THIS EXISTS

    On 22 Dec the Refresh Rakuten products run did every piece of its work --
    downloaded the catalogues, imported them, rebuilt the site, passed the
    link check, all green -- and then died at the commit on a rebase conflict
    in data/type-samples.json.

    Nothing about that file had changed. It carries an "updated" field set
    from datetime.now() on every build, so every rebuild rewrites it even
    when the samples inside are identical. Two jobs whose work overlaps then
    rebase onto each other's pointless edit and collide. Thirteen committed
    files in data/ bake in a timestamp the same way, so thirteen of these
    were waiting to happen.

    It is the cache-stamp bug wearing different clothes: a value that moves
    for no reason, which is fine until something depends on it not moving.

    WHAT THIS DOES

    Compares the new content against the file on disk with the stamp fields
    removed from both. If everything else matches, the file is not touched at
    all -- the old stamp survives, git sees nothing, and there is nothing to
    conflict over. If anything else did change, it writes normally and the
    stamp moves with it.

    That also makes the stamp MORE useful than it was: it now means "when
    this content last changed" rather than "when a build last ran".

    DO NOT use this where the stamp is the payload. data/store-coupons.json
    carries "built" precisely so js/ebf-card.js can refuse a coupon file
    older than eight hours; freshness is the thing being recorded there, and
    holding the stamp still would make a stale file look fresh. That one uses
    write_json.
    """
    path = Path(path)

    def without_stamps(d):
        if not isinstance(d, dict):
            return d
        return {k: v for k, v in d.items() if k not in stamp_keys}

    if path.exists():
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
            if without_stamps(old) == without_stamps(obj):
                return path          # identical but for the stamp: leave it
        except (ValueError, OSError):
            pass                     # unreadable or not JSON: just write it

    return write_json(path, obj)


# A human-readable date as the page builders print it: "27 December 2026",
# "7 December 2026". Anchored on the month name so it cannot match a price,
# an ASIN or a product title that happens to hold two numbers.
_DATE_STAMP = re.compile(
    r"\b\d{1,2} (?:January|February|March|April|May|June|July|August|"
    r"September|October|November|December) \d{4}\b"
)


def write_html_stable(path, text, stamp_re=_DATE_STAMP, encoding="utf-8"):
    """Write a page, but leave the file alone when only its date moved.

    WHY THIS EXISTS

    write_json_stable above fixed this for data/. The page builders had the
    same disease and never got the cure.

    Every type page carries "Prices checked 27 December 2026", filled from
    datetime.now() at build time. So the moment UTC rolls past midnight, a
    rebuild rewrites all 292 of them -- not because a single price moved, but
    because the clock did. Measured on a clean checkout of main: one run of
    build-type-pages.py changed 295 pages, and 293 of them differed by nothing
    but that date.

    What that cost, concretely: the gate's last check asks what the rebuild
    changed that nobody staged, and in CI nothing is ever staged. So from the
    first midnight after a ship, EVERY pull request went red on 31 pages it had
    not touched. PR #17 changed one file -- a single edge function -- and died
    on type/camera, type/lipstick and twenty-nine others. The check was right
    that something was wrong; it just could not say that the something was a
    calendar.

    It is write_json_stable's own words again: a value that moves for no
    reason, which is fine until something depends on it not moving.

    WHAT THIS DOES

    Compares the new page against the one on disk with every date blanked in
    both. If nothing else differs, the file is not touched -- the old date
    survives, git sees nothing, and the gate has nothing to report. If anything
    else did change, it writes normally and the date moves with it.

    As with the JSON twin, that makes the date MEAN more than it did: "when
    this page's content last changed" rather than "when a build last ran".

    DO NOT use this where the date is the payload -- a page whose whole job is
    to say how fresh something is needs write_text, or holding the stamp still
    would make a stale page look current.

    Returns True if it wrote, False if it held the old file.
    """
    path = Path(path)
    if path.exists():
        try:
            old = path.read_text(encoding=encoding)
        except (OSError, UnicodeDecodeError):
            old = None
        if old is not None and stamp_re.sub("@", old) == stamp_re.sub("@", text):
            return False
    write_text(path, text, encoding=encoding)
    return True
