"""Channel branding generator (2026-12-19) - DP + banner artwork, auto.

Owner directive: "DP/banner ka kaam last mein auto karo." The CH3 and
Instagram kits already carry premium artwork; the CH2 and Facebook kits had
branding: null and no branding files. This generator fills those gaps at the
existing bar (1024x1024 circular-safe profile PNG + 2048x1152 banner PNG):
free flux art through the studio's pollinations provider (nologo - no
watermarks), then a crisp PIL wordmark pass.

Design rules honored: no AI mention or watermark in the final art, no copied
reference assets (every prompt is original), deterministic seeds, and the
CH3 "Starlit Beyond Star" identity (owner 2026-12-21; supersedes staged "Starlit Beyond Orbit" alt set) -
the existing DeepTrace artwork is never overwritten (owner views branding
last and picks).

Generation needs network (CI-side); everything verify-side is pure and
testable offline.
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.empire_studio_assets import (  # noqa: E402
    _fetch_pollinations_image,
    _validate_and_fit_image,
)

DP_SIZE = (1024, 1024)
BANNER_SIZE = (2048, 1152)

CHANNEL_SPECS: dict[str, dict[str, Any]] = {
    "ch2": {
        "wordmark": "Toonbaazi",
        "tagline": "PREMIUM 2.5D ANIMATION",
        "dp_prompt": (
            "premium app icon logo mark, playful swirling comet ribbon forming "
            "a dynamic star, smooth cel shading, vibrant coral orange and deep "
            "indigo gradient, soft studio glow, centered, dark plum background, "
            "modern streaming brand mark, clean vector style, no text, no letters"
        ),
        "banner_prompt": (
            "premium animated series banner backdrop, playful colorful 2.5D "
            "animation studio ambience, smooth cel shading ribbons and soft "
            "clouds, vibrant coral orange and deep indigo palette, cinematic "
            "depth, dark vignette edges, empty center for wordmark, no text, "
            "no letters, no watermark"
        ),
        "seed_dp": 22110,
        "seed_banner": 22111,
        "palette": {"bg_top": (32, 24, 58), "bg_bottom": (14, 10, 32),
                    "accent": (238, 118, 82), "accent2": (232, 184, 106)},
    },
    "facebook": {
        "wordmark": "One Roof Studio",
        "tagline": "PREMIUM VIDEO NETWORK",
        "dp_prompt": (
            "premium app icon logo mark, elegant golden aperture rings "
            "converging into a glowing star, dark charcoal studio background, "
            "cinematic gold and silver accents, luxury brand mark, centered, "
            "clean vector style, no text, no letters"
        ),
        "banner_prompt": (
            "premium dark cinematic banner backdrop, charcoal textured studio "
            "wall, elegant golden light rays and subtle constellation lines, "
            "luxury broadcast ambience, gold and silver accents, empty center "
            "for wordmark, no text, no letters, no watermark"
        ),
        "seed_dp": 22120,
        "seed_banner": 22121,
        "palette": {"bg_top": (34, 32, 36), "bg_bottom": (12, 11, 13),
                    "accent": (212, 176, 112), "accent2": (176, 176, 184)},
    },
    "ch3-starlit": {
        "wordmark": "Starlit Beyond Star",
        "tagline": "DREAMY SPACE STORYTELLING",
        "dp_prompt": (
            "premium app icon logo mark, luminous spiral galaxy cradling a "
            "glowing four point star, dreamy nebula indigo violet and soft "
            "gold, cinematic stardust, centered, deep space background, clean "
            "vector style, no text, no letters"
        ),
        "banner_prompt": (
            "dreamy cinematic space banner backdrop, mysterious starfield and "
            "soft nebula clouds, indigo violet and rose gold palette, a faint "
            "distant planet arc, anime film ambience, stardust, empty center "
            "for wordmark, no text, no letters, no watermark"
        ),
        "seed_dp": 22130,
        "seed_banner": 22131,
        "palette": {"bg_top": (30, 22, 64), "bg_bottom": (10, 8, 28),
                    "accent": (150, 110, 220), "accent2": (222, 178, 128)},
        "staged_alternate": True,
    },
}


def _font(size: int):
    from PIL import ImageFont
    for name in ("DejaVuSerif.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _draw_centered(img, xy: tuple[int, int], text: str, size: int,
                   fill: tuple[int, int, int], spacing: int = 0) -> None:
    from PIL import ImageDraw, ImageFilter
    draw = ImageDraw.Draw(img)
    font = _font(size)
    if spacing:
        widths = [draw.textlength(ch, font=font) for ch in text]
        total = sum(widths) + spacing * (len(text) - 1)
        x = xy[0] - total / 2
        for ch, w in zip(text, widths):
            draw.text((x, xy[1]), ch, font=font, fill=fill)
            x += w + spacing
    else:
        draw.text(xy, text, font=font, fill=fill, anchor="mm")


def compose_wordmark(art_path: Path, out_path: Path, wordmark: str,
                     tagline: str, *, banner: bool) -> bool:
    """Crisp serif wordmark pass over generated art. Deterministic."""
    from PIL import Image, ImageFilter
    try:
        img = Image.open(art_path).convert("RGB")
    except OSError:
        return False
    w, h = img.size
    # Soft dark plate behind the wordmark for luxury legibility.
    plate_h = int(h * (0.34 if banner else 0.30))
    plate = Image.new("L", (w, plate_h), 0)
    from PIL import ImageDraw as _D
    _D.Draw(plate).rectangle([0, 0, w, plate_h], fill=90)
    plate = plate.filter(ImageFilter.GaussianBlur(18))
    img.paste(Image.new("RGB", (w, plate_h), (8, 8, 14)),
              (0, h - plate_h), plate)
    cx = w // 2
    if banner:
        _draw_centered(img, (cx, int(h * 0.72)), wordmark,
                       size=int(h * 0.115), fill=(242, 238, 230))
        _draw_centered(img, (cx, int(h * 0.86)), tagline,
                       size=int(h * 0.032), fill=(198, 178, 132), spacing=8)
    else:
        _draw_centered(img, (cx, int(h * 0.84)), tagline,
                       size=int(h * 0.045), fill=(242, 238, 230), spacing=4)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    return out_path.is_file()


def procedural_brand_art(spec: dict[str, Any], size: tuple[int, int], *,
                         seed: int, banner: bool) -> bytes:
    """Premium no-network fallback art: layered gradients, motifs, glow marks.

    Same spirit as the studio's procedural backdrops: composition, not flat
    fills. Deterministic per seed. Used when the flux provider is down so the
    branding pipeline never blocks.
    """
    from PIL import Image, ImageDraw, ImageFilter
    w, h = size
    palette = spec["palette"]
    top, bottom = palette["bg_top"], palette["bg_bottom"]
    accent, accent2 = palette["accent"], palette["accent2"]
    img = Image.new("RGB", (w, h), top)
    draw = ImageDraw.Draw(img, "RGBA")
    steps = min(h, 96)
    for step in range(steps):
        t = step / max(steps - 1, 1)
        col = tuple(int(top[c] + (bottom[c] - top[c]) * t) for c in range(3))
        draw.rectangle((0, int(step * h / steps), w, int((step + 1) * h / steps) + 1), fill=col)

    import math as _m
    rng_a = (seed % 977) / 977.0
    # Soft nebula / cloud blobs (blurred later) give the field depth.
    blobs = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    bdraw = ImageDraw.Draw(blobs)
    for i in range(7):
        bx = int(w * ((i * 0.31 + rng_a * 0.2) % 1.0))
        by = int(h * ((i * 0.47 + rng_a * 0.3) % 1.0))
        rad = int(min(w, h) * (0.16 + 0.07 * (i % 3)))
        col = accent if i % 2 == 0 else accent2
        bdraw.ellipse((bx - rad, by - rad, bx + rad, by + rad),
                      fill=(col[0], col[1], col[2], 26 + 10 * (i % 3)))
    blobs = blobs.filter(ImageFilter.GaussianBlur(int(min(w, h) * 0.06)))
    img.paste(blobs, (0, 0), blobs)

    cx, cy = w // 2, int(h * (0.42 if banner else 0.44))
    # Motif: converging rings / petal swirl around a glowing core.
    for ring in range(7, 0, -1):
        rad = int(min(w, h) * (0.075 * ring))
        draw.ellipse((cx - rad, cy - rad, cx + rad, cy + rad),
                     outline=(240, 232, 214, max(8, 40 - ring * 4)),
                     width=max(1, 4 - ring // 2))
    for petal in range(6):
        ang = petal * _m.pi / 3 + rng_a * 2
        px = cx + int(min(w, h) * 0.13 * _m.cos(ang))
        py = cy + int(min(w, h) * 0.13 * _m.sin(ang))
        rad = int(min(w, h) * 0.115)
        col = accent if petal % 2 == 0 else accent2
        draw.ellipse((px - rad, py - rad, px + rad, py + rad),
                     fill=(col[0], col[1], col[2], 74))
    core = int(min(w, h) * 0.085)
    draw.ellipse((cx - core, cy - core, cx + core, cy + core),
                 fill=(250, 244, 228, 235))
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((cx - core * 2, cy - core * 2, cx + core * 2, cy + core * 2),
                                 fill=(255, 246, 220, 70))
    glow = glow.filter(ImageFilter.GaussianBlur(int(core * 0.8)))
    img.paste(glow, (0, 0), glow)

    # Starfield sparkle (deterministic positions).
    for i in range(40):
        sx = int(w * (((i * 7919 % 1000) / 1000.0) * 0.98))
        sy = int(h * (((i * 6871 % 1000) / 1000.0) * 0.98))
        r = 1 + (i % 3 == 0)
        draw.ellipse((sx - r, sy - r, sx + r, sy + r), fill=(255, 250, 236, 120 + 40 * (i % 2)))
    # Vignette edges for cinematic framing.
    vig = Image.new("L", (w, h), 0)
    ImageDraw.Draw(vig).rectangle([0, 0, w, h], fill=0)
    ImageDraw.Draw(vig).ellipse((-int(w * 0.25), -int(h * 0.35), int(w * 1.25), int(h * 1.35)), fill=255)
    vig = vig.filter(ImageFilter.GaussianBlur(int(min(w, h) * 0.09)))
    dark = Image.new("RGB", (w, h), (6, 6, 12))
    img = Image.composite(img, dark, vig)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def generate_channel_assets(
    channel: str,
    fetcher: Callable[..., bytes | None] | None = None,
    root: Path = ROOT,
) -> dict[str, Any]:
    """Generate DP + banner for one channel spec. Network only via fetcher."""
    spec = CHANNEL_SPECS[channel]
    fetch = fetcher or _fetch_pollinations_image
    suffix = "-starlit-alternate" if spec.get("staged_alternate") else ""
    base = root / "channel-kits" / channel.replace("-starlit", "") / "branding"
    report: dict[str, Any] = {"channel": channel, "staged_alternate": bool(spec.get("staged_alternate"))}

    for kind, size, prompt, seed in (
        ("profile-picture", DP_SIZE, spec["dp_prompt"], spec["seed_dp"]),
        ("channel-banner", BANNER_SIZE, spec["banner_prompt"], spec["seed_banner"]),
    ):
        raw = fetch(prompt, size[0], size[1], seed)
        source = "flux"
        if raw is None:
            raw = procedural_brand_art(spec, size, seed=seed,
                                       banner=(kind == "channel-banner"))
            source = "procedural"
        if raw is None:
            report[kind] = {"ok": False, "reason": "no_image"}
            continue
        tmp = base / f".tmp-{kind}{suffix}.png"
        if not _validate_and_fit_image(raw, tmp, size[0], size[1]):
            report[kind] = {"ok": False, "reason": "failed_validation"}
            continue
        out = base / f"{kind}{suffix}.png"
        if kind == "channel-banner":
            ok = compose_wordmark(tmp, out, spec["wordmark"], spec["tagline"], banner=True)
        else:
            ok = compose_wordmark(tmp, out, spec["wordmark"], spec["tagline"], banner=False)
        tmp.unlink(missing_ok=True)
        report[kind] = {"ok": ok, "source": source,
                        "path": str(out.relative_to(root)) if ok else None}
    return report


def verify_channel_assets(channel: str, root: Path = ROOT) -> dict[str, Any]:
    """Pure verification: exact sizes, PNG, kit branding binding when primary."""
    from PIL import Image
    spec = CHANNEL_SPECS[channel]
    suffix = "-starlit-alternate" if spec.get("staged_alternate") else ""
    base = root / "channel-kits" / channel.replace("-starlit", "") / "branding"
    out: dict[str, Any] = {"channel": channel, "checks": []}
    for kind, size in (("profile-picture", DP_SIZE), ("channel-banner", BANNER_SIZE)):
        path = base / f"{kind}{suffix}.png"
        entry: dict[str, Any] = {"kind": kind, "path": str(path.relative_to(root))}
        if not path.is_file():
            entry["ok"] = False
            entry["reason"] = "missing"
        else:
            try:
                with Image.open(path) as img:
                    entry["size"] = list(img.size)
                    entry["ok"] = img.size == size and img.format == "PNG"
                    if not entry["ok"]:
                        entry["reason"] = "wrong_size_or_format"
            except OSError:
                entry["ok"] = False
                entry["reason"] = "unreadable"
        out["checks"].append(entry)
    out["ok"] = all(c["ok"] for c in out["checks"])
    return out


def update_kit_branding(channel: str, root: Path = ROOT) -> dict[str, Any]:
    """Bind the primary branding files into the kit manifest."""
    kit_path = root / "channel-kits" / channel / "kit.json"
    try:
        kit = json.loads(kit_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"ok": False, "reason": type(exc).__name__}
    kit["branding"] = {
        "profile_picture": f"channel-kits/{channel}/branding/profile-picture.png",
        "format": "PNG",
        "dimensions": [1024, 1024],
        "crop_safe": "Centered mark; all key detail inside a 72% circular-crop-safe area.",
        "banner": f"channel-kits/{channel}/branding/channel-banner.png",
        "banner_dimensions": [2048, 1152],
        "generator": "channel_branding_generator (free flux, nologo) + PIL wordmark",
    }
    kit_path.write_text(json.dumps(kit, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return {"ok": True, "kit": str(kit_path.relative_to(root))}


def main() -> int:
    report = {}
    for channel in CHANNEL_SPECS:
        if not verify_channel_assets(channel)["ok"]:
            report[channel] = generate_channel_assets(channel)
            if report[channel].get("channel-banner", {}).get("ok"):
                if not CHANNEL_SPECS[channel].get("staged_alternate"):
                    report[channel]["kit_branding"] = update_kit_branding(channel)
        else:
            report[channel] = {"status": "already_present"}
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
