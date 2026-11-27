#!/usr/bin/env python3
"""
The video lane's end frame.

Grok makes the video. This puts our card on the end of it -- the real product
photo, the price straight from the catalog, the gold EBF badge, #ad and the
site address -- so every video finishes the same way and tells people where to
go. Shorts descriptions and comments are not clickable, so this end frame and
the channel links are how a viewer reaches the site.

  python3 scripts/add_end_frame.py --id <deal_id> --video raw.mp4 --out final.mp4
  python3 scripts/add_end_frame.py --id <deal_id> --frame-only   # just the picture
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_post_images import Deal, render, SIZES  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "data" / "catalog.json"
HOLD_SECONDS = 2.5


def find(deal_id: str) -> dict:
    for i in json.loads(CATALOG.read_text()):
        if str(i.get("id")) == str(deal_id):
            return i
    sys.exit(f"no catalog deal with id {deal_id}")


def end_frame(item: dict, variant: str, out: Path) -> Path:
    """The last thing a viewer sees. Same picture rules as every other post."""
    img = render(Deal(item), variant)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "PNG")
    return out


def has_audio(video: Path) -> bool:
    p = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
         "stream=index", "-of", "csv=p=0", str(video)],
        capture_output=True, text=True)
    return bool(p.stdout.strip())


def append(video: Path, frame: Path, out: Path, variant: str) -> None:
    w, h, _ = SIZES[variant]
    audio = has_audio(video)
    # Scale and pad the raw cut to the exact post size, then hold the end frame.
    vf = (f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
          f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=0x0F0C08,setsar=1,fps=30,format=yuv420p")
    if audio:
        filt = (f"[0:v]{vf}[v0];[1:v]{vf}[v1];"
                f"[1:a]anull[a1];[v0][0:a][v1][a1]concat=n=2:v=1:a=1[v][a]")
        maps = ["-map", "[v]", "-map", "[a]"]
    else:
        filt = f"[0:v]{vf}[v0];[1:v]{vf}[v1];[v0][v1]concat=n=2:v=1:a=0[v]"
        maps = ["-map", "[v]"]

    with tempfile.TemporaryDirectory() as td:
        tail = Path(td) / "tail.mp4"
        tail_cmd = ["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-t", str(HOLD_SECONDS),
                    "-i", str(frame), "-vf", f"fps=30,format=yuv420p", "-c:v", "libx264", str(tail)]
        if audio:
            tail_cmd[3:3] = ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
            tail_cmd += ["-shortest", "-c:a", "aac"]
        subprocess.run(tail_cmd, check=True)
        out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-i", str(tail),
                        "-filter_complex", filt, *maps,
                        "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                        *(["-c:a", "aac"] if audio else []), str(out)], check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", required=True, help="catalog deal id")
    ap.add_argument("--video", help="Grok's raw cut")
    ap.add_argument("--out", default=str(ROOT / "build" / "video" / "final.mp4"))
    ap.add_argument("--variant", default="shorts", choices=list(SIZES))
    ap.add_argument("--frame-only", action="store_true")
    args = ap.parse_args()

    item = find(args.id)
    if (item.get("source") or "").lower() == "amazon":
        sys.exit("Amazon deals cannot go through the video lane: we may not store their photos or prices.")

    frame = Path(args.out).with_suffix(".endframe.png")
    end_frame(item, args.variant, frame)
    print(f"end frame: {frame}")
    if args.frame_only:
        return
    if not args.video:
        sys.exit("pass --video, or use --frame-only")
    append(Path(args.video), frame, Path(args.out), args.variant)
    print(f"final video: {args.out}")


if __name__ == "__main__":
    main()
