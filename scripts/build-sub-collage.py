#!/usr/bin/env python3
"""Build a subcategory tile out of real product photographs.

MJ's rule: nothing drawn, nothing generated. The pictures on a
subcategory tile are the actual products we sell, taken from the
affiliate feed - which is what that feed is for.

Usage:  build-sub-collage.py <dept-slug> <subcategory name> [count]
"""
import io, json, os, re, subprocess, sys, hashlib
from PIL import Image, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W, H = 880, 495
BG   = (26, 21, 16)
CACHE = "/tmp/pimg"
# The cache directory has to exist before curl can write into it. It did not,
# and curl's failure is silent here: every fetch returned None and the tool
# reported "only found 0 usable photos", which reads like the catalogue has no
# pictures rather than like a missing folder. Cost twenty minutes on 20 Dec.
os.makedirs(CACHE, exist_ok=True)


def fetch(url):
    key = os.path.join(CACHE, hashlib.sha1(url.encode()).hexdigest() + ".img")
    if not os.path.exists(key):
        r = subprocess.run(["curl", "-sS", "--max-time", "25", "-o", key, url],
                           capture_output=True)
        if r.returncode != 0 or not os.path.exists(key) or os.path.getsize(key) < 900:
            return None
    try:
        return Image.open(key).convert("RGB")
    except Exception:
        return None


