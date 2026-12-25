#!/usr/bin/env python3
"""CH2 Toonbaazi 2.5D Keyframe Motion-Comic Fallback Engine (V2, Honest CPU Tier).

Honest boundary:
  - The 43 V4 keyframes (`EP01_S01_A_KEYFRAME.png` .. `EP01_S14_C_KEYFRAME.png`)
    are single-layer flattened PNG paintings (NOT layered PSD/Spine rigs and
    NOT 3D `.blend`/`.glb` character models).
  - On CPU alone (GitHub Actions without a GPU), `PIL.Image.Transform.MESH`
    cannot hallucinate opening mouths, blinking eyes, or moving separate limbs.
    It provides subtle 2.5D depth-parallax, breathing sway, dynamic speaker-side
    framing and dust motes over the intact V4 artwork.
  - Lip movement of the current speaker is drawn by `scripts/ch2_mouth_rig.py`
    when the episode has a `mouth-rig.json` (stylised cartoon mouths driven by the
    voice take, not neural lip-sync).
  - Real blinking, head turns, and photoreal lip-sync on these flat PNGs require the
    GPU neural pass in `scripts/ch2_neural_animate.py` + `toonbaazi/colab/ch2_free_gpu_studio.ipynb`
    (LivePortrait + MuseTalk), OR dedicated layered PSD / 3D character models.

Zero paid APIs, zero ugly geometric replacement characters, zero publish authority.
"""

from __future__ import annotations

import math
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import ch2_mouth_rig  # noqa: E402

DEFAULT_WIDTH = 1920
DEFAULT_HEIGHT = 1080
# Matches ch2_video_assembler.DEFAULT_FPS on purpose: a caller that forgets `fps`
# must not quietly render the lane at a different rate than the bar asks for.
DEFAULT_FPS = 60

# Normalized (x, y) anchor centers of characters in the 43 16:9 keyframes
# Verified against EP01_S01_A / S01_B / S02_A artwork:
# GOLU sits left (~0.25), ROCKY center (~0.48), KHATTRI right (~0.72).
CHARACTER_ANCHORS: dict[str, tuple[float, float]] = {
    "GOLU": (0.25, 0.38),
    "ROCKY": (0.48, 0.34),
    "KHATTRI": (0.72, 0.38),
    "PROFESSOR": (0.50, 0.35),
}

# Compatible character metadata registry (retained for downstream tests/tools)
CHARACTER_SPECS: dict[str, dict[str, Any]] = {
    "GOLU": {"anchor": CHARACTER_ANCHORS["GOLU"], "side": "left"},
    "ROCKY": {"anchor": CHARACTER_ANCHORS["ROCKY"], "side": "center"},
    "KHATTRI": {"anchor": CHARACTER_ANCHORS["KHATTRI"], "side": "right"},
    "PROFESSOR": {"anchor": CHARACTER_ANCHORS["PROFESSOR"], "side": "center"},
}


def pick_pose_and_emotion(cue_id: str, speaker: str, dialogue: str) -> tuple[str, str]:
    """Choose expressive acting energy + facial emotion profile from cue/dialogue."""
    d = dialogue.lower()
    spk = speaker.strip().upper()
    if cue_id == "S01-001":
        return "point", "amused"
    if cue_id == "S01-002" or "?" in d or "maanga" in d or "democracy" in d:
        return "palms_up", "shocked"
    if cue_id == "S01-003" or "naam" in d or "dabana" in d or "09:00" in d:
        return "finger_up", "deadpan"
    if "phone" in d or "signal" in d or "wifi" in d:
        return "hold_phone", "excited"
    if "fan" in d or "ceiling" in d or "upar" in d:
        return "point_up", "deadpan" if spk == "KHATTRI" else ("excited" if spk == "GOLU" else "confused")
    if "bharam" in d or "speed" in d:
        return "arms_crossed", "smug"
    if spk == "KHATTRI":
        return "chin_think", "deadpan"
    if spk == "GOLU":
        return "palms_up", "excited"
    return "point", "smug"


