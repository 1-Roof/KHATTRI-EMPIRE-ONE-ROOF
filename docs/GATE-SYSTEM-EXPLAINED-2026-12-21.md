# GATE SYSTEM — Pura Sach (2026-12-21, owner spec ke mutabik)

Owner: "har choti se choti cheez ke liye gate, numbers ke saath asli real, har gate ke baad
dusra, tiers — ultimate tier se pass = itna test/audit ke baad galti ho hi nahi sakti;
per-channel alag gates; quality/premium/luxury gates ghatiya nahi; empire safety + kaam auto pe."

## 1. SHABDAVALI (terminology, simple)
| Shabd | Matlab |
|---|---|
| **Gate** | Ek checkpoint — kaam aage tabhi badhta jab yeh PASS (fail = rok + fix + retest). |
| **Bar** | Gate ka minimum level ("kitna achha hona chahiye") — jaise audio bar = −14 LUFS. Ek hi cheez hai, alag system nahi. |
| **Tier** | Gates ka level: T1 Technical → T2 Quality → T3 Premium → T4 Ultimate. Har tier ke baad agla. |
| **Number/Score** | REAL measurement (87/100, −14.2 LUFS, 1080×1920, 24fps) — label ("PASS") kabhi score nahi. |

## 2. START → END FLOW (kaun, kya, kab — auto me)
```
TRIGGER (schedule/owner)
  → S1 SOURCE        feed/topic + rights check (source real hai? allowed hai?)
  → S2 DRAFT/SCRIPT  story + language gate (CH1/CH3 EN, CH2 Hinglish, IG per-story, FB Hinglish)
  → GATE-1 (numbers: language match %, topic-scope pass, rights-ledger row, source-sha evidence)
  → S3 VOICE/AUDIO   TTS/voice + GATE-2 (numbers: LUFS −14±1, intelligibility, voice-id hash match)
  → S4 VISUAL/RENDER animation + GATE-3 (numbers: resolution ≥1080×1920, fps, duration window,
                    frame-integrity, loop-detection BAN checks, canon-continuity)
  → S5 CREATIVE REVIEW  GATE-4 = full AV review (story/acting/feel — judgment, EVIDENCE ke saath)
                    + 5 independent rounds (final content par)
  → GATE-5 PREMIUM/LUXURY  scorecard (real subscores + evidence pointers)
  → S6 PUBLISH LOCK  GATE-6 (owner lock/vars; rights-clear; platform policy; receipt plan)
  → S7 PLATFORM      publish/unlist → GATE-7 read-back (platform se wahi dikha jo hona chahiya)
  → RECEIPTS (state/) + AGAR post-publish ghatiya → auto-unlist lane (quorum: AV-poor route)
```
Har gate ke BAAD agla gate = sequential. Koi gate skip = fail-closed (no silent skip).

## 3. EXISTING GATES (≈80 scripts) — kahan lagte hain
| Stage | Gates (examples) | Numbers real? |
|---|---|---|
| S1 Source/Rights | rights_clearance_gate, rights_intake_board, ch3_fact_check_gate, archive_provenance_gate | ✅ REAL (sha, ledger rows, source URLs) |
| S2 Script/Lang | ch3_live_feed `_ai_topic_title`/theme gate, quality_mandate_check, strict_line_progression_gate | ✅ REAL (regex/regex+rules) — ⚠️ feel = S5 ka kaam, yahan ka regex "feel" NAHI |
| S3 Audio | audio_intelligibility_gate, voice_system_gate, voice_audition_registry_gate | ✅ REAL (LUFS, hash) |
| S4 Visual | animatic_qc_review_gate, canon_continuity_gate, mobile_ui_safe_zone, dense_review_grids | ✅ REAL (pixels/dims) + ⚠️ kuch sampled = S5 me full review zaroori |
| S5 Creative | ch2_review_board, ch3_independent_review_handoff, originality_review_gate, published_content_review | ✅ JUDGMENT + EVIDENCE (labels nahi) |
| S6 Lock | ch1/ch2/ch3_publish_authority_gate, owner_intervention_gate, autonomy_control_gate | ✅ REAL (lock states) |
| S7 Platform | publish_gate_drift_audit, ch1_telegram_publish_gate, unlist quorum | ✅ REAL (API read-back) |
| Premium | empire_premium_grade_gate, empire_10x_quality_audit | ✅ scorecard — **honest note: isko hi asli banana hai (neeche §5)** |

