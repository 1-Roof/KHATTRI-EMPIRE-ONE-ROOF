# QUALITY MANDATE — ENFORCEMENT AUDIT (owner-corrected, 2026-12-20)
v1 harness "9/9" = mechanical spot-checks ONLY — **NOT Empire-wide enforcement, NOT creative quality proof**. Yeh audit v1 ke 7 flaws, v2 fixes, actual enforcement map, deployment aur remaining gaps ALAG-ALAG report karta hai.

## 1. v1 FLAWS (owner findings — SAB SAHI) → v2 STATE
| v1 test | v1 flaw | v2 fix | abhi bhi jo PROVE NAHI hota |
|---|---|---|---|
| T9 | doc-words search | REAL gate invocation (owner_publish_lock.evaluate in 7 publish scripts) + live lane run (sab 5 lanes = REFUSE) + originality-gate fail-closed output | undiscovered fallback scripts ka complete coverage = residual gap |
| T3 | drift_detected=True hardcoded | REAL detector: beard-anchor luminance-band; simulated replacement (+55) = FLAGGED, render-noise (+2) = NOT flagged | semantic face likeness (human recognition) |
| T6 | words counting | STRUCTURAL: 5 distinct SCOPE fields + evidence fields verified in scaffold | **TRUE independence (ek agent = 5 personas) = UNVERIFIED** (separate reviewers chahiye) |
| T4 | sampled frames | **FULL-duration (672 frames) fill-ratio detector + realistic case suite**: loop-fill(8/48)→REJECT ✓, natural-holds→PASS ✓, repeated-action+progression→PASS ✓, on-twos-legit→PASS ✓; tolerance bug bhi pakda (1.2→0.3; smooth-drift collapse = false positive) | holds/repeats ki story-appropriateness (subjective R4) |
| T8 | activity/peak only | envelope + **onset↔shot-cut correlation** (0.23 = measured) + suitability-record-required gate | **actual listening + emotional match = CAPABILITY-GAP (UNVERIFIED)** |
| T2 | regex examples | mechanical pre-filter + **9-question subjective checklist RECORD mandatory** (publish-block without it) | genuine sound/feel judgment (subjective) |
| T5 | example fields | REAL evidence artifacts: sha256-of-synth-code + sha256-of-audio-file + platform/use/licence per asset (state/rights-evidence/) | legal adequacy vs third-party similarity (human/legal review) |

## 2. ACTUAL ENFORCEMENT MAP (production/review/publish paths me kya REALLY laga hai)
- **PUBLISH PATH**: `owner_publish_lock.evaluate(lane)` invoked in ch1_telegram/ch1_youtube/ch2_youtube/ch3_youtube/facebook_graph/instagram_graph/publish_gate_drift_audit (7 scripts). Live run: ch1/ch2/ch3/facebook/instagram = ALL REFUSE (locked). ✅ REAL
- **ORIGINALITY GATE**: `originality_review_gate.py` fail-closed JSON (publish_authorized=false default). ✅ REAL
- **AUTO-UNLIST**: ghatiya_auto_unlist_agent = real-media review + quorum + UNVERIFIED-never-touch + receipts. ✅ REAL
- **LOOP BAN**: fill-ratio detector (v2, case-verified) in quality harness + REVIEW R5 scope + publish decision gate. ✅ MECHANICAL
- **RIGHTS**: evidence artifacts required (sha256-bound). ✅ MECHANICAL (legal dimension UNVERIFIED)
- **5 ROUNDS**: scaffold structure enforced; execution = render-complete ke baad (v2.1 pending). 🔶 STRUCTURAL (independence UNVERIFIED)
- **FULL AV REVIEW**: agent-mediated frame-grids + audio analysis; human-style watch/listen = NOT AVAILABLE. ⛔ CAPABILITY-GAP (fail-closed: publish gate isko UNVERIFIED maankar HOLD karega)

## 3. TESTS (realistic pass/fail cases — mandate demand)
1. banned loop-fill (8-drawing set fill 48 frames) → **REJECT** ✓
2. natural short holds (3-on-1-off) → **PASS** ✓
3. suitable repeated action + progression → **PASS** ✓
4. legit on-twos → **PASS** ✓
5. real reel (672 frames) → ratio 0.817 unique=549 → **PASS** (genuine per-frame animation) ✓
6. simulated character replacement → **FLAGGED** ✓ / render noise → not flagged ✓
7. missing rights evidence → **UNVERIFIED** ✓ / sha256-matched artifacts → verified ✓
8. weak title → pre-filter flag ✓ / strong title → pass ✓ (subjective record mandatory)
Evidence: `state/quality-mandate-evidence.json` (capability + cannot_prove fields per test).

## 4. DEPLOYMENT
- Harness v2 = `scripts/quality_mandate_check.py` (committed+pushed). Evidence JSON refreshed. Entry-doc registered. Real gates untouched (existing safeguards PRESERVED). Selected assets/publishing locks unchanged.

## 5. REMAINING GAPS (honest, fail-closed)
- ⛔ CAPABILITY: human-style full AV watch+listen = unavailable → affected reviews UNVERIFIED; publish gate must HOLD on this (already does — all lanes locked).
- ⛔ INDEPENDENCE: single-agent 5-rounds = structure only; true independent reviewers unavailable → rounds = UNVERIFIED on independence dimension (label carried in review doc).
- 🔶 LEGAL: third-party similarity review of "owner-original" claims = human/legal needed.
- 🔶 COVERAGE: undiscovered fallback scripts possible; audit = best-effort scan (7 invokers found).
- 🔶 SYNC (0.23 onset-shot correlation) = low-measured; emotional-sync judgment = subjective R3.

## 6. CORRECTION (2026-12-20, same-day) — T9 v2 evidence THA MISLEADING
v2 T9 ne `.get("publish_allowed", .get("allowed", .get("locked")))` fallback se galat padha (None→False→"ALL REFUSE" claim). **REAL schema = `authorized`+`state`.** Actual lane states: **ch1=OWNER_AUTHORIZED, ch3=OWNER_AUTHORIZED, instagram=OWNER_AUTHORIZED** (owner blanket GO 2026-12-14 "all go but ghatiya na ho kuch bhi" + IG explicit GO 2026-12-18), ch2=LANE_NOT_AUTHORIZED (no publisher wired), facebook=LANE_NOT_AUTHORIZED (no Page binding). Lock file `config/owner-publish-lock.json` truth: "This file is a lock, not an authorization... failing check re-holds the lane." **Authorized lane ≠ quality exempt**: gates/quota/fail-closed checks + mandate quality bar ("ghatiya na ho") still govern EVERY publish. T9 v3 (real schema) deployed. Lesson: evidence-generating code ki apni reading bhi verify karo (dogfooding fail).
