# FREE LIFETIME STACK — zero cost, zero laptop, zero manual (one roof)

Owner mandate (2026-12-18): **FREE LIFETIME** — only free tiers, **no paid**
anything, no laptop (pehle laptop chalata tha, ab nahi), reuse whatever is
already here, free cloud storage + free cloud hosting 24/7 + free cloud live
24/7, and **zero manual** work — everything autonomous.

This doc is the one-roof truth for that stack. The enforced inventory lives in
`scripts/free_lifetime_stack.py` → `state/free-lifetime-stack.json`
(`KHATTRI_FREE_LIFETIME_STACK_V1`), whose gate **fails closed on any paid
resource**. Cloud backup receipts live in
`state/free-lifetime-cloud-backup-receipts.json`.

## What runs the empire (all free, forever)

| Resource | Role | Cost |
|---|---|---|
| **GitHub** (public repo) | source of truth + 24/7 cloud host — Actions crons run the empire around the clock (public repos = unlimited free Actions minutes) | ₹0 / $0 |
| **GitHub Actions** + artifacts (90d) | free cloud compute: every gate, sweep, produce, watchdog, auto-unlist, security, dependency-review run | ₹0 / $0 |
| **Google Drive** (free 15 GB) | free cloud storage — owner-safe archive backups, sha256-verified, owner-only | ₹0 / $0 |
| **Dropbox** (free 2 GB) | free cloud storage — independent second copy (`/KHATTRI-EMPIRE-FREE-BACKUPS`) | ₹0 / $0 |
| **Gmail** (free) | owner notifications | ₹0 / $0 |
| **Arena agent sessions + live previews** | free cloud live — the agent works cloud-side; between sessions GitHub Actions carries 24/7 continuity | ₹0 / $0 |

## Added tools (2026-12-24)

`config/empire-tools.json` holds every tool, its fixed version, its licence and the decision.
`state/empire-tools-proof.json` says which ones did a real job last time; the proof runs every Sunday.

| Decision | Tools |
|---|---|
| Added | FreeLLMAPI router, Manim, HyperFrames, Three.js, WhisperX, Blender MCP, Scrapling, Rapier, Theatre.js, Postprocessing, Tone.js, GSAP, React Three Fiber, and the skills Ponytail, Humanizer, Impeccable, UI UX Pro Max, Diagram Design, Hallmark, LottieFiles motion, iART motion (3 of 10), Blender (7 of 94), Claude (2 of 19) |
| Already in use | FFmpeg, Chatterbox |
| Works, not needed now | MoviePy (needs an unsafe old Pillow), ComfyUI (its models need a GPU), Remotion (free only up to 3 people), DaVinci Resolve MCP (editing needs Resolve open on a computer), VoiceStudio (its default cloning voice is non-commercial) |
| Needs a GPU | Wan 2.2 |
| Not added | AudioCraft and Fish Speech (licence of the models), LYGIA (non-commercial), Remotion Skills (no licence), Edit Room and Claude Code (cost money), Onyx (needs its own server), LosslessCut (FFmpeg does it), REA, Last 30 Days, Nemotron 3 Ultra (no free door left without the owner's own key), Infinall AI and VEOaifree (browser only, no API) |

Install the skills for a checkout: `python3 scripts/empire_tools.py --skills`.

## Cloud backups (reused + refreshed 2026-12-18)

- **Google Drive**: `Owner-Safe-Archive-v1.zip` (file `1cmzWgzy87hegIbGrIhfiO7vp7pv5DlTq`,
  originally backed up 2026-11-13) **re-verified today** — sha256
  `1bdfcf8e…fdc1c7` matches the local sealed archive byte-for-byte. Its
  `ARCHIVE-MANIFEST-SHA256.json` was added today (file `1dzvvACeTYuUOSYh0a3zHJo-FBd0wgkaT`).
- **Dropbox**: both files uploaded today to `/KHATTRI-EMPIRE-FREE-BACKUPS/`
  (zip rev `01662e7c6eea…`, manifest rev `01662e7c6faa…`) — first-ever
  independent second copy. Dropbox free space used: ~107 MB of 2 GB.
- Every receipt carries `sha256` (plus Dropbox `content_hash`), `owner_only: true`,
  `paid: false`, `cost_usd: 0`. Hashes match across local + Drive + Dropbox.

## Guarantees (test-enforced)

1. **No paid anything** — the free-only gate refuses to write the state report
   if any resource or backup is paid or non-FREE tier (`fail_closed_on_any_paid_resource`).
2. **Zero laptop** — every resource `runs_without_laptop: true`; nothing in the
   empire needs the owner's machine.
3. **Zero manual** — the owner's mandatory actions stay at 0. Cloud backups are
   performed and receipted by agent sessions; the 24/7 continuity is Actions.
4. **Owner-only backups** — no public links, no shared permissions, secret-free
   manifests (`contains_secrets: false` in the sealed archive manifest).
5. **Honesty** — AI dependency summaries / AI code scanning stay OFF by owner
   choice (AI credits); rule-based gates cover the gaps (`docs/PUBLIC-REPO-SECURITY-POSTURE.md` §7).

## Boundaries that are NOT relaxed by "free"

- Premium output bars/tiers never degrade to fit free tooling — the mapping
  stays owner-fixed: `docs/PLATFORM-PLAN-MAPPING.md` (**PREMIUM_100** bars/tiers,
  Hard Toonz Bar, Achievement Bar, per-platform checklists) and
  `docs/EMPIRE-DIRECTION.md` (single source of owner direction).
- Trading stays paper/read-only (real-money = owner's separate explicit GO).
- Auto-unlist stays unlist-only ("bs views na gayab hon"); never delete.
- The Dropbox `00-token-security-vault` is never read; `personal-vault` and
  `owner-control-center` packages stay untouched and untracked.
- Free tier limits are recorded honestly (Dropbox 2 GB; Drive 15 GB; artifacts
  90-day retention) — when one fills, the agent moves to the next free tier,
  never to a paid one.
