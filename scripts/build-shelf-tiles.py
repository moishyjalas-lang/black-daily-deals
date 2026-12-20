#!/usr/bin/env python3
"""Build a shelf tile: one real product, standing on our own showroom.

MJ, 20 Dec: "why don't you find real pictures for audio and camera and
stuff, you took like the worst products for it -- take a nice background
from our website and make your own".

He was right about the cause. The fallback picked each shelf's biggest
discount, which is not the same thing as a picture of what the shelf sells:
Audio got a clip-on earbud, Cameras got a trail cam in camouflage. A tile
has one job, which is to say at a glance what is behind it.

So this picks by FIT first and discount second, and sets the product on a
crop of the showroom hallway that is already behind every page.

Nothing is drawn and nothing is generated. The product photograph is the
merchant's own, the same file already on its product card; the background
is our own showroom photograph out of assets/. A shelf with no product
photograph that fits gets no tile, and says so.

    python3 scripts/build-shelf-tiles.py             # every department
    python3 scripts/build-shelf-tiles.py electronics # just one
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
import urllib.request
from collections import deque
from pathlib import Path

from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "categories" / "sub"
CACHE = Path("/tmp/shelf-tiles")          # created below; see the note there
TILE = (880, 495)
UA = {"User-Agent": "Mozilla/5.0 (compatible; EBFDailyDeals/1.0)"}

# What each shelf is actually about. A product whose title says one of these
# is a picture OF that shelf; one that merely sits on it may be an accessory,
# a mount or a spare part. Shelves not listed here fall back to their own
# name, which is usually enough ("Projectors" matches "projector").
FIT = {
    "Audio": r"speaker|soundbar|headphone|earbud|earphone|audio",
    "Cameras": r"\bcamera\b|\bcam\b|binocular|night vision|lens",
    "Power & Solar": r"power station|solar panel|powerhouse|generator",
    "Smart Home": r"doorbell|smart plug|thermostat|smart lock|sensor|smart light",
    "Storage & Networking": r"router|wi-?fi|mesh|ssd|hard drive|nas|network",
    "Displays & Printing": r"monitor|projector|printer|display",
    "TVs & Home Theater": r"\btv\b|television|projector|receiver|soundbar",
    "Phones": r"phone|iphone|galaxy|case|magsafe",
    "Peripherals & Accessories": r"monitor|keyboard|mouse|webcam|dock|headset",
    "Parts & Upgrades": r"motherboard|graphics card|ssd|memory|processor|panel",
    "Networking & Server": r"router|switch|transceiver|rack|server|patch",
    "Laptops & Desktops": r"laptop|notebook|desktop|chromebook|macbook",
}

# Pictures that cannot make a good tile whatever the product is.
BAD_IMG = re.compile(r"no[-_]?image|placeholder|coming[-_]?soon|default", re.I)


def fetch(url: str) -> Image.Image | None:
    """One product photograph, cached on disk between runs.

    The cache directory is created here. An earlier tile builder wrote to
    /tmp/pimg and never made it, so every fetch failed silently and the tool
    reported "0 usable photos" -- which reads like the catalogue has no
    pictures rather than like a missing folder.
    """
    CACHE.mkdir(parents=True, exist_ok=True)
    key = CACHE / (re.sub(r"[^A-Za-z0-9]+", "_", url)[-120:] + ".bin")
    try:
        if key.exists() and key.stat().st_size > 900:
            return Image.open(io.BytesIO(key.read_bytes())).convert("RGBA")
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=20) as r:
            blob = r.read()
        if len(blob) < 900:
            return None
        key.write_bytes(blob)
        return Image.open(io.BytesIO(blob)).convert("RGBA")
    except Exception:
        return None


def drop_white(im: Image.Image) -> Image.Image:
    """Lift a product off its white studio backdrop.

    Most feed photographs are a product on plain white. Pasted straight onto
    the showroom that is a white rectangle floating in a lit hallway, which
    looks worse than no tile at all.

    The fill runs inward from the border only. Thresholding every light pixel
    would punch holes through the white PARTS of a product -- a white earbud,
    a printer, a monitor bezel -- which is the same mistake that ruined the
    first two attempts at cutting MJ's gold pins.
    """
    im = im.convert("RGBA")
    w, h = im.size
    px = im.load()
    corners = [px[0, 0], px[w - 1, 0], px[0, h - 1], px[w - 1, h - 1]]
    if sum(1 for c in corners if min(c[:3]) > 232 and c[3] > 200) < 3:
        return im                      # not a white-backdrop photo; leave it

    seen = bytearray(w * h)
    q: deque = deque()

    def push(x: int, y: int) -> None:
        i = y * w + x
        if not seen[i] and min(px[x, y][:3]) > 228:
            seen[i] = 1
            q.append((x, y))

    for x in range(w):
        push(x, 0); push(x, h - 1)
    for y in range(h):
        push(0, y); push(w - 1, y)
    while q:
        x, y = q.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < w and 0 <= ny < h:
                push(nx, ny)
    for y in range(h):
        base = y * w
        for x in range(w):
            if seen[base + x]:
                r, g, b, _ = px[x, y]
                px[x, y] = (r, g, b, 0)
    return im


def backdrop(seed: str = "") -> Image.Image:
    """A crop of our own showroom, dimmed so a product reads against it.

    The hallway has 91 scenes and the first version used one of them for
    every tile, so a row of shelves was the same picture over and over. The
    scene is chosen from the shelf's own name, so it is different per shelf
    and the same every build.
    """
    scenes = sorted((ROOT / "showroom" / "images").glob("*.jpg"))
    if scenes and seed:
        bg = Image.open(scenes[sum(map(ord, seed)) % len(scenes)]).convert("RGB")
    else:
        for rel in ("assets/bg-stage.jpg", "assets/hero-bg-poster.jpg"):
            f = ROOT / rel
            if f.exists():
                bg = Image.open(f).convert("RGB")
                break
        else:
            raise SystemExit("no showroom background in assets/")
    w, h = bg.size
    want = TILE[0] / TILE[1]
    ch = min(h, int(w / want))
    cw = int(ch * want)
    x0 = (w - cw) // 2
    y0 = int((h - ch) * 0.42)
    bg = bg.crop((x0, y0, x0 + cw, y0 + ch)).resize(TILE, Image.LANCZOS)
    bg = bg.filter(ImageFilter.GaussianBlur(3.5))
    dark = Image.new("RGB", TILE, (12, 9, 6))
    return Image.blend(bg, dark, 0.42)


# A battery, a mount or a replacement panel sits ON a shelf without being a
# picture OF it. The first run put a Dell laptop BATTERY on Laptops and a GPS
# logger on Smart Home, which is exactly what MJ meant by "the worst
# products for it".
NOT_THE_PRODUCT = re.compile(
    r"\b(battery|cable|cord|mount|bracket|sled|adapter|logger|replacement|"
    r"spare|warranty|palmrest|hinge|screw|filter|cover|sleeve|strap|"
    r"screen protector|cleaning|stylus|dock(ing)? station)\b", re.I)

# Where a shelf has an obvious hero, say so. "Audio" should open on a
# speaker, not on a clip-on earbud.
HERO = {
    "Audio": r"speaker|soundbar",
    "Cameras": r"\bcamera\b|trail cam|action cam",
    "Displays & Printing": r"projector|monitor|printer",
    "Laptops & Desktops": r"laptop|notebook|desktop",
    "Peripherals & Accessories": r"monitor|keyboard|webcam",
    "Networking & Server": r"router|switch|rack",
}


# Shelves whose whole subject IS components. On these a motherboard is the
# product, not a spare part, so the penalty above must not apply.
PARTS_SHELVES = {"Parts & Upgrades", "Storage & Memory"}


def score(title: str, shelf: str, disc: float) -> float:
    pat = FIT.get(shelf) or re.escape(shelf.split(" & ")[0].rstrip("s"))
    if NOT_THE_PRODUCT.search(title):
        return -1.0
    if shelf not in PARTS_SHELVES and re.search(
            r"\b(motherboard|lcd panel|screen assembly|fan|heatsink|"
            r"power supply|logic board)\b", title, re.I):
        return -1.0
    hit = 2.0 if re.search(pat, title, re.I) else 0.0
    hero = 2.5 if (shelf in HERO and re.search(HERO[shelf], title, re.I)) else 0.0
    # a short title is usually the product itself, not a bundle or a spare
    brevity = max(0.0, 1.0 - len(title) / 160)
    return hit * 3 + hero * 2 + brevity + min(disc, 60) / 120


def build_tile(dept: str, shelf: str, rows: list) -> str | None:
    best = None
    for r in rows:
        img = (r.get("image") or "").strip()
        title = (r.get("title") or "").strip()
        if not img or not title or BAD_IMG.search(img):
            continue
        try:
            p, o = float(r.get("price") or 0), float(r.get("original_price") or 0)
            d = (o - p) / o * 100 if o and p and o > p else 0.0
        except (TypeError, ValueError):
            d = 0.0
        s = score(title, shelf, d)
        if best is None or s > best[0]:
            best = (s, img, title)
    # A tile must be a picture OF the shelf. Smart Home holds seven Rexing
    # dash-cam parts and not one smart-home product; its best candidate was a
    # solar panel for trail cameras. No tile is the honest answer there, and
    # the strip already falls back to the shelf's name on glass.
    if not best or best[0] < 6.0:
        return None

    shot = fetch(best[1])
    if shot is None:
        return None
    shot = drop_white(shot)
    bb = shot.getbbox()
    if bb:
        shot = shot.crop(bb)
    if shot.width < 90 or shot.height < 90:
        return None

    canvas = backdrop(dept + shelf)
    # The caption sits across the bottom of the tile, so the product is lifted
    # clear of it rather than being half-hidden behind its own shelf name.
    box_h = int(TILE[1] * 0.70)
    k = min(TILE[0] * 0.52 / shot.width, box_h / shot.height)
    shot = shot.resize((max(1, int(shot.width * k)), max(1, int(shot.height * k))),
                       Image.LANCZOS)
    x = (TILE[0] - shot.width) // 2
    y = int(TILE[1] * 0.46) - shot.height // 2

    glow = Image.new("RGBA", TILE, (0, 0, 0, 0))
    glow.paste((0, 0, 0, 120), (x + 6, y + 10), shot.split()[3])
    canvas.paste(Image.alpha_composite(
        Image.new("RGBA", TILE, (0, 0, 0, 0)),
        glow.filter(ImageFilter.GaussianBlur(14))).convert("RGB"),
        (0, 0), glow.filter(ImageFilter.GaussianBlur(14)).split()[3])
    canvas.paste(shot.convert("RGB"), (x, y), shot.split()[3])

    f = shelf.lower().replace(" & ", "-and-").replace(" ", "-")
    f = re.sub(r"[^a-z0-9\-]", "", f)
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"{dept}--{f}.jpg"
    canvas.save(out, "JPEG", quality=84, optimize=True)
    return f"{out.relative_to(ROOT)}  <- {best[2][:58]}"


def main() -> None:
    want = sys.argv[1:] or None
    with open(ROOT / "data" / "catalog.json", encoding="utf-8") as fh:
        blob = json.load(fh)
    rows = blob.get("products", blob) if isinstance(blob, dict) else blob

    shelves: dict = {}
    for r in rows:
        dept, sub = r.get("category"), (r.get("subcategory") or "").strip()
        if dept and sub and (not want or dept in want):
            shelves.setdefault((dept, sub), []).append(r)

    made = skipped = 0
    for (dept, sub), items in sorted(shelves.items(), key=lambda kv: -len(kv[1])):
        if len(items) < 3:
            continue
        line = build_tile(dept, sub, items)
        if line:
            print("  " + line)
            made += 1
        else:
            print(f"  -- {dept}/{sub}: no photograph that fits this shelf")
            skipped += 1
    print(f"\n{made} tile(s) built, {skipped} shelf(s) left without one")


if __name__ == "__main__":
    main()
