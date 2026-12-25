# Unlist Register — 2026-12-25

**State: NOT LIVE — PUBLISH OFF.** Publishing stays off (`config/owner-publish-lock.json` = LOCKED, all lanes) until the owner says GO. This run published and re-published nothing; it only unlisted (reversible, view-preserving) and fixed wording.

Owner order (2026-12-25): 100% of poor-quality material already published must be unlisted by the agents, with proof, from verified records. Machine register: `state/unlist-register-20261225.json`.

## 1. Mismatch fix (done first)

Every live/deployed/running claim that implied publishing is on was relabelled **NOT LIVE — PUBLISH OFF** in generators and regenerated docs: `scripts/production_scoreboard.py`, `scripts/workflow_heartbeat.py`, `scripts/empire_live_truth.py`, `scripts/resume_brief.py`, `docs/SCOREBOARD.md`, `docs/WORKFLOW-HEARTBEAT.md`, `OWNER-BRIEF.md`, `state/workflow-heartbeat.json`, `state/production-readiness.json`. Percentages now describe evidence-readiness of lanes that ran without the owner's laptop — explicitly **not** published/live. The owner's GO is above all agents; until it comes, nothing is live.

## 2. CH1 published material — full disposition (35 takes)

Source of truth for "published": `state/ch1-published-takes.json` (35 video IDs, 2026-12-10 → 2026-12-22). Disposition counts: **A** receipted executor unlist 12 · **B** allowlisted, fetch-verified unlisted 2026-12-25 3 (`Dwi8-JMDFSc`, `ZS4aqK-ZlAQ`, `eoYSg_SN-wU`) · **C** residual already unlisted, fetch-verified 2026-12-25 7 · **D** executed this run, fetch-verified Unlisted 13. Unaccounted: **0**.

Quality basis (batch-level, from records): Dec-10–12 autopilot batch under the post-anchor quality order, and Dec-13–22 reopen-window publishes with no per-video independent quality pass in verified records; the Dec-12 lock closed CH1 after low-quality videos went out. Per-video A/V quality was not re-judged (transcript/metadata fetches only, same limit the Dec-21 reconciliation recorded). Unlisting is reversible and preserves views.

### Executed this run (D) — before: Public, after: Unlisted (platform fetch, 2026-12-25)

| Video | Published | GH run |
|---|---|---|
| `2zrlYXfqejs` — The Dunning-Kruger Effect: Why the least competent p | 2026-12-13T19:46:08Z | 51848124671 |
| `APOrlUeXuxo` — The Sunk Cost Trap: Why you keep paying for somethin | 2026-12-17T11:18:14Z | 51848502907 |
| `AUTDzFZeVZM` — Reward Drift: Why your effort stops feeling worth it | 2026-12-22T01:17:43Z | 51848687130 |
| `HgUTW3OpU6A` — The Shame of Needing: Why asking for help feels to y | 2026-12-19T19:43:23Z | 51848883020 |
| `I-OjAdTl3rE` — Why clearing every requirement still is not enough w | 2026-12-15T16:16:05Z | 51849061562 |
| `OTRPK6pNGJc` — Moral Licensing: Why good people like you allow them | 2026-12-19T15:25:00Z | 51849271587 |
| `UPe3fPPZm6w` — The Halo Effect: How one impressive trait quietly tr | 2026-12-14T03:02:22Z | 51849446619 |
| `ViwePNy8wtk` — The Safety Test: Why you keep testing people who cam | 2026-12-20T21:35:09Z | 51849658518 |
| `X3BenDz7SBM` — The Ben Franklin Effect: Why someone often likes you | 2026-12-16T05:59:50Z | 51849834645 |
| `iEr9xmbFd3Y` — Hoovering: Why they always come back right as you he | 2026-12-17T00:10:49Z | 51849978022 |
| `kLoz-2VLOS8` — Identity Threat: Why you defend a mistake instead of | 2026-12-21T06:43:53Z | 51850156551 |
| `nPEdTeUvea8` — The Broken Promise Economy: Why the promise becomes  | 2026-12-21T05:08:56Z | 51850363598 |
| `yWFFj2DAuM0` — Breadcrumbing: Just enough attention to keep you loo | 2026-12-17T02:11:21Z | 51848241636 |