**NAKLI-GREEN ke purane paap (honest list, pehle pakde gaye):** regex ko "feel check" bolna,
hardcoded flag ko "detection" bolna, counting ko "review" bolna, sampled ko "full video" bolna,
fields ko "licence" bolna. Yeh sab **banned** hain — koi bhi gate aisa kare toh woh GATE fail.

## 4. PER-CHANNEL CHAINS (alag-alag, unke hisaab se)
| Gate | CH1 Unfortunatly Human | CH2 Toonbaazi | CH3 Starlit Beyond Star | IG Memory Flix | FB Toonbazi (separate!) |
|---|---|---|---|---|---|
| Language | Pure English | Hinglish | Pure English | per-story EN/HI/Hinglish | Hinglish (CH2 direction) |
| Subject | dark-psych, human nature | comedy/family | space + sci-fi facts (NASA = source only) | emotional one-off stories | CH2-style, apni planning |
| Voice | approved EN voice | hash-bound takes (763d1310) | CH3 host identity | per-story voice | apna platform voice |
| Duration bar | 30–60s short / 5–10m | 30–60s / 7–8m | 45–90s | 15–30s | 30–60s / 5–10m |
| Publish lock | owner receipt gate | gated release workflow | CH3_PUBLISH_AUTHORIZED + owner_lock | IG_PUBLISH_AUTHORIZED | FB policy + lock |
| Unlist | auto lane (views ≠ bachav) | auto lane | auto lane | REPORT_ONLY | REPORT_ONLY |

## 5. TIER LADDER (asli meaning of "ultimate")
- **T1 TECHNICAL** — file sahi hai (dims, fps, LUFS, duration, sha, language). Numbers = 100/100 objective.
- **T2 QUALITY** — craft bars (story beats present, pacing window, no-ban violations: loop-fill/
  slideshow/zoom-pan/Wikimedia/photos-substitute/toon-bells = AUTO FAIL).
- **T3 PREMIUM** — scorecard: story, acting, visuals, audio, rights, audience-fit — har subscore
  REAL scale + evidence pointer (kaunsa frame/second). Insaani/agent judgment = documented.
- **T4 ULTIMATE** — T1+T2+T3 ALL green + initial full AV review + **5 independent evidence rounds**
  + platform read-back + receipts. "Galti ho hi nahi sakti" ka imaandari matlab: **is point par
  har check ka proof hai** — koi ek bhi check bina-evidence "pass" = T4 TOOTA, publish nahi.
  (Zero-defect kabhi vaada nahi — vaada hai: bina proof ke pass NAHI milega.)

## 6. KYA ABHI THEEK KARNA HAI (honest gaps → kaam)
1. **Premium scorecard ko real banana** (empire_premium_grade_gate me subscores + evidence
   pointers + per-channel bars from `config/gate-registry.json`) — IN PROGRESS.
2. **Per-channel language gates** as % measurements (not eyeballs) — registry se wired.
3. **Sequential enforcement**: pipeline me gate-order FIXED (S1→S7), skip = fail-closed — mostly
   already, audit `publish_gate_drift_audit` se verify hota hai.
4. **Fake-green sweep** (T2–T9 class) recurring audit — `empire_coverage_verifier` + hygiene.
5. Har gate ka number **receipts me** (state/) — audit trail.

Registry (machine-readable): `config/gate-registry.json`.
