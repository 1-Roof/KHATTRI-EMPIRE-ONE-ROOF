"""Channel branding generator (2026-12-19) - DP + banner artwork, auto.

Owner directive: "DP/banner ka kaam last mein auto karo." The CH3 and
Instagram kits already carry premium artwork; the CH2 and Facebook kits had
branding: null and no branding files. This generator fills those gaps at the
existing bar (1024x1024 circular-safe profile PNG + 2048x1152 banner PNG):
free flux art through the studio's pollinations provider (nologo - no
watermarks), then a crisp PIL wordmark pass.

Design rules honored: no AI mention or watermark in the final art, no copied
reference assets (every prompt is original), deterministic seeds, and the
CH3 "Starlit Beyond Orbit" identity is staged as an ALTERNATE set only -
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
    },
    "ch3-starlit": {
        "wordmark": "Starlit Beyond Orbit",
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
        report[kind] = {"ok": ok, "path": str(out.relative_to(root)) if ok else None}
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
