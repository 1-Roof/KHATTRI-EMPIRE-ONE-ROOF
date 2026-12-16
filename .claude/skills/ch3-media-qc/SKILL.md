---
name: ch3-media-qc
description: CHANNEL_MEDIA_QC_V1 distinctness semantics, the render harness, and plate-variety lessons. Use when touching CH3/CH2 visuals or diagnosing single_picture_video failures.
---

# Media QC distinctness (verified run 49728010631 fail → 49739433381 pass)

## The metric (never change thresholds — raise variety instead)
- `count_distinct_pictures` in `scripts/ch2_render_technical_qc.py:624`;
  `CHANNEL_MEDIA_QC_V1` at :1119; floor `min_distinct_pictures = 6`.
- Frames sampled `max(12, min(240, duration*4))`, skip first/last 5%;
  greyscale → resize 8×8 → mean-abs-diff/64; a frame is a NEW picture iff
  min-diff vs ALL known distinct frames **> 26.0**. Returns ok=None on
  measurement failure (never silent-pass).
- QC reads the RENDERED video (ken-burns crop + `darken_top=0.42,
  darken_bottom=0.66`) — raw-plate variety that collapses after render is
  the classic shipped bug.

## Local harness (the exact contract)
```python
from scripts import ch3_asset_render_engine as eng
from scripts import empire_studio_assets as studio
plate = eng._ch3_anime_backdrop(1080, 1920, idx, edition)
fr = studio.render_ken_burns_frame(plate, width=1080, height=1920,
      progress=p, shot_index=idx, darken_top=0.42, darken_bottom=0.66)
sig = list(fr.convert("L").resize((8,8)).getdata())
# greedy cluster over cross-archetype frames; require >26 each
```
Measure across editions × progress ∈ {0.15, 0.5, 0.85}; production floor
observed = **30.5** (bar in test = ≥28).

## Plate lessons (do not rediscover)
- Per-vertex `rng.uniform` phase inside a sine comprehension = sawtooth
  noise; ONE phase per ridge.
- Dark-sphere+arc archetypes chain together → separate by luma/region;
  zoom-proof ambient glow keeps bottom-heavy frames lifted at every crop.
- Test keyframe pollution: `render_ch3_cinema_short(..., root=tmp,
  topic_id=...)` always — fake_batch saves identical keyframes to the shared
  `ch3/production/keyframes/` otherwise (cross-test failures).
- Anime channel = zero remote images (run 49733128218 shipped one photoreal
  frame from a flaky AI leg): `all_animated` skips the batch entirely.
- Both gates must pass: quality VIEW (owner bar: no sawteeth/caterpillars/
  soap-bubbles/off-topic) AND >26 rendered distinctness.
