# PLATFORM PLAN MAPPING — bars · tiers · references (mandatory, One Roof)

**Canonical data:** `config/platform-plan-mapping.json` (`PLATFORM_PLAN_MAPPING_V1`) ·
**Source of truth:** `docs/EMPIRE-DIRECTION.md` (2026-12-17 MASTER SPEC) ·
**Enforced by:** `tests/test_platform_plan_mapping.py` (mandatory fields, Zero Guessing, real evidence paths)

Every platform's PLAN is mapped to its BARS, TIERS and REFERENCES exactly as the
owner's direction states them. Nothing on this page is invented. Technique names
appear only where the direction names them as verified.

## Universal (har platform)

| Element | Value |
|---|---|
| Tier bar | **PREMIUM_100** — 100-point rubric, fail-closed on any defect |
| Tier ladder | Master Luxury Tier → God Tier/L5 → Ultimate Extreme God-Tier → Tier 1 Sovereign Platinum |
| Output checklist | 8-point per platform (5-lane wiring) |
| Universal bans | Wikimedia (all 5 platforms incl. fallback/backup/source) · slideshow · zoom-pan/Ken Burns · photos as animation · AI mention/watermark · exact reference copying |
| Reference rule | Feel/quality study only; protected material copy nahi. Trading par video rules nahi. |

## Per-platform mapping

| Platform | Plan (kaam → gate) | Bar | Tiers | References | Status → Pending |
|---|---|---|---|---|---|
| **CH1 — Unfortunately Human** | English dark-psych storytelling (USA) → facts→animation→review→rights→publish | Original high-end animation, deep voice, nuanced claims | Master Luxury · God Tier L5 · PREMIUM_100 | **MEMORIA** (cinematic look, lighting, motion, feel) | L5 infra + chiaroscuro locked + CI autopilot → full-duration cinematic motion everywhere (frozen-stretch gate now enforces ≥2s freezes = fail) |
| **CH2 — Toonbaazi** | Original 7–8 min animated episodes → duration→acting→review→rights→publish | Premium smooth 2.5D, expressive acting/expressions/timing | Master Luxury · Hard Toonz bar · PREMIUM_100 | **HARD TOONZ + NOT YOUR TYPE** | 449.04s master + cast locked + review 8/15 (technical QC closed) → 7 owner/creative checks + viseme/eye-blink alignment |
| **CH3 — Deeptrace** | Real space/NASA + human journeys (USA) → facts→animation→review→rights→publish | Original cinematic anime-inspired space animation + motivational storytelling | Master Luxury · PREMIUM_100 | **SPACE BETWEEN STARS** + **NASA facts layer** | APOD ingestion + visual engine live → depth/mote consistency + fact-check evidence binding |
| **Instagram** | Distinct premium content → identity→review→rights→publish | Identity only from owner's explicit concept | Master Luxury (on receipt) · PREMIUM_100 | **OWNER_LOCKED_ZERO_GUESSING** (Veloce cancelled; guessed brands dropped) | STANDBY locked → awaiting owner's explicit concept/niche |
| **Facebook** | Distinct FB-suitable premium content → identity→review→rights→publish | Distinct identity; CH2 adapt allowed, blind copy nahi | Master Luxury · PREMIUM_100 | Existing records se verify | Crosspost engine 80/100, gated on CH2 EP01 receipt → 4:5/16:9 packaging + burned subtitles + Meta rights |
| **Trading** | Research/monitoring/risk/paper ledger → paper-lock→risk→monitor→verified reporting | Honest simulated reporting; no real-money without owner GO | Canon L0 locked | Owner trading restrictions (unchanged) | Canon L0 locked, 0 real trades → paper journal/backtest/risk-sim **SHIPPED** read-only (owner-authorized exact name-fence exceptions; real-money still needs owner GO) |
| **One Roof** | Coordinate everything → connections/scheduled work/recovery/reporting verify | Measured autonomy without laptop; free-only | Autonomy measured | "zero manual, sab ek jagah One Roof" | 12/12 workflows green → bridge remaining manual handoffs to 100% measured |
| **Engineer** | Investigate→fix→test→diff/secret→independent review→safe deploy→live verify | No holds bypass / overwrite / unverified cleanup | Scoped PR validation | "enforce not mapping and plan" | Scoped lane + public-surface gate live → render-quality focus |

## Enforcement (machine-checked, zero manual)

- `tests/test_platform_plan_mapping.py` — every platform has non-empty plan/bars/tiers/**references**; Instagram carries `OWNER_LOCKED_ZERO_GUESSING` and **no invented reference**; every evidence path exists; every reference name appears in the master spec.
- `scripts/empire_premium_grade_gate.py` — PREMIUM_100 rubric, fail-closed.
- `scripts/final_output_checklist.py` + `scripts/visible_text_ai_ban.py` — 5-lane output gates.
- `scripts/public_surface_scan.py` — public-repo leak gate (see `docs/PUBLIC-REPO-SECURITY-POSTURE.md`).
