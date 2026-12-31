#!/usr/bin/env python3
"""Post one evidence-backed deal a day to the EBF Bluesky account.

Account: ebfdailydeals.bsky.social

WHY BLUESKY IS THE EASY ONE
No app review, no application, no fee. The AT Protocol just wants an
account and an app password, and automated posting is allowed outright
under their terms. Facebook took an afternoon; this took minutes.

IT SHARES FACEBOOK'S DEAL PICKER ON PURPOSE
This imports candidates() and money() from post-to-facebook.py rather
than copying them. There is exactly one definition of "a deal we can
stand behind", and it lives there: only deals our own recorded prices
vouch for ("the lowest we have recorded", or a fall we watched), never a
merchant's headline discount. If that rule changes it must change once.

WHAT A POST LOOKS LIKE
Text, then a link card built the way Bluesky wants: an external embed
carrying the deal page URL, the product title, our own verdict line, and
the product photo uploaded as a blob. The card is what makes the post
look like something rather than a bare link.

The URL is NOT repeated in the text. The card carries it, and Bluesky's
limit is 300 characters, so spending 70 of them on a URL that is already
on screen is waste.

VOLUME
One per run, like Facebook. Bluesky is smaller and gentler, but an
account whose entire output is affiliate links still reads as a bot.

CREDENTIALS
BSKY_HANDLE and BSKY_APP_PASSWORD from the environment. The app password
is a Bluesky "app password" -- a revocable key that is not the account
password and, as created, has no access to direct messages. Revoke it in
Bluesky settings and posting stops; the account is untouched.
"""
import argparse
import importlib.util
import io
import json
import os
import pathlib
import sys
import urllib.request
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
# The image types Bluesky will accept inside an embed. Anything else gets
# re-encoded to JPEG before it is uploaded.
OK_IMAGE_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/gif", "image/webp"}
STATE = ROOT / "data" / "bluesky-posted.json"
PDS = "https://bsky.social"
MAX_PER_RUN = 1
BLOB_LIMIT = 900_000          # Bluesky rejects blobs around 1MB; stay under
TEXT_LIMIT = 300              # graphemes, per the protocol


def _facebook_module():
    """Reuse the Facebook poster's picker instead of copying it."""
    path = ROOT / "scripts" / "post-to-facebook.py"
    spec = importlib.util.spec_from_file_location("ebf_fb_poster", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_state() -> dict:
    if STATE.exists():
        try:
            return json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"posted": []}


def save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1), encoding="utf-8")


def api(path: str, payload=None, token: str = "", raw: bytes = None,
        content_type: str = "application/json"):
    url = f"{PDS}/xrpc/{path}"
    headers = {"Content-Type": content_type}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = raw if raw is not None else (
        json.dumps(payload).encode() if payload is not None else None)
    req = urllib.request.Request(url, data=body, headers=headers,
                                 method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        # Bluesky says exactly what it objected to, in the BODY. Without this
        # the traceback is a bare "HTTP Error 400: Bad Request" and the run
        # log tells you nothing -- which is what happened on 10 Dec.
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:600]
        except Exception:
            pass
        raise RuntimeError(f"{path} -> HTTP {e.code}: {detail}") from None


def fetch_image(url: str):
    """Grab the product photo and make sure it fits Bluesky's blob limit."""
    req = urllib.request.Request(url, headers={"User-Agent": "EBF-Poster/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
        ctype = r.headers.get("Content-Type", "image/jpeg").split(";")[0]
    ctype = (ctype or "").strip().lower()
    # Bluesky validates the blob's mimeType when the POST is created, not when
    # the blob is uploaded. Merchants serve product photos as image/webp, as
    # application/octet-stream, and occasionally with no type at all; any of
    # those uploads cleanly and then kills the post with a bare 400. So only
    # pass a type through when Bluesky takes it, and re-encode the rest.
    if ctype in OK_IMAGE_TYPES and len(data) <= BLOB_LIMIT:
        return data, ctype
    if ctype not in OK_IMAGE_TYPES:
        try:
            from PIL import Image
            im = Image.open(io.BytesIO(data))
            if im.mode in ("RGBA", "P", "LA"):
                im = im.convert("RGB")
            im.thumbnail((1200, 1200))
            for q in (85, 70, 55, 40):
                buf = io.BytesIO()
                im.save(buf, format="JPEG", quality=q, optimize=True)
                if buf.tell() <= BLOB_LIMIT:
                    return buf.getvalue(), "image/jpeg"
            return buf.getvalue(), "image/jpeg"
        except Exception:
            return None, None   # a post without a thumb beats no post
    if len(data) <= BLOB_LIMIT:
        return data, ctype
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data))
        if im.mode in ("RGBA", "P", "LA"):
            im = im.convert("RGB")
        im.thumbnail((1200, 1200))
        for q in (85, 70, 55, 40):
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=q, optimize=True)
            if buf.tell() <= BLOB_LIMIT:
                return buf.getvalue(), "image/jpeg"
        return buf.getvalue(), "image/jpeg"
    except Exception:
        return None, None       # a post without a thumb beats no post


