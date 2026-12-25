# Per-Channel Style Matrix — measured truth (2026-12-25)

Owner rule: **no channel has a fixed style by default.** CGI / 2.5D were
examples only — never mandates. Each channel's look is decided from its own
references (`docs/OWNER-MASTER-DIRECTION.md`, "Latest owner decisions
(2026-12-23)", and `docs/PER-CHANNEL-ORIGINAL-CRAFT-2026-12-23.md`), and any
previous fixed-style claim is re-verified against the actual engine code and
measured renders. This matrix records that re-verification.

## Channel styles (owner decisions) + measured engine truth

| Channel | Style (owner decision) | Engine in repo | Measured fps (proof source) |
|---|---|---|---|
| CH1 Unfortunately Human | Dark psychological memory piece; chiaroscuro metaphor visuals, binaural suspense bed | `scripts/ch1_video_assembler.py` | **24 fps** — code constant `fps = 24` (line 1582); 60 fps was a standards-doc claim, retired 2026-12-25 |
| CH2 Toonbaazi | Hand-drawn-feel 2D, bold ink, flat cel, gesture-first comedy-thriller (V4 painted keyframes + rig + neural clips) | `scripts/ch2_video_assembler.py` + `scripts/ch2_2d_rig_engine.py` | **24 fps** — `DEFAULT_FPS = 24`; EP01 V2 master ffprobe 24 fps, sha256 `d1afcd63…c58aa` (see `toonbaazi/output/tb-s01e01/evidence/v2-render-receipt-20261225.json`) |
| CH3 Starlit Beyond Orbit | Painted 2D environments + dimensional characters; indigo/cyan with warm accent | `scripts/ch3_asset_render_engine.py` | **24 fps production** — cinema path `CH3_CINEMA_FPS = 24` via `produce_daily_short`; existing pilot ffprobe 24 fps (540x960, 39.6s) and fresh pilot render proof 2026-12-25. Legacy `render_shots_video` default was 12 — aligned to 24 on 2026-12-25. **Native 60 fps path proven same day:** `produce_daily_short(..., fps=60)` pilot ffprobe-confirmed 60 fps with 1440 distinct frames; production default remains 24 |
| Instagram Memory Flix | 2.5D painterly flat-cel multiplane, never 3D-CGI (style example, not mandate) | `scripts/ig_2_5d_engine.py` | **24 fps** — `FPS = 24` code constant (line 27) |
| Facebook | Platform-native vertical cutdowns of CH2 renders (muted-autoplay first) | `scripts/facebook_asset_render_engine.py` | **No fps constant in code** — output fps = source clip fps (CH2 measured 24) |

Audio standard across channels: **-14 LUFS** integrated (measured on EP01 V2:
exactly -14.0 by strict QC). That claim is proven; the fps claims were not.

## Retired unverified claims (corrected 2026-12-25)

No code path in this repository renders 60 fps, invokes NVENC, or applies
RIFE interpolation. Verified by code read + grep, then corrected:

- `ch2_neural_animate.py` — RIFE was **presence-probed only** (`rife_installed`
  file check), never invoked. Docstring title corrected; honesty boundary added.
- `empire_supermax_gpu_team.py` — `h264_nvenc_60fps_*` profile labels with zero
  NVENC/ffmpeg execution. Profiles renamed `h264_gpu_render_*`; summary key
  `nvenc_60fps_wired_channels` → `gpu_profile_channels` (consumers in
  `empire_auto_advance_engine.py` / `empire_growth_self_repair_loop.py` and
  tests updated in the same commit).
- `toonbaazi/production/ch2-free-animation-stack.json` — RIFE row claimed
  "wired into ch2_free_gpu_studio.ipynb"; the notebook (5,211 bytes) contains
  no RIFE code. Row corrected to not-wired. Tier key renamed
  `tier_3_free_gpu_ai_lipsync_tts_and_60fps` → `tier_3_free_gpu_ai_lipsync_tts`.
- `config/empire-10x-theme-quality-standards.json` — every channel claimed
  fps 60 (CH2: cpu 30 / gpu 60). Replaced with `target_fps` (aspiration kept,
  labeled) + `measured_fps` from code constants above.
- `config/empire-universal-tier-bar-architecture.json`,
  `config/empire-zero-mistake-safety-architecture.json`,
  `docs/EMPIRE-DIRECTION.md`, `docs/EMPIRE-COMPLETE.md` — 60 FPS / RIFE 60fps
  tier-bar text relabeled **TARGET ONLY (unproven)** with measured 24 fps stated.
- `scripts/ch2_master_ingest.py` — docstring asserted an owner Drive master
  "(7m29s, 1920x1080, 60fps)". Measured 2026-12-25: the recorded file id
  returns Drive 404 and no `ep01-full` file exists by name search (only the
  90 MB `tb-s01e01-10x-60fps-sample.mp4` sample). Docstring now asserts only
  runtime-probed facts.
- `docs/AUDIT-ALL-SURFACES.md` — annotated: the recorded 627 MB full-60fps
  Drive file is not present on re-measurement.
- Crew-matrix agent names `ch1_parallax_60fps_editor` /
  `ch2_rife_60fps_interpolator` were already renamed 2026-12-25
  (`registration_audit_2026_12_25` in `config/empire-full-channel-crew-matrix.json`).

Already honest before this sweep (left untouched): `docs/EMPIRE-AUDIT-STATUS.md`
("Asli 60 fps Missing", interpolation not counted as real 60 fps) and
`docs/ONE-ROOF-TRUTH.md` (CFR/RIFE smoothness unknown; GPU studio never run).

## What claiming 60 fps would require

Per the repo's own honesty standard (`docs/EMPIRE-AUDIT-STATUS.md`): a
frame-by-frame measured pilot — ffprobe fps on a real output file produced by
the claimed path — before any 60 fps / RIFE / NVENC wording may return.
Targets may stay in standards documents only when labeled `target_*`. This standard was met for the CH3 cinema path on 2026-12-25 (native 60 fps render, distinct frames); every other lane still requires its own pilot before any 60 fps claim.

## Proof index

- EP01 V2 measured 24 fps: `toonbaazi/output/tb-s01e01/evidence/v2-render-receipt-20261225.json`
- Strict QC (24 fps renders pass): `toonbaazi/output/tb-s01e01/evidence/render-technical-qc-strict-v2-20261225.json`
- Drive measurements 2026-12-25: name search `60fps` → sample + 2 slot clips only; `ep01-full` → 0 files; recorded master id → 404
- Code constants: `scripts/ch1_video_assembler.py:1582`, `scripts/ch2_video_assembler.py` (`DEFAULT_FPS`), `scripts/ch3_asset_render_engine.py` (`CH3_CINEMA_FPS=24`, `DEFAULT_FPS=24`), `scripts/ig_2_5d_engine.py:27`
- CH3 fps pilot proof 2026-12-25: `ch3/production/evidence/ch3-fps-pilot-proof-20261225.json`
- CH3 native 60 fps pilot proof 2026-12-25: `ch3/production/evidence/ch3-60fps-pilot-proof-20261225.json` (ffprobe 60 fps, 1440 frames, consecutive-frame distinctness measured)
