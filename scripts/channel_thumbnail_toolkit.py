"""Channel thumbnail toolkit (2026-12-19) - generic, per-channel styled.

Closes the idea-to-final pipeline gap: CH3 (and any channel) uploads a
video but no custom thumbnail. This module:

1. picks a strong frame from the rendered video (highest visual energy of a
   sample of evenly spaced candidates - no external assets, no stock photos,
   frames come from our own renders so the channel look stays consistent);
2. composes a 1280x720 thumbnail (frame + dark gradient + focal text) with
   a per-channel style config (palette kept generic; the owner reviews art
   direction last and can replace files at any time);
3. uploads to the YouTube thumbnails.set endpoint with the same OAuth flow
   the publish scripts already use.

Fail-soft by design at the publish site: a thumbnail problem must never
roll back an already-uploaded video; it reports and continues.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import urllib.request
from pathlib import Path

THUMB_SPECS = {
    "CH3": {
        "canvas": [1280, 720],
        "gradient_rgba": (8, 10, 28, 210),
        "focal_rgb": (235, 226, 255),
        "brand": "STARLIT BEYOND ORBIT",
        "brand_rgb": (160, 140, 255),
    },
    "CH2": {
        "canvas": [1280, 720],
        "gradient_rgba": (16, 20, 34, 200),
        "focal_rgb": (255, 240, 220),
        "brand": "TOONBAAZI",
        "brand_rgb": (255, 170, 90),
    },
    "CH1": {
        "canvas": [1280, 720],
        "gradient_rgba": (10, 6, 8, 215),
        "focal_rgb": (255, 214, 150),
        "brand": "UNFORTUNATELY HUMAN",
        "brand_rgb": (220, 60, 50),
    },
}

UPLOAD_ENDPOINT = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"


def _ffmpeg_bin() -> str:
    for c in ("ffmpeg",):
        try:
            subprocess.run([c, "-version"], capture_output=True, timeout=20, check=True)
            return c
        except Exception:
            continue
    # environments without system ffmpeg (CI sandboxes) fall back to the
    # imageio-ffmpeg bundled binary — same route as the render rig (2026-12-21).
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        subprocess.run([exe, "-version"], capture_output=True, timeout=20, check=True)
        return exe
    except Exception:
        pass
    raise RuntimeError("ffmpeg unavailable")


def pick_strong_frame(video_path: Path, out_jpg: Path, *, samples: int = 8) -> dict:
    """Extract evenly spaced frames and keep the visually strongest one."""
    ff = _ffmpeg_bin()
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    work = out_jpg.parent / (out_jpg.stem + "-cand")
    work.mkdir(exist_ok=True)
    dur_proc = subprocess.run(
        [ff, "-i", str(video_path), "-f", "null", "-"],
        capture_output=True, text=True, timeout=120, check=False,
    )
    import re
    m = re.search(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)", dur_proc.stderr or "")
    total = (int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))) if m else 5.0
    total = max(total, 1.0)
    from PIL import Image
    best_path, best_score = None, -1.0
    for i in range(samples):
        t = total * (0.12 + 0.76 * i / max(samples - 1, 1))
        cand = work / f"f{i:02d}.jpg"
        subprocess.run(
            [ff, "-y", "-ss", f"{t:.2f}", "-i", str(video_path), "-frames:v", "1", "-q:v", "2", str(cand)],
            capture_output=True, timeout=60, check=False,
        )
        if not cand.is_file():
            continue
        try:
            img = Image.open(cand).convert("L").resize((160, 90))
            px = list(img.getdata())
            mean = sum(px) / len(px)
            score = sum((p - mean) ** 2 for p in px) / len(px)
        except Exception:
            continue
        if score > best_score:
            best_score, best_path = score, cand
    if best_path is None:
        raise RuntimeError("no frame extractable for thumbnail")
    best_path.replace(out_jpg)
    for leftover in work.glob("*.jpg"):
        leftover.unlink()
    work.rmdir()
    return {"frame": str(out_jpg), "visual_energy": round(best_score, 1)}


def compose_thumbnail(frame_jpg: Path, out_jpg: Path, *, focal_text: str, channel: str = "CH3") -> dict:
    """1280x720 thumbnail: our rendered frame + gradient + focal text."""
    from PIL import Image, ImageDraw, ImageFont
    spec = THUMB_SPECS.get(channel, THUMB_SPECS["CH3"])
    w, h = spec["canvas"]
    img = Image.open(frame_jpg).convert("RGB").resize((w, h))
    grad = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    r, g, b, a = spec["gradient_rgba"]
    for y in range(int(h * 0.55)):
        alpha = int(a * (y / (h * 0.55)))
        gd.line([(0, y), (w, y)], fill=(r, g, b, alpha))
    img = Image.alpha_composite(img.convert("RGBA"), grad).convert("RGB")
    d = ImageDraw.Draw(img)
    font_big = ImageFont.load_default()
    font_small = ImageFont.load_default()
    text = " ".join(focal_text.split()[:3]).upper()[:24] or "NEW EPISODE"
    try:
        font_big = ImageFont.truetype("DejaVuSans-Bold.ttf", 92)
        font_small = ImageFont.truetype("DejaVuSans-Bold.ttf", 34)
    except Exception:
        pass
    d.text((64, h - 210), text, font=font_big, fill=spec["focal_rgb"],
           stroke_width=3, stroke_fill=(0, 0, 0))
    d.text((66, h - 96), spec["brand"], font=font_small, fill=spec["brand_rgb"])
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_jpg, "JPEG", quality=90)
    return {"thumbnail": str(out_jpg), "focal_text": text, "channel": channel}


def upload_thumbnail(video_id: str, jpg_path: Path, *, client_id: str,
                     client_secret: str, refresh_token: str,
                     channel: str = "CH3") -> dict:
    """POST to YouTube thumbnails.set with the standard OAuth refresh flow.

    Fail-closed like every other publisher: this function reaches the upload
    endpoint itself, so it reads the owner publish lock itself instead of
    trusting its caller to have done so. A locked or unknown lane (or an
    unreadable lock file) raises before any network call is made.
    """
    try:
        from scripts import owner_publish_lock
    except ImportError:  # run as a plain script inside scripts/
        import owner_publish_lock  # type: ignore[no-redef]
    lane = str(channel).strip().lower()
    verdict = owner_publish_lock.evaluate(lane)
    if verdict.get("authorized") is not True:
        raise RuntimeError(
            f"owner publish lock refuses {lane}: {verdict.get('state')} "
            f"({verdict.get('reason')})")
    import urllib.parse
    data = urllib.parse.urlencode({
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }).encode()
    tok = json.loads(urllib.request.urlopen(
        urllib.request.Request("https://oauth2.googleapis.com/token", data=data),
        timeout=30).read())["access_token"]
    boundary = "thumbset1234"
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"snippet\"; "
        f"filename=\"snippet.json\"\r\nContent-Type: application/json\r\n\r\n"
        f"{json.dumps({'videoId': video_id})}\r\n"
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"thumbnail\"; "
        f"filename=\"thumb.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n"
    ).encode() + jpg_path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        f"{UPLOAD_ENDPOINT}?videoId={video_id}", data=body,
        headers={
            "Authorization": f"Bearer {tok}",
            "Content-Type": f"multipart/related; boundary={boundary}",
        }, method="POST")
    resp = json.loads(urllib.request.urlopen(req, timeout=60).read())
    return {"ok": True, "video_id": video_id,
            "thumbnail": (resp.get("items") or [{}])[0].get("url")}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--channel", default="CH3")
    ap.add_argument("--focal-text", default="")
    ap.add_argument("--out", default="runtime/thumbnails/thumb.jpg")
    args = ap.parse_args()
    frame = pick_strong_frame(Path(args.video), Path(args.out).with_suffix(".frame.jpg"))
    comp = compose_thumbnail(Path(frame["frame"]), Path(args.out),
                             focal_text=args.focal_text, channel=args.channel)
    print(json.dumps({**frame, **comp}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
