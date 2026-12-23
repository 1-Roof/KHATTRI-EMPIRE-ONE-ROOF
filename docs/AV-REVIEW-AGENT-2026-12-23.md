# Real A/V review agent — 2026-12-23

Owner order: *"Phir A/V agent asal mein banao, dekh-sun check ke liye. Publish band rakho, saboot do."*

Status: **BUILT + REAL END-TO-END TESTED ON AN ACTUAL DECODED AV FILE**. Publish stays locked.

## What is actually real (mechanism, not a label)

- `scripts/av_review_agent.py` uses a **real ffmpeg decoder** (`imageio-ffmpeg` 0.8.2 → ffmpeg 9.0.2, installed from PyPI free tier) and reuses `scripts/av_full_video_review_gate.py` (`measure`, `machine_failures`, `VIEWS`, `LANES`) — no parallel fake gate.
- **Full decode**: `measure()` decodes the entire video+audio stream with `freezedetect`, `blackdetect`, `silencedetect`, `ebur128`; dimensions, fps, duration, LUFS, true peak, frozen/black/silent spans come from the real stream.
- **Dekh (see)**: single full-decode pass extracts evenly spaced frames across FULL duration (default 56, 324px+ cells) into 4-column timestamped JPEG contact sheets — genuinely viewable by the agent/reviewer. Frame-to-frame mean RGB delta flags visual state cuts with timestamps.
- **Sun (hear-check)**: decodes the ENTIRE audio track to 8 kHz mono PCM, computes active audio spans, peak dBFS and silence gaps, and renders a viewable full-length **waveform + spectrogram** PNG.
- **Fail-closed binding**: `evidence.json` binds sheets, spectrogram and all measurements to the exact file SHA-256, plus emits a 5-view review template (`picture`, `sound`, `story`, `reference_match`, `outsider`) that `av_full_video_review_gate.review_failures()` rejects (5/5 pending) until real written findings exist. Missing ffmpeg, failed decode, <324px cells or <28 frames = non-zero exit.

## Free setup (no card, no paid service)

```sh
python3 -m pip install --target /tmp/av_agent_deps imageio-ffmpeg Pillow numpy
PYTHONPATH=/tmp/av_agent_deps python3 scripts/av_review_agent.py VIDEO.mp4 --lane ch3 --out runtime/av-review/NAME
```

## Saboot: end-to-end self-test on a real generated AV probe

- Probe: `runtime/av-agent-probe/av-agent-self-test.mp4` (12.0s, 1080x1920@24fps, AAC, SHA-256 `aa74b654e52a07c54a6039909c02837a8e3c67124f775558d7ccf0ceebdd0773`). Synthetic QA probe only — **not** a channel deliverable and never published.
- `machine_failures: []` (lane `facebook`): `-14.1 LUFS`, true peak `-9.8 dBFS`, no frozen/black spans, silent gaps only `3.5–4.0s` and `7.5–8.0s` (within 1.5s limit).
- **Actually viewed** 4 dense sheets (56 frames, 324x576 cells) + full audio spectrogram:
  - `0.00–5.79s`: deep indigo field, amber square moves steadily left→right;
  - `6.00s`: hard state cut to warm brown field + cyan square moving right→left (detected delta `31.26` at `6.0s`);
  - audio shows three distinct tone blocks `0.0–3.5s`, `4.0–7.5s`, `8.0–11.5s` with two short gaps, consistent with measured silence spans.
- Full record: `state/av-agent-self-test-20261223.json` + `runtime/av-agent-probe/review/evidence.json`.

## Honest boundary (does NOT overclaim)

Contact sheets and spectrograms are real decoded evidence, **NOT** continuous 24fps watching or human listening. Per `docs/AGENT-QUALITY-MANDATE.md`, `human_full_av_listen_required: true` and review status remains `UNVERIFIED_PENDING_HUMAN_AV` until a human actually watches/listens to the full file and all five independent views carry written findings. The agent never emits a PASS and never publishes.

## No publish

`state/one-roof-live.json` `publish_authorized: false`, `config/toonbaazi-channel-lock.json` `external_publish_authorized: false`; no upload/publish tool called.
