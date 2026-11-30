#!/usr/bin/env python3
"""
EBF post image maker  --  our mini-Canva.

Takes one item from data/catalog.json and renders the branded post pictures
in every size we post to. Prices come from our own data, never typed by hand.

Sizes:  pinterest 1000x1500 | instagram 1080x1080 | x 1200x675 | shorts 1080x1920

RULE: Amazon items are refused. We are not permitted to bake Amazon photos or
prices into our own images. See claude/rule-book.md.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import sys
import pathlib as _pl
sys.path.insert(0, str(_pl.Path(__file__).resolve().parent))
from site_config import ORIGIN  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FONT_DIR = ROOT / "assets" / "fonts"
LOGO = ROOT / "assets" / "logo-ebf.png"
CACHE = Path(os.environ.get("EBF_IMG_CACHE", "/tmp/ebf-img-cache"))

# ---- brand ---------------------------------------------------------------
BG        = (15, 12, 8)
GOLD      = (213, 160, 71)
GOLD_SOFT = (168, 126, 56)
WHITE     = (255, 255, 255)
MUTED     = (150, 140, 126)
CARD_BG   = (255, 255, 255)
# Derived from site.canonical_origin so a host change moves the image
# URLs too. The watermark shows the host without the scheme.
SITE_URL  = ORIGIN.split("://", 1)[-1]
# Thresholds. These belong in site_settings once the hub exists -- a "2% OFF"
# badge makes a deals site look weak, so small discounts simply go unbadged.
MIN_DISCOUNT_PILL = 10   # percent
MIN_SAVING_SHOWN  = 10   # dollars
AD_LABEL  = "#ad"

SIZES = {
    "pinterest": (1000, 1500, "stacked"),
    "instagram": (1080, 1080, "stacked"),
    "x":         (1200,  675, "side"),
    "shorts":    (1080, 1920, "stacked"),
}

_font_cache: dict = {}


def font(weight: str, size: int, family: str = "dmsans") -> ImageFont.FreeTypeFont:
    key = (family, weight, size)
    if key in _font_cache:
        return _font_cache[key]
    path = FONT_DIR / ("DMSans-var.ttf" if family == "dmsans" else "PlayfairDisplay-var.ttf")
    f = ImageFont.truetype(str(path), size)
    try:
        f.set_variation_by_name(weight)
    except Exception:
        pass
    _font_cache[key] = f
    return f


# ---- helpers -------------------------------------------------------------
def money(v) -> str:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return ""
    return f"${v:,.0f}" if abs(v - round(v)) < 0.005 else f"${v:,.2f}"


def fetch_image(url: str, timeout: int = 25) -> Image.Image:
    """Download a merchant photo. Cached on disk so repeat runs are instant."""
    CACHE.mkdir(parents=True, exist_ok=True)
    key = CACHE / (hashlib.sha1(url.encode()).hexdigest() + ".bin")
    if key.exists() and key.stat().st_size > 0:
        return Image.open(io.BytesIO(key.read_bytes()))
    import requests
    headers = {"User-Agent": "Mozilla/5.0 (compatible; EBFDailyDeals/1.0; +https://%s)" % SITE_URL}
    last = None
    for _ in range(3):
        try:
            r = requests.get(url, headers=headers, timeout=timeout)
            if r.status_code == 200 and r.content:
                key.write_bytes(r.content)
                return Image.open(io.BytesIO(r.content))
            last = f"HTTP {r.status_code}"
        except Exception as e:  # noqa: BLE001
            last = str(e)
    raise RuntimeError(f"could not fetch product photo ({last}): {url}")


def on_white(im: Image.Image) -> Image.Image:
    """Flatten transparency onto white, the way product photos expect."""
    im = im.convert("RGBA")
    bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
    bg.alpha_composite(im)
    return bg.convert("RGB")


def fit_contain(im: Image.Image, box_w: int, box_h: int) -> Image.Image:
    """Scale to fit inside the box, keeping aspect. Never crops the product."""
    w, h = im.size
    scale = min(box_w / w, box_h / h)
    return im.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.LANCZOS)


def rounded_mask(size: tuple[int, int], radius: int) -> Image.Image:
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius=radius, fill=255)
    return m


def paste_rounded(canvas: Image.Image, im: Image.Image, xy: tuple[int, int], radius: int) -> None:
    canvas.paste(im, xy, rounded_mask(im.size, radius))


def wrap(draw: ImageDraw.ImageDraw, text: str, f, max_w: int, max_lines: int) -> list[str]:
    """Word-wrap, then ellipsis the last line if the title is too long."""
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if draw.textlength(trial, font=f) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
            if len(lines) == max_lines:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    if len(lines) == max_lines:
        consumed = len(" ".join(lines).split())
        if consumed < len(words):
            last = lines[-1]
            while last and draw.textlength(last + "...", font=f) > max_w:
                last = last[:-1].rstrip()
            lines[-1] = last + "..."
    return lines or [""]


def pill(draw: ImageDraw.ImageDraw, xy, text, f, fg, bg, pad_x, pad_y, radius=None):
    x, y = xy
    tw = draw.textlength(text, font=f)
    th = f.size
    w, h = int(tw + pad_x * 2), int(th + pad_y * 2)
    r = radius if radius is not None else h // 2
    draw.rounded_rectangle([x, y, x + w, y + h], radius=r, fill=bg)
    draw.text((x + pad_x, y + pad_y - th * 0.12), text, font=f, fill=fg)
    return w, h


def logo_img(size: int) -> Image.Image:
    im = Image.open(LOGO).convert("RGB").resize((size, size), Image.LANCZOS)
    return im


# ---- the deal, normalised ------------------------------------------------
class Deal:
    def __init__(self, item: dict):
        src = (item.get("source") or "").lower()
        if src == "amazon":
            raise ValueError(
                "Amazon items are refused: we may not store Amazon photos or prices "
                "in our own images."
            )
        self.id = item.get("id", "")
        self.title = (item.get("title") or "").strip()
        self.image_url = item.get("image") or ""
        self.store = (item.get("store") or "").strip()
        self.price = item.get("price")
        self.was = item.get("original_price")
        self.source = src
        try:
            self.discount = int(item.get("discount") or 0)
        except (TypeError, ValueError):
            self.discount = 0
        if not self.title:
            raise ValueError("item has no title")
        if not self.image_url:
            raise ValueError("item has no product photo")

    @property
    def has_was(self) -> bool:
        try:
            return self.was is not None and float(self.was) > float(self.price) > 0
        except (TypeError, ValueError):
            return False

    @property
    def saving(self):
        return float(self.was) - float(self.price) if self.has_was else None


# ---- renderers -----------------------------------------------------------
def _header(canvas, d, draw, W, pad, scale):
    """Logo badge + store name on the left, #ad on the right."""
    lg = int(96 * scale)
    paste_rounded(canvas, logo_img(lg), (pad, pad), radius=int(lg * 0.22))
    fb = font("Bold", int(30 * scale))
    fs = font("Medium", int(24 * scale))
    tx = pad + lg + int(22 * scale)
    draw.text((tx, pad + int(lg * 0.16)), "EBF DAILY DEALS", font=fb, fill=GOLD)
    if d.store:
        draw.text((tx, pad + int(lg * 0.56)), d.store, font=fs, fill=MUTED)
    fad = font("Bold", int(26 * scale))
    aw = draw.textlength(AD_LABEL, font=fad)
    ah = int(fad.size + 18 * scale)
    ax = W - pad - int(aw + 36 * scale)
    draw.rounded_rectangle([ax, pad + int(8 * scale), W - pad, pad + int(8 * scale) + ah],
                           radius=ah // 2, outline=GOLD_SOFT, width=max(2, int(2 * scale)))
    draw.text((ax + int(18 * scale), pad + int(14 * scale)), AD_LABEL, font=fad, fill=GOLD)
    return pad + lg


def _photo_card(canvas, d, x, y, w, h, scale):
    card = Image.new("RGB", (w, h), CARD_BG)
    photo = on_white(fetch_image(d.image_url))
    inner = int(min(w, h) * 0.075)
    fitted = fit_contain(photo, w - inner * 2, h - inner * 2)
    card.paste(fitted, ((w - fitted.width) // 2, (h - fitted.height) // 2))
    paste_rounded(canvas, card, (x, y), radius=int(28 * scale))
    return photo.size


def _measure_text(d, w, ts, lines=2) -> int:
    """Height the text block will take at this text scale, measured not guessed."""
    probe = Image.new("RGB", (8, 8))
    return _price_block(probe, ImageDraw.Draw(probe), d, 0, 0, w, ts, dry=True, lines=lines)


def _price_block(canvas, draw, d, x, y, w, ts, centered=False, dry=False, lines=2):
    """Discount pill, title, price, saving. Returns the height used."""
    cur = y
    if d.discount >= MIN_DISCOUNT_PILL:
        f = font("ExtraBold", int(30 * ts))
        txt = f"{d.discount}% OFF"
        pw = int(draw.textlength(txt, font=f) + 44 * ts)
        px = x + (w - pw) // 2 if centered else x
        if not dry:
            pill(draw, (px, cur), txt, f, BG, GOLD, int(22 * ts), int(11 * ts))
        cur += int(f.size + 22 * ts + 18 * ts)

    ft = font("Bold", int(46 * ts))
    for line in wrap(draw, d.title, ft, w, lines):
        if not dry:
            lw = draw.textlength(line, font=ft)
            lx = x + (w - lw) / 2 if centered else x
            draw.text((lx, cur), line, font=ft, fill=WHITE)
        cur += int(ft.size * 1.24)
    cur += int(14 * ts)

    fp = font("ExtraBold", int(92 * ts))
    fw = font("Medium", int(38 * ts))
    price_s = money(d.price)
    was_s = money(d.was) if d.has_was else ""
    pw = draw.textlength(price_s, font=fp)
    ww = draw.textlength(was_s, font=fw) if was_s else 0
    gap = int(20 * ts) if was_s else 0
    if not dry:
        px = x + (w - (pw + gap + ww)) / 2 if centered else x
        draw.text((px, cur), price_s, font=fp, fill=GOLD)
        if was_s:
            wy = cur + (fp.size - fw.size) * 0.62
            draw.text((px + pw + gap, wy), was_s, font=fw, fill=MUTED)
            bb = draw.textbbox((px + pw + gap, wy), was_s, font=fw)
            ly = (bb[1] + bb[3]) / 2
            draw.line([px + pw + gap, ly, px + pw + gap + ww, ly],
                      fill=MUTED, width=max(2, int(3 * ts)))
    cur += int(fp.size * 1.12)

    if d.saving and d.saving >= MIN_SAVING_SHOWN:
        fsv = font("SemiBold", int(34 * ts))
        txt = f"Save {money(d.saving)}"
        if not dry:
            sw = draw.textlength(txt, font=fsv)
            sx = x + (w - sw) / 2 if centered else x
            draw.text((sx, cur), txt, font=fsv, fill=GOLD_SOFT)
        cur += int(fsv.size * 1.3)
    return int(cur - y)


def _footer(draw, x, y, w, scale, centered=True):
    f = font("SemiBold", int(30 * scale))
    tw = draw.textlength(SITE_URL, font=f)
    fx = x + (w - tw) / 2 if centered else x
    draw.text((fx, y), SITE_URL, font=f, fill=GOLD_SOFT)


def _fit_text_scale(d, w, scale, avail, min_card, lines=2):
    """Step the text down until the photo card still gets a decent share."""
    for k in (1.0, 0.95, 0.90, 0.85, 0.80, 0.75, 0.70, 0.65):
        ts = scale * k
        th = _measure_text(d, w, ts, lines)
        if avail - th >= min_card:
            return ts, th
    ts = scale * 0.65
    return ts, _measure_text(d, w, ts, lines)


def render(d: Deal, variant: str) -> Image.Image:
    W, H, layout = SIZES[variant]
    scale = (W / 1000.0) if layout == "stacked" else (H / 700.0)
    pad = int(min(W, H) * 0.058) if layout == "side" else int(W * 0.058)
    canvas = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle([pad // 2, pad // 2, W - pad // 2, H - pad // 2],
                           radius=int(26 * scale), outline=(38, 30, 20),
                           width=max(2, int(2 * scale)))
    head_bottom = _header(canvas, d, draw, W, pad, scale)
    foot_h = int(52 * scale)
    gap = int(40 * scale)

    if layout == "stacked":
        card_w = W - pad * 2
        min_card = int(card_w * 0.50)
        max_card = int(card_w * 1.00)
        avail = (H - pad - foot_h) - head_bottom - gap * 2
        ts, text_h = _fit_text_scale(d, card_w, scale, avail, min_card)
        card_h = max(min_card, min(avail - text_h, max_card))
        slack = max(0, avail - text_h - card_h)
        card_y = head_bottom + gap + slack // 2
        _photo_card(canvas, d, pad, card_y, card_w, card_h, scale)
        _price_block(canvas, draw, d, pad, card_y + card_h + gap, card_w, ts, centered=True)
        _footer(draw, pad, H - pad - int(40 * scale), card_w, scale, centered=True)
    else:
        card_w = int(W * 0.42)
        card_y = head_bottom + int(14 * scale)
        card_h = H - card_y - pad
        _photo_card(canvas, d, pad, card_y, card_w, card_h, scale)
        rx = pad + card_w + gap
        rw = W - rx - pad
        text_area = card_h - foot_h - int(16 * scale)
        ts, text_h = _fit_text_scale(d, rw, scale, text_area, 0, lines=3)
        ry = card_y + max(0, (text_area - text_h) // 2)
        _price_block(canvas, draw, d, rx, ry, rw, ts, lines=3)
        _footer(draw, rx, H - pad - int(40 * scale), rw, scale, centered=False)
    return canvas


PUBLIC_DIR = ROOT / "assets" / "post-images"
PUBLIC_URL = "https://" + SITE_URL + "/assets/post-images"


def publish(item: dict, variants=None) -> dict:
    """Render into the site's own folder and return the public URLs.

    Pinterest's create/button needs a picture it can fetch, so a post image is
    no use sitting in a build folder. Only deals actually being posted go here.
    """
    paths = make_all(item, PUBLIC_DIR, variants)
    return {v: f"{PUBLIC_URL}/{Path(p).name}" for v, p in paths.items()}


def make_all(item: dict, outdir: Path, variants=None) -> dict:
    d = Deal(item)
    outdir.mkdir(parents=True, exist_ok=True)
    out = {}
    for v in (variants or SIZES):
        img = render(d, v)
        p = outdir / f"{d.id}-{v}.png"
        img.save(p, "PNG", optimize=True)
        out[v] = str(p)
    return out


def main():
    ap = argparse.ArgumentParser(description="Render EBF post images for a catalog item.")
    ap.add_argument("--catalog", default=str(ROOT / "data" / "catalog.json"))
    ap.add_argument("--id", help="catalog item id")
    ap.add_argument("--index", type=int, help="position in the catalog instead of an id")
    ap.add_argument("--out", default=str(ROOT / "build" / "post-images"))
    ap.add_argument("--variants", default="", help="comma list; default is all four")
    ap.add_argument("--publish", action="store_true",
                    help="write into assets/post-images and print public URLs")
    args = ap.parse_args()

    items = json.loads(Path(args.catalog).read_text())
    if args.id:
        item = next((i for i in items if str(i.get("id")) == args.id), None)
        if item is None:
            sys.exit(f"no catalog item with id {args.id}")
    elif args.index is not None:
        item = items[args.index]
    else:
        sys.exit("pass --id or --index")

    variants = [v.strip() for v in args.variants.split(",") if v.strip()] or None
    if args.publish:
        for v, u in publish(item, variants).items():
            print(f"{v:10s} {u}")
    else:
        for v, p in make_all(item, Path(args.out), variants).items():
            print(f"{v:10s} {p}")


if __name__ == "__main__":
    main()
