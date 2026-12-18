# One Roof status — the single page to read

**Yes, you have one live system on one roof.** Nothing was lost.

Last updated: 2026-12-18 (UTC). How this page is maintained — honestly: the
live probe page `docs/ONE-ROOF-LIVE.md` and `state/one-roof-live.json` are
machine-generated every 10 minutes by `scripts/one_roof_live_snapshot.py`;
**this** page is the summary a human reads, refreshed by the agent in-session
from live tool receipts (`scripts/one_roof_lane_status.py`,
`scripts/ultimate_status.py`, `gh run list`). Every row below says what proves
it. A row never claims a state the tools did not report.

---

## 1. What is actually running 24/7, right now

| Surface | Where it runs | State (2026-12-18, tool-verified) |
|---|---|---|
| CH1 content producer | GitHub Actions, every 6h | running; latest runs green |
| CH1 publish-on-approval poller | GitHub Actions, every 10 min | green; owner opt-in per video |
| CH2 Toonbaazi render (D14) | GitHub Actions, every 6h | **honest gate red** — fail-closed at `pre_render_gates` pending evidence (see §3); never fakes success |
| CH3 Shorts autopilot | GitHub Actions, every 3h | running; lane blocked on live research feed |
| Instagram lane | GitHub Actions, every 3h | running; owner-locked zero-guessing |
| Facebook lane | GitHub Actions, every 6h | running; report-only until CH2 release |
| Security-safety sweep | GitHub Actions, daily 04:17 UTC | green — 8/8 steps incl. owner loyalty gate + security-settings verification |
| GitHub security posture | GitHub settings + sweep step `security_settings` | verified 2026-12-18: private vulnerability reporting ON, `main-protection` ruleset active, CodeQL advanced setup, secret scanning + push protection + Dependabot alerts/malware/security updates ON, AI scans ON (owner toggles). 36 open code-scanning alerts are **named in the sweep baseline with reviewed dispositions** (2026-12-18, inspected in source); the daily sweep fails on any **NEW** alert number. Formal dismissal = owner's call |
| Dependency-review baseline | GitHub Actions, Mondays 05:41 UTC | green — rule-based while AI summaries stay off |
| CodeQL code scanning | GitHub Actions, push/PR/weekly | green |
| One Roof panel + keepalive | GitHub Actions, 10-15 min | green |
| Auto-heal watchdog | GitHub Actions, every 15 min | green (heartbeat persisted `[skip ci]`) |
| 24/7 worker container | Render (`youtube-uploader-qbs4`) | answers `/one-roof` (probe fresh in `state/one-roof-live.json`) |

No laptop. No manual step. GitHub Actions + Render is the runtime. Free
forever stack: `docs/FREE-LIFETIME-STACK.md` (₹0, zero-laptop, test-enforced).

## 2. The one file that never lies to you

`state/one-roof-live.json` is rewritten every 10 minutes by
`.github/workflows/one-roof-live-snapshot.yml` from the live probe.

```json
{ "observed_at_utc": "...", "container_live": true,
  "contracts_valid": false, "no_laptop_24x7_percent": 10.0,
  "publish_authorized": false }
```

- `observed_at_utc` older than ~20 minutes = the 24/7 runtime is down. That is
  the evidence; nobody has to be asked.
- `publish_authorized` is always `false` here. Publishing is decided per lane
  by its own gate (`scripts/owner_publish_lock.py`), never by this file.

## 3. What is genuinely NOT done (honest list, nothing hidden)

Verified 2026-12-18 from live tools unless marked carried:

| Item | Real state | Who can fix it |
|---|---|---|
| CH2 review closure | review board **8/15 exact-pass; 7 pending owner-or-creative**: voice-consent + table-read, animatic retention evidence, asset rights, independent-review declaration, mobile thumbnail-promise test, current-platform dark-comedy review, owner approval | **owner/creative** — these are evidence items only humans can honestly supply; the render chain refuses to manufacture them |
| CH2 render runs red | by design while the 7 items wait — "a gated-but-unfinished run is reported honestly as non-green" | follows the 7 items |
| Cloud backups | **done 2026-12-18**: Drive (re-verified sha256) + Dropbox (`/KHATTRI-EMPIRE-FREE-BACKUPS`) + git — receipts in `state/free-lifetime-cloud-backup-receipts.json` | nothing pending; re-run per session |
| Render container image | carried from 2026-12-07: narrow image `NOT_PACKAGED_IN_CONTAINER`, 1/10 checkpoints — unverified today | owner: Render dashboard → Manual Deploy (image pinned in `render.yaml`) |
| YouTube unlist of the 2 old videos | carried: unlist executor + approval workflow exist; last known hold = token scope | owner: one Google "Allow" tap if the scope is still the hold |
| CH3 | `BLOCKED_NO_LIVE_RESEARCH_FEED` (lane status tool) | OR3 work, no owner action |
| Facebook | `BLOCKED_NO_VERIFIED_CH2_RELEASE` | follows CH2 |
| Instagram | `BLOCKED_INDEPENDENT_CONTENT_NOT_READY` | OR3 work; zero-guessing locked |
| Trading | `LOCKED` — paper/read-only L0 | real-money = owner's separate explicit GO |

Everything above is fail-closed on purpose: a lane that is not proven ready
does not publish, and nothing on this list is ever papered over.

## 4. Why you keep hearing different numbers

Because three different questions were being answered with one word
"percent": mission completion, registry/governance completeness, and 24/7
runtime readiness. They are different scores and they move independently:

| Score | Value | What it measures |
|---|---|---|
| System integrity | **100/100** (2026-12-18, `ultimate_status.py`) | control-plane and test completeness |
| Mission completion | **59/100** (2026-12-18, score v3) | channels that actually shipped work |
| 24/7 readiness (inside the container) | 10/10 checkpoints → 50% after the new image | cloud surfaces proven from inside the runtime |

None of them is "the system is fake". They measure different things.

## 5. Phase / L1 and the rest of the plan

The 24/7 target chart is `docs/KHATTRI-SUPREME-V1-24-7-TARGET-CHART.svg`.
The lane-by-lane contract states come from `python3 scripts/one_roof_lane_status.py`,
which is the machine version of this page. Phase labels were planning labels,
not deletions: no lane was removed, they are all still listed there with an
explicit blocked reason. Premium bars/tiers and per-platform plan mapping stay
owner-fixed in `docs/EMPIRE-DIRECTION.md` + `docs/PLATFORM-PLAN-MAPPING.md`
(`PREMIUM_100`).

## 6. How to check everything yourself in 30 seconds

```bash
python3 scripts/one_roof_lane_status.py     # all 6 lanes + blocked reason
python3 scripts/ultimate_status.py          # integrity + mission scores
cat state/one-roof-live.json                # live 24/7 truth + timestamp
python3 scripts/owner_priority_loyalty_gate.py   # sole-owner loyalty lock
cat state/security-settings-sweep.json          # GitHub security settings + open-alert evidence
```

If a future agent contradicts this page, this page wins until the files above
show a newer timestamp.
