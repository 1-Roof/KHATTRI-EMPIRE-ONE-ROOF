# REJECTION ROOT-CAUSE (2026-12-20) — v3 AND v4 rejected. Owner: v4 WORSE than v3, repeats mistakes.
(Applies Empire-wide: the system reported "improvement" while the owner saw regression = fake-improvement pattern.)

## WHAT THE OWNER REJECTED (evidence: my own dense grids /tmp/fullav-*, /tmp/v4-full-* + owner verdict)
1. **FLAT-VECTOR CONSTRUCTION** = the core mistake, present in v3 AND v4. Flat filled ellipses/polygons on dark canvas = "Basic Toon Bells TV" adjacency. v4's fingers/phone-UI/beard-streaks = COSMETIC changes on the same weak base = the banned "weak result with cosmetic changes" pattern. ROOT CAUSE: renderer draws FORMS WITHOUT VOLUME/LIGHT INTERACTION — shapes look like stickers, not painted light.
2. **FACE = DARK MASK** in both: features float on a dark blob; no skin lighting structure, uncanny eyes (v3) / still-flat (v4).
3. **NO LIGHT INTERACTION**: phone glow doesn't illuminate the character's face/hands/chest; window light doesn't rim the figure. Character = pasted on bg.
4. **REVIEW-PROCESS FAILURE (why mistakes returned)**: (a) single-agent self-review = confirmation bias; (b) "PASS-with-style-label" = a waiver that normalized the rejected dimension; (c) rejection reasons were never codified as MUST-FIX acceptance criteria before re-delivery; (d) no side-by-side regression comparison v3-vs-v4. LESSON: a review that labels the owner-rejected dimension instead of failing it = broken review.

## MUST-FIX ACCEPTANCE CRITERIA (v5+) — a delivery that fails ANY = REJECT, no labels allowed
A1. No flat-fill form without lighting gradient + soft edge (painterly construction, numpy-first).
A2. Face shows skin-light structure (warm/cool zones, form shadows, soft-edged features) — never a dark mask.
A3. Light interaction: glow sources illuminate nearby character parts (warm falloff on face/hands/chest); window = cool rim.
A4. Side-by-side improvement vs BOTH rejected versions on dimensions 1-3 (evidence grid) BEFORE delivery.
A5. Honest review ≠ PASS-with-label on owner-rejected dimensions. Missing capability = BLOCKED.
A6. Language appropriate per audience (no forced Hinglish).

## CROSS-SESSION LESSON-CARRYING (real test, not docs)
mistake-ledger entry (flat-construction-rejection) + sticky-note pointer + review template now requires citing these criteria IDs + regression grid. Test: review records without criteria-citations = harness T6 fail (added).

## 2026-12-21 — v3/v4 SIDE-BY-SIDE ROOT-CAUSE SHEET (regression item 1 evidence)

Tool: `scripts/side_by_side_compare.py` → `/tmp/rejected-vs-rejected.jpg` (5 same-beat samples
each @324px rows). Shared root causes CONFIRMED visually across BOTH rejected versions:

1. **Flat single-value forms** — hoodie = one dark shape; face = flat warm shape with painted-on
   features ("sticker on background" separation).
2. **Dark-mask face at night** — v3 especially: blue wash over skin in night beats (A2 ban);
   v4 marginally warmer but still flat.
3. **Painted-on white-oval eyes** — tiny pupils, staring/cross-eyed read at delivery size; the
   exact defect v5b's eye-anatomy fix addresses (`e7ea67f`).
4. **Identity drift between versions** — v3 side-beard thin/patchy vs canon FULL beard; v4 fuller.
5. Spirit friend + phone glow = the strongest elements in both (preserve).

v5b design targets map 1:1 to defects 1-3 (painted volume, skin-light face, anatomy eyes +
catchlight). A4 review will re-run this sheet with v5b first: `side_by_side_compare.py
RAAT-KE-MEHMAN-v5.mp4 RAAT-KE-MEHMAN-v4.mp4 RAAT-KE-MEHMAN-v3.mp4`.
