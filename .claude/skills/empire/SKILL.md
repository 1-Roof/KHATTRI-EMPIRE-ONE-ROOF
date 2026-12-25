---
name: empire
description: Master /empire command & protocol runbook. Retrieves full 15-pillar direction, verifies 322 target roles & 4-level hierarchy, checks live cloud status (Drive, Dropbox, HF, GitHub Actions), audits channel gates (CH1, CH2, CH3, IG, FB, Trading), and executes pending work safely without guessing.
---

# /empire — Master Protocol Runbook

## Protocol Steps
When the Owner types `/empire`:
0. **Read the Master Brain:** Run `python3 -B scripts/brain_chain_proof.py --master`, then `--detective --live`; fix any FAIL first.
1. **Retrieve Direction:** Read `docs/EMPIRE-DIRECTION.md` and verify all 15 master pillars via `scripts/empire_direction_validator.py`.
2. **Retrieve Architecture:** Verify 4-level hierarchy (Owner -> One Roof -> Orchestrators -> Specialists) and 322 target roles breakdown in `config/empire-322-agent-target-architecture.json`.
3. **Audit Multi-Platform Status:** Check live token lifecycle (`state/token-lifecycle-status.json`), GitHub Actions runs (`gh run list`), connected clouds (Google Drive, Dropbox, HF), and One Roof lane gates (`scripts/one_roof_lane_status.py`).
   Added tools: `config/empire-tools.json` says which one fits; design work first runs `python3 scripts/empire_tools.py --skills`. Use only what `state/empire-tools-proof.json` lists under `working`.
4. **Enforce Universal Bans:**
   - Wikimedia banned across ALL 5 content platforms (CH1, CH2, CH3, IG, FB) — both primary and fallback.
   - Ken Burns / zoom-pan / slideshow banned across all visual channels.
   - Zero guessing on Instagram identity (awaiting explicit owner direction; Veloce Desk / luxury guesses cancelled).
   - Real-money trading orders strictly locked (requires separate explicit owner GO).
5. **Verify Directives:**
   - CH1: Anime style allowed (MEMORIA chiaroscuro prompt locked).
   - CH2: 5:30 minute (315-345s) long-form animation (Toonbaazi S01E01).
   - Growth: Auto-unlist poor performers / underperformers.
   - Quality: 100/100 PREMIUM_100 grade gate on all content.
6. **Execute & Report:** Identify genuinely necessary missing tasks, safely handle within authorized scope, verify with tests, and provide a transparent, factual update.

## ECC-learned techniques (adapted, Empire's own wording)
Source checked 2026-12-25: `affaan-m/ECC` (MIT) — 329 skills / 72 agents / 99 commands
(verify anytime with `python3 -B scripts/empire_tools.py --prove ecc`). Empire learned
from this public catalogue and wired the useful techniques into this existing skill and
existing systems; no parallel duplicate system and no wholesale catalogue copy.

- **Eval before claims (ECC eval-harness / agent-self-evaluation pattern):** every agent
  Done claim needs a measurable eval behind it — a gate verdict, a workflow run id, or a
  measured file fact. No eval, no Done.
- **Introspection before fixes (ECC agent-introspection-debugging pattern):** when a gate
  fails, classify the root cause first (missing evidence / drift / environment / real
  blocker) and only then fix. Never weaken a gate to make it green.
- **Iterative retrieval over memory (ECC iterative-retrieval pattern):** the Master Brain
  state files (`state/`, `config/empire-gate-sweep.json`, audit status) are the memory.
  Re-read fresh state every run; never trust a remembered percentage.
- **Continuous loop with a brake (ECC continuous-agent-loop pattern):** the 24/7 dispatch
  cycle keeps working only while gates pass and evidence is fresh; publish stays locked
  until the owner GO conditions (100% setup + live 24/7 proof) are met.
