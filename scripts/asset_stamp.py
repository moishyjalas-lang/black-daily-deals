#!/usr/bin/env python3
"""The one and only way to work out an asset's ?v= stamp.

WHY THIS FILE EXISTS

Three scripts were stamping the same `?v=` attribute, each in its own
format, and each one quietly undid the others:

    stamp-assets.py     js/catalog.js    v = 67ea219b       sha256, 8 hex
    sync-catalog-js.py  js/catalog.js    v = 20261228fadb   date + 4 hex
    build-showroom.py   js/showroom.js   v = 4d167258d0     sha1, 10 hex

(Those are written with a space instead of the real "?v=" on purpose: this
file is inside the stamper's own search path, and a literal stamp here
would be rewritten, which would quietly destroy the example.)

`stamp-assets.py --check` is what the gate believes, so whichever of the
other two ran last left `main` carrying a stamp the gate calls stale.
Re-stamping fixed it until the next daily run wrote the date form back.
That is the loop, and it is why the same four pages -- index, search,
categories, beauty -- kept coming back stale on 22 Dec, in PR #18, and
again on 28 Dec. Nobody was careless; two correct-looking fixes were
fighting, and the gate could only see one side of it.

A stamp is not a thing to have an opinion about. It is the file's hash.
So there is one function, here, and the scripts that stamp import it
instead of each rolling their own.

WHY sha256[:8] AND NOT A DATE

A date-based stamp was introduced because a change to catalog.js once
shipped behind a stamp that had not moved, so the CDN served its cached
copy and the fix was live but unreachable. The real fault there was
ORDER, not format: catalog.js has its data spliced in after it is
written, so a stamp taken before the splice describes a file that no
longer exists. A content hash taken AFTER the last write cannot have
that fault, and unlike a date it does not churn every page daily for
files that never changed.

So: hash the bytes, and hash them last.
"""
import hashlib
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent


def stamp_bytes(data: bytes) -> str:
    """Eight characters of the content's own hash. Short enough to read in
    a page's source, long enough that two different builds never collide."""
    return hashlib.sha256(data).hexdigest()[:8]


def stamp_of(rel) -> str:
    """The stamp for a repo-relative asset path, e.g. "js/catalog.js".

    Reads the file as it stands right now, so call it AFTER the last write
    to that file -- see the note on order above.
    """
    p = ROOT / rel
    if not p.exists():
        raise FileNotFoundError(
            "%s was asked for a stamp but does not exist" % rel)
    return stamp_bytes(p.read_bytes())
