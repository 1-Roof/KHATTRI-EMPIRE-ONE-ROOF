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
