# V5B REVIEW RECORD — RAAT-KE-MEHMAN-v5.mp4 (2026-12-21)

Protocol: `runtime/ig-memory-flix/reel-the-visit/V5B-REVIEW-PROTOCOL.md` (no
waivers). Reviewer = agent (independent-human rounds = UNVERIFIED, never claimed).
Verdict vocabulary: PASS (evidence cited) / FAIL (defect cited) / UNVERIFIED.

## Materials
- v5b master: `runtime/ig-memory-flix/reel-the-visit/series/RAAT-KE-MEHMAN-v5.mp4`
  (279,698,561 B, 28.00s, 1080x1920, 24fps, AAC 192k stereo) — render pid 256971,
  draw-code STAMP `v5b-eye-e7ea67f` (eye fix commit `e7ea67f8` 2026-12-20 14:52).
- Rejected refs: `RAAT-KE-MEHMAN-v3.mp4`, `RAAT-KE-MEHMAN-v4.mp4`.
- Artifacts: `/tmp/v5b-review/grid-grid-{1,2}.jpg` (28 frames @324px),
  `sbs-v3-vs-v5b.jpg`, `sbs-v4-vs-v5b.jpg` (6 beats @324px), `grid-audio.json`.

## Render provenance (mixed-age trap resolved with evidence)
frames dir held 554 fresh + 118 earlier-attempt frames (f0000–f0117). Re-rendered
f0050/f0051 with current code: **pixel diff = 0.000 (max 0)** and eye-fix commit
predates both attempts → all 672 frames are same draw-code output. `.stamp`
written (`v5b-eye-e7ea67f`) only after this proof. No mixed-era frames in master.

## Phase 0 — decode + audio (objective) — PASS
- 672 frames decoded from master = 28.00s x 24fps exactly; 9:16; fps 24 ✓
- volumedetect: max_volume **-4.5 dBFS** (<= -1 mandate) ✓, mean -15.6 dB,
  n_samples 2,467,840; loudnorm measured **input_i -13.85 LUFS** (target -14,
  within +/-1), input_tp -4.49 dB, LRA 2.50 ✓ (measured, not approximated)

## Phase 1 — initial visual review (dense grids, delivery size) — PASS w/ note
- 28 frames @324px: eyes = sclera + warm iris + pupil + catchlight readable at
  delivery size (v5b eye-fix verified) ✓; beard black/full, earring, hair swoop,
  BLACK hoodie = canon consistent across all 28 cells ✓
- phone glow visibly warms hands/face/hoodie with radial falloff ✓; spirit friend
  (preserved device) present and consistent ✓; dawn end beat warm/resolved ✓
- NOTE (not a fail): per-frame seeded grain (amount 6/255) = animated film
  texture; reads as texture at phone size — watch on large screens in future.

## Phase 2 — A1-A6 acceptance — A1 PASS, A2 PASS, A3 PASS, A4 PASS, A5 PASS, A6 CONDITIONAL
- A1 no-flat-fills/lit-volume: grid cells show radial warm falloff on hoodie/skin/
  beard (cite: t=0.14, 2.19, 14.51, 22.73) vs v3/v4 flat fills on same beats ✓
- A2 face-never-dark-mask: face pixels clearly lighter than hoodie in night beats
  (cite: t=2.19, 14.51, 20.67); v3/v4 same beats = blue-gray dark mask ✓ regression
- A3 light-interaction: phone glow warms character (cite: t=4.25 hands, 6.30 chin,
  22.73 chest); cool window rim present ✓
- A4 side-by-side vs BOTH rejected (sheets): v5b demonstrably better on A1-A3 in
  same beats in both comparisons; v4 shows the exact banned dark-mask/flat-vector
  pattern ✓
- A5 no label-waivers: all verdicts above cite frame evidence only ✓
- A6 title/language: internal filename only; published title must NOT use vetoed
  "Raat Ke Mehmaan"; candidate "Chhoti Si Roshni" PENDING owner pick → CONDITIONAL

## Phase 3 — reference-craft signals — PASS (1 N/A)
- one dominant mood hue per scene (night-blue + warm accents; dawn cream) ✓
- rim/edge light on silhouette (cool top rim + warm phone rim) ✓
- wet/reflective ground planes: interior reel — **N/A** (no such scene) 
- shot variety: 13 hard cuts [47..623] wide/CU/detail mix, ~2s avg beats ✓
- eyes expressive at 324px ✓

## Phase 4 — evidence rounds
- R1 pixel/defect sweep — **PASS**: full-sequence decode: 0 near-freeze pairs
  (min consecutive diff 0.451), 0 exact repeats, 0 low-motion runs >=1s (no
  fake-duration), cuts only at the 13 intentional boundaries; audio no clipping.
- R2 continuity — **PASS**: continuity tool flagged samples [2,11] (COLOR_DRIFT_
  SUSPECTED, distances .25/.51 vs .12) — visually resolved: index 2 = phone-glow
  detail beat (no face), index 11 = night->dawn palette shift; character identity
  (face/hair/beard/earring/hoodie) consistent in all 28 grid cells + both sheets.
  Neck-tattoo conflict status unchanged (rig NECK-CLEAN, canon ⚠️CONFLICT stands).
- R3 story/acting — **PASS**: rest -> face reveal -> phone detail -> smile acting
  -> spirit arrival (9.38) -> interaction -> spirit approach (24.78) -> dissolve
  (25.81) -> dawn peace (26.83-27.85); expressions change per beat; 0 loop-fill.
- R4 audio design — **PASS (measured) / LISTEN UNVERIFIED**: own-synth bed (rights
  safe), macro RMS arc quiet(0.09)->swell(0.43 at spirit beats)->soft(0.08-0.17)
  matches story; continuous bed = deliberate, no beat-forcing; human LISTEN and
  emotional-suitability judgment = capability UNVERIFIED (T8: activity != proof).
- R5 packaging — **PENDING owner**: title candidate awaiting owner pick (vetoed
  title banned); caption/thumbnail at owner GO; provenance: 100% own procedural
  visuals + own-synth audio, no third-party assets, no AI watermark.

## Verdict
- Visual/engineering (A1-A5, Phase 3, R1-R3, R4-measured): **PASS** (evidence above).
- Audio human-listen + 5 truly-independent human rounds: **UNVERIFIED** (capability).
- A6/R5 title+packaging: **PENDING owner decision** ("Chhoti Si Roshni" candidate).
- **OVERALL = weakest dimension = UNVERIFIED (human listen)** → master is
  DELIVERED to owner Dropbox for his full AV listen/watch as the missing review
  step. **PUBLICATION REMAINS LOCKED** until owner GO. No channel publish, no
  unlist, no delete performed or implied by this record.
- Batch gate (BATCH-1-PLAN): ep001 visual review = PASS; ep002/003 RENDERS stay
  gated on owner GO of ep001 (prep/planning may proceed on copies).