def pick_camera_shot(
    idx: int,
    speaker: str,
    cue_id: str,
    *,
    cut_role: str = "",
    camera_move: str = "",
    focus_override: str = "",
) -> dict[str, Any]:
    """Select dynamic cinema framing: wide trio establishing, speaker push-in, or listener reaction."""
    spk = (focus_override or speaker).strip().upper()
    role = (cut_role or "").strip().lower()
    if role == "establish_parallax":
        return {"mode": "wide_trio", "zoom": 1.03, "focus": "CENTER", "move": camera_move or "parallax_pan_right"}
    if role == "reaction_pause":
        other = "KHATTRI" if spk == "GOLU" else ("GOLU" if spk == "ROCKY" else "ROCKY")
        return {"mode": "closeup", "zoom": 1.18, "focus": focus_override.strip().upper() or other, "move": camera_move or "dolly_pull_out"}
    if role == "speaker_lipsync" and spk in ("GOLU", "ROCKY", "KHATTRI", "PROFESSOR"):
        return {"mode": "closeup", "zoom": 1.25, "focus": spk, "move": camera_move or "dolly_push_in"}
    if idx == 0 or (cue_id.endswith("-001") and idx % 4 == 0):
        return {"mode": "wide_trio", "zoom": 1.03, "focus": "CENTER", "move": camera_move or "dolly_push_in"}
    if spk in ("GOLU", "ROCKY", "KHATTRI", "PROFESSOR"):
        if idx % 3 == 2:
            return {"mode": "wide_trio", "zoom": 1.06, "focus": spk, "move": camera_move or "parallax_pan_left"}
        return {"mode": "closeup", "zoom": 1.24, "focus": spk, "move": camera_move or "dolly_push_in"}
    return {"mode": "wide_trio", "zoom": 1.04, "focus": "CENTER", "move": camera_move or "dolly_push_in"}


def viseme_at_time(mouth_cues: list[dict[str, Any]], t_sec: float) -> str:
    """Return active phoneme mouth shape ('X', 'A'..'H') at timestamp t_sec."""
    for cue in mouth_cues:
        if float(cue.get("start", 0.0)) <= t_sec < float(cue.get("end", 0.0)):
            return str(cue.get("value") or "X")
    return "X"


def viseme_energy(mouth_val: str) -> float:
    """Convert phoneme shape into normalized syllable motion energy (0.0..1.0)."""
    v = mouth_val.upper()
    if v in ("D", "E", "H"):
        return 1.0
    if v in ("C", "F", "G"):
        return 0.65
    if v in ("A", "B"):
        return 0.35
    return 0.0