View counts unchanged before→after (e.g. 957→957, 906→906). First parallel dispatch wave lost 11 queued runs to the workflow concurrency group; re-dispatched sequentially, all success. One captured run id belonged to a parallel chat (artifact-name mismatch) — final proof is the independent fetch for every ID, all Unlisted. CH1 lane job was main-ref-only by design; the guard was widened to this PR branch for this owner-ordered execution (phrase/TARGET/read-back guards unchanged) — narrow back after merge.

## 3. CH2 / CH3 / Instagram / Facebook

- **CH2 (ToonBaaZi):** 9/9 owner-ordered unlists executed 2026-12-21 (run 50675662767, receipts in `state/youtube-unlist-receipts/`, views loss 0; record: `state/ch2-unlist-execution-2026-12-21.md`). No CH2 publishes since (lock).
- **CH3 / Instagram / Facebook:** zero published items in verified records (publish verdicts `published=false`; no watch IDs in inventories; no approved page bindings).

## 4. Repo skeleton

- Wave-1 backup verified in both clouds: Drive `gc-private-20261225.tar.gz.part-aa/ab` (73,400,320 / 72,876,327 bytes) and Dropbox `/KHATTRI-EMPIRE-FREE-BACKUPS/GC-PRIVATE-20261225/` (sizes identical). The 51 removed files are absent from git.
- Wave-2 tracked media (81 files, 90,759,916 bytes) backed up verified: tar `skeleton-tracked-media-20261225.tar.gz` (sha256 `52aef2f7…bc74`) in Drive (id `1BLFeXU3l0OMZ_lo5uH4xNz5unvpCKHf8`) and Dropbox (`GC-SKELETON81-20261225/`, content_hash recomputed-match). Restore check: Drive copy re-downloaded, extracted, **0/81 sha256 mismatches**. Manifest: `state/skeleton81-backup-manifest-20261225.json`. Zero duplicates (new folder/tar, verify-first).
- **Purged 2026-12-25 (wave-2 executed):** 75 of 81 files removed from git; the 6 kept-bound files remain tracked (PROFESSOR voice08 x3 referenced by evidence JSONs, image-search `-1` jpgs x2, `channel-kits/ch3/branding/channel-banner.png` twin). Pin/lists/fixtures updated together (wave-1 recipe): `scripts/scoped_pr_validation.py`, `.github/workflows/control-plane.yml`, `tests/test_scoped_pr_validation.py`, `config/scoped-pr-test-support.json`; ci-backup-evidence inventory untouched (commitment unchanged). Tests rewired skeleton-honestly — readiness gates now honestly withhold milestones whose renders live in the private backup (CH3/IG 80 IN_PROGRESS; watchdog CH3/IG SOLID; FB unchanged GOD TIER as its gate keys on tracked manifests); IG painted tests use tmp stills / backup-aware asserts / a skipUnless pixel test. Affected suites: 147 passed + provenance/control 13 passed. Licence: PolyForm Strict 1.0.0 (`LICENSE`). Remaining public media = the 6 kept-bound files above, by documented exception.

## 5. Video & Delivery gates (this lane)

- Publish lock fail-closed: `owner_publish_lock.evaluate()` refuses on unknown lane, unreadable lock, LOCKED state, or broken loyalty charter; every publisher (CH1/CH2/CH3/Instagram) evaluates it before credentials or any network call.
- Drift audit: `publish_gate_drift_audit.py` → ok=true, 7 gates, 0 findings (`state/publish-gate-drift-audit-20261225.json`); its own honesty caveat (static analysis only) stands.
- Tests: lock + drift + unlist executor **63 passed**; scoreboard **22 passed** (2026-12-25).

## Pending (exact)

1. ~~Skeleton wave-2 git purge~~ — DONE 2026-12-25 (75 purged, 6 kept-bound tracked; see §4).
2. Narrow unlist ref-guard back to main-only after PR #883 merges.
3. `TAL_WpzGQSq` shows unavailable (deleted-or-private indistinguishable via fetch); not public either way.
