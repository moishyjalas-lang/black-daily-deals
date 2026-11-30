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