def build_puppet_mesh_quads(
    width: int,
    height: int,
    *,
    speaker: str,
    t_sec: float,
    speech_energy: float,
    emotion: str,
    cols: int = 16,
    rows: int = 9,
) -> list[tuple[tuple[int, int, int, int], tuple[float, float, float, float, float, float, float, float]]]:
    """Build C-accelerated `PIL.Image.Transform.MESH` quads for 2.5D puppet
    motion directly on a 1920x1080 painted keyframe image.

    - Speaking character's head/shoulder zone performs subtle syllable-synced
      nodding, lean, and squash/stretch.
    - Non-speaking characters breathe gently out of phase.
    - Bottom foreground (table & chai glasses, y >= 0.78) stays pinned (`dy=0`).
    - Upper background subtly parallax-shifts with 2.5D camera drift.
    """
    spk_ax, spk_ay = CHARACTER_ANCHORS.get(speaker.upper(), (0.50, 0.36))
    impact_amp = 1.15 if emotion in ("shocked", "excited") else 1.0
    # Keep motion subtle and non-jelly so straight café walls & character faces stay sharp
    nod_dy = speech_energy * 2.2 * impact_amp * math.sin(t_sec * 11.0)
    lean_dx = speech_energy * 1.1 * math.sin(t_sec * 5.5)
    parallax_dx = math.sin(t_sec * 0.9) * 2.5

    vx: list[list[float]] = []
    vy: list[list[float]] = []
    for r in range(rows + 1):
        row_x: list[float] = []
        row_y: list[float] = []
        ny = r / rows
        # Pin bottom foreground table (y >= 0.78) cleanly to zero motion
        table_pin = max(0.0, min(1.0, (0.78 - ny) / 0.22)) if ny < 0.78 else 0.0
        for c in range(cols + 1):
            nx = c / cols
            sx = nx * width
            sy = ny * height

            # Subtle 2.5D depth parallax without distorting vertical architecture
            is_fg = 0.10 <= nx <= 0.90 and 0.16 <= ny <= 0.78
            dx = (-parallax_dx * 0.45 if is_fg else parallax_dx * 0.30) * table_pin
            dy = 0.0

            # Gentle breathing across all 3 character zones
            for cname, (cx, cy) in CHARACTER_ANCHORS.items():
                if cname == "PROFESSOR":
                    continue
                dist2 = ((nx - cx) / 0.18) ** 2 + ((ny - cy) / 0.28) ** 2
                w = math.exp(-dist2) * table_pin
                phase = 0.0 if cname == "GOLU" else (1.7 if cname == "ROCKY" else 3.1)
                breath = math.sin(t_sec * 2.2 + phase) * 1.4
                dy -= breath * w
                if cname == speaker.upper():
                    dy -= nod_dy * w
                    dx -= lean_dx * w

            # Fallback speaker motion if speaker is PROFESSOR or custom
            if speaker.upper() not in ("GOLU", "ROCKY", "KHATTRI"):
                dist2 = ((nx - spk_ax) / 0.22) ** 2 + ((ny - spk_ay) / 0.28) ** 2
                w = math.exp(-dist2) * table_pin
                dy -= nod_dy * w
                dx -= lean_dx * w

            # Clamp source sample points safely inside image bounds
            row_x.append(max(0.0, min(float(width), sx + dx)))
            row_y.append(max(0.0, min(float(height), sy + dy)))
        vx.append(row_x)
        vy.append(row_y)

    quads = []
    for r in range(rows):
        y0 = int(round(r * height / rows))
        y1 = int(round((r + 1) * height / rows))
        for c in range(cols):
            x0 = int(round(c * width / cols))
            x1 = int(round((c + 1) * width / cols))
            # Pillow MESH vertex order: NW, SW, SE, NE
            quad = (
                vx[r][c],
                vy[r][c],
                vx[r + 1][c],
                vy[r + 1][c],
                vx[r + 1][c + 1],
                vy[r + 1][c + 1],
                vx[r][c + 1],
                vy[r][c + 1],
            )
            quads.append(((x0, y0, x1, y1), quad))
    return quads


