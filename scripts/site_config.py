#!/usr/bin/env python3
"""The canonical host, read from one place.

It used to be a string literal in fourteen build scripts. That is fine until
the day the site moves to or from www, when fourteen edits have to land
together or the site starts telling Google two different stories -- a page
whose canonical names one host while the sitemap names the other is worse
than either choice on its own.

So: data/config.json holds site.canonical_origin, every script imports ORIGIN
from here, and scripts/health-check.py refuses to pass if a published
canonical tag disagrees with it.

Importing this does not look at the network and does not cache: the file is
small and read once per process.
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG = ROOT / "data" / "config.json"


def origin() -> str:
    """The scheme and host every canonical URL is built from, no trailing
    slash. Missing or malformed is a hard error: guessing it would publish
    canonical tags pointing at the wrong site."""
    try:
        cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        sys.exit(f"cannot read {CONFIG}: {e}")
    value = str((cfg.get("site") or {}).get("canonical_origin") or "").rstrip("/")
    if not value.startswith("https://") or "." not in value:
        sys.exit("site.canonical_origin in data/config.json must be a full "
                 f"https:// origin; got {value!r}")
    return value


ORIGIN = origin()

if __name__ == "__main__":
    print(ORIGIN)