def knock_out_white(im, tol=243):
    """Product shots come on white. On a dark tile that reads as a pale
    box around every bottle, so the white is made transparent - but only
    when the photo really is a cutout on white, checked at its border."""
    im = im.convert("RGBA")
    px = im.load()
    w, h = im.size
    edge, light = 0, 0
    for x in range(0, w, max(1, w // 40)):
        for y in (0, h - 1):
            edge += 1
            if min(px[x, y][:3]) > tol: light += 1
    for y in range(0, h, max(1, h // 40)):
        for x in (0, w - 1):
            edge += 1
            if min(px[x, y][:3]) > tol: light += 1
    if edge == 0 or light / edge < 0.62:
        return im          # not a white-background shot, leave it alone
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            m = min(r, g, b)
            if m > tol:
                px[x, y] = (r, g, b, 0)
            elif m > tol - 16:
                px[x, y] = (r, g, b, int(255 * (tol - m) / 16))
    return im


def trim_white(im, tol=238):
    """Most product shots sit on white. Crop to the product."""
    g = im.convert("L")
    w, h = g.size
    px = g.load()
    step = max(1, min(w, h) // 160)
    xs, ys = [], []
    for y in range(0, h, step):
        for x in range(0, w, step):
            if px[x, y] < tol:
                xs.append(x); ys.append(y)
    if not xs:
        return im
    pad = 6
    return im.crop((max(0, min(xs) - pad), max(0, min(ys) - pad),
                    min(w, max(xs) + pad), min(h, max(ys) + pad)))


def plain_background(im):
    """True when the photo sits on a near-neutral backdrop.

    knock_out_white only removes white. A product shot taken against a strong
    colour -- Waterdrop photograph theirs on green -- keeps that block of
    colour, and three coloured rectangles on the site's warm brown look like
    stickers rather than a shelf. Feeds usually carry both kinds, so this
    prefers the ones that will cut out cleanly and only falls back to the
    others when there is nothing else.
    """
    w, h = im.size
    pts = [(2, 2), (w - 3, 2), (2, h - 3), (w - 3, h - 3),
           (w // 2, 2), (w // 2, h - 3)]
    sat = light = 0
    for x, y in pts:
        r, g, b = im.getpixel((x, y))[:3]
        sat += max(r, g, b) - min(r, g, b)
        light += max(r, g, b)
    # Neutral is not enough: black is neutral too, and a black rectangle on a
    # warm brown shelf is just as wrong as a green one. knock_out_white only
    # removes white, so the backdrop has to be white to disappear.
    return sat / len(pts) <= 22 and light / len(pts) >= 228


def build(dept, sub, count=3):
    # The merged catalogue, not data/products.json. That file is CJ's import
    # only, so this tool could never see a Rakuten or Banggood subcategory --
    # asked for Water Filters, a real subcategory with 252 products in it, it
    # answered "no products". Every store the site carries is in catalog.json.
    products = json.load(open(os.path.join(ROOT, "data", "catalog.json")))
    rows = [p for p in products
            if p["category"] == dept and (p.get("subcategory") or "") == sub]
    if not rows:
        print("no products in %s / %s" % (dept, sub)); return None
    rows.sort(key=lambda p: -(p.get("discount") or 0))

    # Variety, not just distinct brands. In a single-brand store every row
    # is the same brand, and "X12-F3 Filter" and "X16-F3 Filter" are two
    # photographs of the same object with a different number printed on it.
    # Stripping model codes off the title is what tells them apart.
    def shape(p):
        t = (p.get("title") or "").lower()
        t = re.sub(r"[a-z]{0,2}\d+[a-z0-9-]*", " ", t)
        t = re.sub(r"[^a-z ]+", " ", t)
        words = [w for w in t.split() if len(w) > 2]
        return " ".join(words[:3]) or (p.get("brand") or t)[:14]

    picked, spare, seen_brand = [], [], set()
    for p in rows:
        b = shape(p)
        if b in seen_brand:
            continue
        im = fetch(p["image"])
        if im is None or min(im.size) < 180:
            continue
        seen_brand.add(b)
        cut = (p, knock_out_white(trim_white(im)))
        if plain_background(im):
            picked.append(cut)
        elif len(spare) < count:
            spare.append(cut)
        if len(picked) >= count:
            break
    # Only if the store photographs everything on a colour.
    while len(picked) < count and spare:
        picked.append(spare.pop(0))
    if len(picked) < count:
        print("only found %d usable photos for %s" % (len(picked), sub))
        if not picked:
            return None

    # Warm gradient ground rather than flat black, so the tile reads as a
    # lit display shelf and matches the rest of the site.
    canvas = Image.new("RGB", (W, H), BG)
    grad = Image.new("RGB", (W, H))
    gp = grad.load()
    for y in range(H):
        for x in range(0, W, 4):
            t = ((x / W) * 0.55 + (1 - y / H) * 0.45)
            r = int(26 + 34 * t); g = int(21 + 22 * t); b = int(16 + 12 * t)
            for dx in range(4):
                if x + dx < W:
                    gp[x + dx, y] = (r, g, b)
    canvas = grad.filter(ImageFilter.GaussianBlur(26))

    n = len(picked)
    slot = W // n
    baseline = int(H * 0.86)
    for i, (p, im) in enumerate(picked):
        box_w, box_h = int(slot * 0.74), int(H * 0.70)
        r = min(box_w / im.width, box_h / im.height)
        im = im.resize((max(1, int(im.width * r)), max(1, int(im.height * r))),
                       Image.LANCZOS)
        x = i * slot + (slot - im.width) // 2
        y = baseline - im.height

        # a soft reflection on the shelf, which is what sells a product shot
        refl = im.transpose(Image.FLIP_TOP_BOTTOM)
        rh = min(int(im.height * 0.32), H - baseline - 4)
        if rh > 6:
            refl = refl.crop((0, 0, refl.width, rh))
            if refl.mode != "RGBA":
                refl = refl.convert("RGBA")
            rp = refl.load()
            for ry in range(rh):
                fade = int(70 * (1 - ry / rh))
                for rx in range(refl.width):
                    px4 = rp[rx, ry]
                    rp[rx, ry] = (px4[0], px4[1], px4[2], min(px4[3], fade))
            refl = refl.filter(ImageFilter.GaussianBlur(1.2))
            canvas.paste(refl, (x, baseline + 2), refl)

        if im.mode == "RGBA":
            canvas.paste(im, (x, y), im)
        else:
            canvas.paste(im, (x, y))

    out = os.path.join(ROOT, "assets", "categories", "sub",
                       "%s--%s.jpg" % (dept, sub.lower()
                                       .replace(" & ", "-and-")
                                       .replace(" ", "-")))
    canvas.save(out, "JPEG", quality=84, optimize=True, progressive=True)
    print("%s  <- %d real photos: %s" % (out, n, "; ".join(p["title"][:30] for p, _ in picked)))
    return out


if __name__ == "__main__":
    build(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 3)