def link_facets(text: str) -> list:
    """Mark URLs so Bluesky makes them clickable.

    Bluesky does not auto-link anything. A bare URL in the text renders as
    dead grey text unless the post carries a facet pointing at its byte
    range -- and the range is in UTF-8 BYTES, not characters, which is the
    usual way this gets written wrong.
    """
    import re
    facets = []
    raw = text.encode("utf-8")
    for m in re.finditer(rb"https?://[^\s\]\)]+|(?<![\w@.])[\w-]+\.com(?:/[^\s]*)?", raw):
        url = m.group(0).decode("utf-8").rstrip(".,;:")
        end = m.start() + len(url.encode("utf-8"))
        facets.append({
            "index": {"byteStart": m.start(), "byteEnd": end},
            "features": [{
                "$type": "app.bsky.richtext.facet#link",
                "uri": url if url.startswith("http") else "https://" + url,
            }],
        })
    return facets


def build_text(d: dict) -> str:
    title = d["title"]
    tail = f"\n\n${d['now']} at {d['store']}.\n{d['line']}."
    room = TEXT_LIMIT - len(tail)
    if len(title) > room:
        title = title[:max(0, room - 3)].rstrip() + "..."
    return (title + tail)[:TEXT_LIMIT]


def main() -> int:
    import shabbos  # the Shabbos pause (scripts/shabbos.py)
    if shabbos.stop_if_shabbos("the Bluesky post"):
        return 0
    ap = argparse.ArgumentParser()
    ap.add_argument("--post", action="store_true",
                    help="actually publish; without it nothing is sent")
    ap.add_argument("--text", help="post this exact text instead of a deal")
    ap.add_argument("--image", help="local image file to attach to --text")
    args = ap.parse_args()

    handle = os.environ.get("BSKY_HANDLE", "").strip()
    app_pw = os.environ.get("BSKY_APP_PASSWORD", "").strip()

    fb = _facebook_module()
    state = load_state()
    done = set(state.get("posted", []))

    if args.text:
        picks = [{"id": "manual", "title": args.text, "manual": True}]
    else:
        picks = fb.pick_varied(fb.candidates(), done, state.get("recent", []), MAX_PER_RUN)
        if not picks:
            print("nothing new to post (every qualifying deal has gone up already)")
            return 0

    for d in picks:
        text = args.text if d.get("manual") else build_text(d)
        print("-" * 68)
        print(text)
        print("-" * 68)
        if not d.get("manual"):
            print(f"card -> {d['link']}")

        if not args.post:
            print("DRY RUN. Nothing was sent. Re-run with --post to publish.")
            continue

        if not handle or not app_pw:
            print("ERROR: BSKY_HANDLE / BSKY_APP_PASSWORD not set.", file=sys.stderr)
            return 1

        sess = api("com.atproto.server.createSession",
                   {"identifier": handle, "password": app_pw})
        token, did = sess["accessJwt"], sess["did"]

        record = {
            "$type": "app.bsky.feed.post",
            "text": text,
            "createdAt": datetime.now(timezone.utc)
                         .isoformat(timespec="seconds").replace("+00:00", "Z"),
            "langs": ["en"],
        }
        facets = link_facets(text)
        if facets:
            record["facets"] = facets

        thumb = None
        img_src = args.image if d.get("manual") else d.get("image")
        if img_src:
            if d.get("manual"):
                blob_bytes = pathlib.Path(img_src).read_bytes()
                ctype = "image/png" if img_src.lower().endswith(".png") else "image/jpeg"
            else:
                blob_bytes, ctype = fetch_image(img_src)
            if blob_bytes:
                up = api("com.atproto.repo.uploadBlob", token=token,
                         raw=blob_bytes, content_type=ctype)
                thumb = up["blob"]

        if d.get("manual"):
            if thumb:
                record["embed"] = {
                    "$type": "app.bsky.embed.images",
                    "images": [{"alt": "Everyday Black Friday", "image": thumb}],
                }
        else:
            ext = {
                "uri": d["link"],
                "title": d["title"][:300],
                "description": f"${d['now']} at {d['store']}. {d['line']}.",
            }
            if thumb:
                ext["thumb"] = thumb
            record["embed"] = {"$type": "app.bsky.embed.external", "external": ext}

        def create(rec):
            return api("com.atproto.repo.createRecord", {
                "repo": did,
                "collection": "app.bsky.feed.post",
                "record": rec,
            }, token=token)

        try:
            res = create(record)
        except RuntimeError as err:
            # The picture is the part most likely to be refused, and a deal
            # posted without its photo still reaches people. So drop the
            # thumb and try once more rather than losing the day's post.
            if "thumb" not in json.dumps(record):
                raise
            print(f"first attempt refused ({err}); retrying without the photo",
                  file=sys.stderr)
            record["embed"]["external"].pop("thumb", None)
            res = create(record)

        print(f"posted: {res.get('uri')}")
        if not d.get("manual"):
            state.setdefault("posted", []).append(d["id"])
            state["recent"] = (state.get("recent", []) +
                               [{"store": d["store"], "group": d.get("group")}])[-10:]
            state["last_post"] = {
                "uri": res.get("uri"),
                "deal": d["id"],
                "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            save_state(state)
        else:
            print(json.dumps({"uri": res.get("uri"), "cid": res.get("cid")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
