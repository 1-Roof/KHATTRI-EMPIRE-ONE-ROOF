"""Build the combo sample reel: luxury lounge bg + anonymous avatar host + serif line.

Free-only: PIL frames + imageio-ffmpeg bundled encoder. No stickers, no emoji.
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
import imageio_ffmpeg

ROOT = Path(__file__).resolve().parent
BG = ROOT / "assets" / "bg-lounge.png"
AV = ROOT / "assets" / "avatar-host.png"
OUT = ROOT / "combo-sample-reel.mp4"

W, H = 1080, 1920
FPS = 30
DUR = 7.0
N = int(FPS * DUR)
GOLD = (212, 175, 55)
SOFT = (232, 224, 210)
MUTED = (150, 140, 120)

SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def tracked(draw, xy, text, font, fill, track):
    x, y = xy
    for ch in text:
        draw.text((x, y), ch, font=font, fill=fill)
        x += draw.textlength(ch, font=font) + track
    return x - track


def main():
    bg_full = Image.open(BG).convert("RGB")
    # pre-cover so the slow zoom never reaches past the image edge
    bw0, bh0 = bg_full.size
    cover = max(W / bw0, H / bh0) * 1.16
    bg_full = bg_full.resize((int(bw0 * cover), int(bh0 * cover)), Image.LANCZOS)
    av_full = Image.open(AV).convert("RGB")

    # Pre-crop avatar into a portrait card with a gold hairline border.
    aw, ah = av_full.size
    # center portrait crop (3:4)
    target = 3 / 4
    cw = min(aw, int(ah * target))
    chh = min(ah, int(aw / target))
    left = (aw - cw) // 2
    top = int((ah - chh) * 0.18)  # bias upward so the hat stays in frame
    av_card = av_full.crop((left, top, left + cw, top + chh)).resize((520, 693), Image.LANCZOS)
    framed = Image.new("RGB", (532, 705), (18, 16, 14))
    framed.paste(av_card, (6, 6))
    d = ImageDraw.Draw(framed)
    d.rectangle([3, 3, 528, 701], outline=GOLD, width=2)
    avatar = framed

    # pick the largest size that fits both lines inside 940px with tracking
    font_size, track = 74, 26
    while font_size > 40:
        f = ImageFont.truetype(SERIF, font_size)
        tmp = ImageDraw.Draw(Image.new("RGB", (10, 10)))
        widest = max(
            sum(tmp.textlength(c, font=f) + track for c in line) - track
            for line in ("LUXURY ISN'T LOUD.", "IT'S DISCIPLINE.")
        )
        if widest <= 940:
            break
        font_size -= 2
        track = max(8, track - 2)
    font_line = ImageFont.truetype(SERIF, font_size)
    font_tag = ImageFont.truetype(SANS, 30)
    font_tiny = ImageFont.truetype(SANS, 24)

    writer = imageio_ffmpeg.write_frames(
        str(OUT), (W, H), fps=FPS, codec="libx264", quality=None,
        macro_block_size=1, output_params=["-crf", "18", "-pix_fmt", "yuv420p"],
    )
    writer.send(None)

    for i in range(N):
        t = i / N
        # slow luxury zoom on the background (1.00 -> 1.10)
        z = 1.0 + 0.10 * t
        bw, bh = bg_full.size
        zw, zh = int(bw * z), int(bh * z)
        bg = bg_full.resize((zw, zh), Image.LANCZOS)
        # keep upper-middle region (9:16 center crop)
        cx, cy = zw // 2, int(zh * 0.45)
        left = max(0, min(zw - W, cx - W // 2))
        top = max(0, min(zh - H, cy - H // 2))
        frame = bg.crop((left, top, left + W, top + H))

        # subtle darkening for text contrast (premium, not flat)
        veil = Image.new("RGB", (W, H), (0, 0, 0))
        frame = Image.blend(frame, veil, 0.28)

        draw = ImageDraw.Draw(frame)

        # avatar card: fade in0.7s-1.5s, gentle float, lands upper-center
        if t * DUR >= 0.7:
            av_t = min(1.0, (t * DUR - 0.7) / 0.8)
            alpha = int(255 * (av_t * av_t * (3 - 2 * av_t)))  # smoothstep
            float_y = int(7 * math.sin(2 * math.pi * t * 0.55))
            ax = (W - avatar.width) // 2
            ay = 360 + float_y
            card = avatar.copy()
            # alpha via mask
            mask = Image.new("L", avatar.size, alpha)
            frame.paste(card, (ax, ay), mask)

        # headline: fade in 2.2s, tracked serif caps
        if t * DUR >= 2.2:
            h_t = min(1.0, (t * DUR - 2.2) / 0.9)
            ha = int(255 * (h_t * h_t * (3 - 2 * h_t)))
            col = tuple(int(c * ha / 255) + int(b * (1 - ha / 255)) for c, b in zip(GOLD, (0, 0, 0)))
            line = "LUXURY ISN'T LOUD."
            # measure then center
            tmp = ImageDraw.Draw(Image.new("RGB", (10, 10)))
            total = sum(tmp.textlength(c, font=font_line) + track for c in line) - track
            x = (W - total) // 2
            tracked(draw, (x, 1180), line, font_line, col, track)
            line2 = "IT'S DISCIPLINE."
            total2 = sum(tmp.textlength(c, font=font_line) + track for c in line2) - track
            x2 = (W - total2) // 2
            tracked(draw, (x2, 1285), line2, font_line, col, track)

        # small brand tag, appears late, muted
        if t * DUR >= 4.2:
            tag = "MIDNIGHT VELVET"
            tw = draw.textlength(tag, font=font_tag)
            draw.text(((W - tw) / 2, 1470), tag, font=font_tag, fill=MUTED)
            # thin gold rule
            draw.line([(W // 2 - 130, 1540), (W // 2 + 130, 1540)], fill=(*GOLD,), width=1)

        # tiny sample notice (honest preview label)
        tw = draw.textlength("sample preview", font=font_tiny)
        draw.text(((W - tw) / 2, 1830), "sample preview", font=font_tiny, fill=(95, 90, 82))

        # fades: in first0.5s, out last0.6s (fractions of total duration)
        fade = 1.0
        fin = 0.5 / DUR
        fout = 0.6 / DUR
        if t < fin:
            fade = min(fade, t / fin)
        if t > 1 - fout:
            fade = min(fade, (1 - t) / fout)
        fade = max(0.0, min(1.0, fade))
        if fade < 1.0:
            black = Image.new("RGB", (W, H), (0, 0, 0))
            frame = Image.blend(black, frame, fade)

        writer.send(frame.tobytes())

    writer.close()
    print("wrote", OUT, OUT.stat().st_size, "bytes,", DUR, "s")


if __name__ == "__main__":
    main()
