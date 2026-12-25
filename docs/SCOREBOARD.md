# Scoreboard — one page, no black boxes

Generated: `2026-12-25T21:05:13+00:00`

## Three numbers, three different questions

| Number | Value | What it answers |
|---|---|---|
| 🏗️ Build health | **100%** | code, gates, tests theek hain? |
| 🎯 Mission | **58%** | business goal pura hua? |
| ⚡ Lane readiness — NOT LIVE (publish OFF) | **100.0%** | kitni lanes ke paas fresh evidence hai? **Kuch bhi live/published nahi hai — publishing OFF hai jab tak owner alag GO na de.** (free schedule, guarantee nahi) |

Numbers alag hain kyunki sawaal alag hain. Koi bhi number doosre ko replace nahi karta.


## One roof — lanes, honestly

Packaged: **6/6** · blocked by their own gate: **6**

| Lane | State | Blocker | Kaun clear karega |
|---|---|---|---|
| CH1 | `OWNER_PROTECTED_STATUS_ONLY` | publish receipts recorded for 35 takes; 19 seeded entries lack video receipts, owner publish GO pending | mixed |
| CH2 | `BLOCKED_OPERATIONAL` | 7 creative/owner checks pending (technical QC passed) | mixed |
| CH3 | `BLOCKED_OPERATIONAL` | live fetch verified; agent source review recorded vs live source, human independent review + publish GO pending | agent |
| FACEBOOK | `BLOCKED_OPERATIONAL` | FB first-post cut produced from CH2 preview segment (sha-bound QC pass recorded); released CH2 master, page binding and publish GO pending | agent |
| INSTAGRAM | `BLOCKED_OPERATIONAL` | independent IG content produced; A/V viewing failed (sound unheard, reference-match needs work), rights unverified (assets inventoried by sha, none cleared), publish GO pending | agent |
| TELEGRAM | `GATE_TOKEN_ALIVE` | bot token alive; approval queue empty (approved=328, pending=0), publish GO pending | mixed |

CH2 review: **8/15** checks pass · master videos in repo: **0**

**NEXT:** render the CH2 ep01 master (no video file exists yet) (+18 pts, agent + owner gates)

## Cloud

- endpoint: `https://youtube-uploader-qbs4.onrender.com/one-roof`
- container reachable (service check only; NOT LIVE / publish OFF): `True`
- contracts valid: `True`
- state: `ONE_ROOF_CONTRACTS_VALID_NOT_LIVE`
- observed: `2026-12-25T13:26:25.941129Z`
- no-laptop checkpoints: `10/10`

## Channels

| Channel | Lane state (publish OFF) | Reason if blocked | Evidence |
|---|---|---|---|
| YouTube — unfortunately human | `OWNER_PROTECTED_STATUS_ONLY` | — | approved=328 pending=0 rejected=0 |
| YouTube — Toonbaazi | `BLOCKED_OPERATIONAL` | existing_pre_render_gate_pending_or_failed | stage=pre_render_gates at 2026-12-25T14:16:49.680621+00:00 |
| YouTube — CH3 shorts | `BLOCKED_OPERATIONAL` | — | status=CH3_TOPIC_ROTATION_V1 |
| Facebook | `BLOCKED_OPERATIONAL` | — | status=ARMED_24X7_FAIL_CLOSED |
| Instagram | `BLOCKED_OPERATIONAL` | — | status=INSTAGRAM_TOPIC_ROTATION_V1 |
| Telegram approval gate | `GATE_TOKEN_ALIVE` | — | token=BOT_ALIVE at 2026-12-25T06:51:09+00:00 |

## Build checks that are failing

- none

## Mission breakdown

| Area | Earned | Possible |
|---|---|---|
| backend | 10 | 10 |
| ch1 | 14 | 30 |
| toonbaazi | 24 | 50 |
| recovery | 10 | 10 |

## Blockers (verbatim from the verifier)

- independent live CH1 owner control is unverified; a local receipt gate is an owner assertion
- CH1 customization activation is not authorized or proven; read-only evidence grants no write access
- Toonbaazi needs final render, rights, lip-sync/QC and owner approval
- unsafe Drive bridge was recoverably trashed; whether any bundled credential was ever activated remains unverified

---

Every number is copied from a committed verifier or state file. A missing input is UNKNOWN, never green. A lane is never called live because a plan exists, and audio samples are not counted as a released master. This file never authorizes publishing and performs no uploads.