def _prepare_keyframe_canvas(src_img_path: Path, width: int, height: int) -> Any:
    from PIL import Image  # type: ignore

    img = Image.open(src_img_path).convert("RGBA")
    if img.size != (width, height):
        src_r = img.width / max(1, img.height)
        dst_r = width / max(1, height)
        if src_r > dst_r:
            nh = height
            nw = int(height * src_r)
        else:
            nw = width
            nh = int(width / max(0.1, src_r))
        img = img.resize((nw, nh), Image.Resampling.LANCZOS)
        left = max(0, (nw - width) // 2)
        top = max(0, (nh - height) // 2)
        img = img.crop((left, top, left + width, top + height))
    return img


def _apply_scene_atmosphere(
    frame: Any,
    width: int,
    height: int,
    scene: str,
    shot_id: str,
    t_sec: float,
) -> None:
    """Add living atmospheric dust motes and the S01-B lightning flash
    directly over the painted keyframe without obscuring faces."""
    from PIL import Image, ImageDraw, ImageEnhance  # type: ignore

    # Draw on a clear layer and blend it. Drawing straight on an RGBA frame
    # stores the colour at full strength, which put a solid orange disc over the
    # table lantern in every S01 shot.
    layer = Image.new("RGBA", frame.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    sc_upper = scene.strip().upper()
    # Dust motes only. No drawn rain: the trio sits indoors and the rain is
    # already painted in the windows; streaks over the frame fell on their faces.
    # No drawn lantern glow either: the lantern is at a different place in each
    # keyframe, so a fixed spot landed on hands and jackets.
    is_climax = sc_upper in ("S11", "S12", "S13", "S14")
    mote_col = (255, 198, 128, 80) if is_climax else (255, 224, 165, 70)
    for m_i in range(24):
        mx = (m_i * 71 + int(math.sin(t_sec * 0.9 + m_i) * 16)) % width
        my = (m_i * 53 - int(t_sec * 34)) % int(height * 0.80)
        mr = 2 + (m_i % 3)
        draw.ellipse((mx - mr, my - mr, mx + mr, my + mr), fill=mote_col)
    frame.alpha_composite(layer)

    # S01-B dramatic lightning flash
    if shot_id == "S01-B" and 0.22 <= (t_sec % 3.5) <= 0.40:
        bright = ImageEnhance.Brightness(frame.convert("RGB")).enhance(1.24).convert("RGBA")
        frame.paste(bright, (0, 0))


def render_rigged_segment(
    ffmpeg: str,
    episode_dir: Path,
    unit: dict[str, Any],
    aud_wav: Path,
    mouth_cues: list[dict[str, Any]],
    sub_png: Path | None,
    out_seg: Path,
    *,
    unit_idx: int,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    fps: int = DEFAULT_FPS,
    is_first: bool = False,
    is_last: bool = False,
) -> tuple[bool, str]:
    """Animate the ACTUAL keyframe artwork via 2.5D Mesh Puppet Rigging +
    depth parallax + speaker push-in cuts, piped straight to FFmpeg."""
    from PIL import Image  # type: ignore

    src_img = ROOT / str(unit.get("image") or "")
    if not src_img.is_file():
        return False, f"missing_keyframe:{unit.get('image')}"

    dur = float(unit["duration_seconds"])
    frames = max(1, int(round(dur * fps)))
    scene = str(unit.get("scene") or "S01")
    speaker = str(unit.get("speaker") or "ROCKY").strip().upper()
    dialogue = str(unit.get("dialogue") or "")
    cue_id = str(unit.get("cue_id") or "")
    shot_id = str(unit.get("shot_id") or "")

    _pose, emotion = pick_pose_and_emotion(cue_id, speaker, dialogue)
    cam = pick_camera_shot(
        unit_idx,
        speaker,
        cue_id,
        cut_role=str(unit.get("cut_role") or ""),
        camera_move=str(unit.get("camera_move") or ""),
        focus_override=str(unit.get("focus_character") or ""),
    )
    base_img = _prepare_keyframe_canvas(src_img, width, height)
    rig = ch2_mouth_rig.load_rig(episode_dir)
    src_size = Image.open(src_img).size
    painter = None
    track: list[tuple[float, float]] = []
    if str(unit.get("cut_role") or "") == "speaker_lipsync":
        mark = ch2_mouth_rig.mouth_for(rig, str(src_img), speaker)
        if mark is not None and cue_id not in (rig.get("offscreen_cues") or {}):
            painter = ch2_mouth_rig.MouthPainter(base_img, src_size, mark)
            track = ch2_mouth_rig.openness_track(aud_wav, frames, fps)
    # Frame the face that is really there; fixed left/center/right anchors point at
    # the wrong person whenever a keyframe seats the trio differently.
    face = ch2_mouth_rig.face_for(rig, str(src_img), str(cam["focus"])) if cam["mode"] == "closeup" else None
    face_px = ch2_mouth_rig.to_canvas(src_size, width, height, *face) if face else None
    if painter is not None:
        # Close enough that the mouth is about 5% of the picture width.
        cam["zoom"] = max(1.3, min(2.1, 0.05 * width / max(1.0, painter.w)))
    elif cam["mode"] == "closeup" and rig.get("faces") and face_px is None:
        cam["zoom"] = 1.08  # requested listener is not in this picture: stay wide
    sub_img = Image.open(sub_png).convert("RGBA") if (sub_png and sub_png.is_file()) else None

    vf_parts = []
    if is_first:
        vf_parts.append("fade=t=in:st=0:d=0.25")
    if is_last:
        vf_parts.append(f"fade=t=out:st={max(0.0, dur - 0.30):.2f}:d=0.30")
    vf_parts.append("format=yuv420p")

    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        str(fps),
        "-i",
        "-",
        "-vf",
        ",".join(vf_parts),
        "-an",
        "-c:v",
        "libx264",
        "-crf",
        "18",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        str(out_seg),
    ]
    err_log = out_seg.with_suffix(".ffmpeg.log")
    err_fp = err_log.open("wb")
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err_fp)
    assert proc.stdin is not None

    try:
        smoothed_energy = 0.0
        for f_idx in range(frames):
            t_sec = f_idx / fps
            raw_energy = viseme_energy(viseme_at_time(mouth_cues, t_sec))
            # Smooth attack/release so head-nods feel organic rather than jittery
            smoothed_energy = 0.45 * raw_energy + 0.55 * smoothed_energy

            mesh_quads = build_puppet_mesh_quads(
                width,
                height,
                speaker=speaker,
                t_sec=t_sec,
                speech_energy=smoothed_energy,
                emotion=emotion,
            )
            posed = painter.paint(base_img, *track[f_idx]) if painter is not None else base_img
            frame = posed.transform(
                (width, height),
                Image.Transform.MESH,
                mesh_quads,
                resample=Image.Resampling.BILINEAR,
            )
            _apply_scene_atmosphere(frame, width, height, scene, shot_id, t_sec)

            # Smooth cinema camera move (dolly push-in/pull-out or parallax pan)
            progress = t_sec / max(0.1, dur)
            ease = 0.5 - 0.5 * math.cos(math.pi * progress)
            move = str(cam.get("move") or "dolly_push_in")
            if move == "dolly_pull_out":
                z = float(cam["zoom"]) + 0.05 * (1.0 - ease)
            else:
                z = float(cam["zoom"]) + 0.05 * ease
            if face_px is not None:
                fx = face_px[0]
                fy = face_px[1] + height * 0.10 / z
            elif cam["mode"] == "closeup" and cam["focus"] in CHARACTER_ANCHORS:
                ax, ay = CHARACTER_ANCHORS[cam["focus"]]
                fx = width * (0.5 + (ax - 0.5) * 0.72)
                fy = height * (0.48 + (ay - 0.48) * 0.55)
            else:
                fx = width * 0.50
                fy = height * 0.49
            if move == "parallax_pan_right":
                fx += width * 0.025 * (ease - 0.5)
            elif move == "parallax_pan_left":
                fx -= width * 0.025 * (ease - 0.5)

            # Sub-pixel crop: integer crops made slow camera moves step and jitter.
            cw, ch = width / z, height / z
            x0 = max(0.0, min(width - cw, fx - cw / 2))
            y0 = max(0.0, min(height - ch, fy - ch / 2))
            if z > 1.0:
                frame = frame.transform(
                    (width, height),
                    Image.Transform.AFFINE,
                    (1 / z, 0.0, x0, 0.0, 1 / z, y0),
                    resample=Image.Resampling.BICUBIC,
                )

            if sub_img is not None:
                frame.alpha_composite(sub_img)

            proc.stdin.write(frame.convert("RGB").tobytes())

        proc.stdin.close()
        rc = proc.wait()
        err_fp.close()
        stderr = err_log.read_text(encoding="utf-8", errors="replace") if err_log.is_file() else ""
        err_log.unlink(missing_ok=True)
        if rc != 0:
            return False, f"ffmpeg_rig2d_rc_{rc}:{stderr[-250:]}"
        return True, "rig2d_keyframe_puppet_ok"
    except Exception as exc:
        try:
            proc.kill()
        except Exception:
            pass
        try:
            err_fp.close()
            err_log.unlink(missing_ok=True)
        except Exception:
            pass
        return False, f"rig2d_exception:{exc}"
