# Defense-in-Depth Audit — full grid (2026-12-19)

Owner requirement (2026-12-19): "quality gates, premium gates, har choti se
choti cheez ke liye 100/100 score and tier, bars, tiers, gates, output gates
and uske baad bhi guard agents, check, test -- sab kuch?" Every tiny item must
carry ALL layers. This audit maps the layers and closes the gaps it found.

## Layer inventory (evidence, this repo)
- Gate/guard/lock/quorum scripts: **69** (scripts/ *gate* *guard* *lock* *quorum*)
- Guard/gate test files: **78** of 355 total test files
- Live guard sweep (12 core files): **109 passed + 246 subtests** (2026-12-19)
- Full suite last full run: 4,940 passed / 9,746 subtests (turn-107 baseline)

## The four layers, per item
| Layer | What it is | Where enforced |
|---|---|---|
| BARS | auto-REJECT thresholds (loudness -14 LUFS; art stddev<12 / <10KB; OOS 1000 closes; retention bar) | render engines, trading canon, analytics |
| TIERS | L1 owner -> L2 masters -> L3 orchestrators (5 council pillars) -> L4 46 teams -> L5 322 agents | docs/ONE-ROOF-HIERARCHY.md + empire_322_roster |
| GATES | fail-closed locks: real-money, zero-guessing, never-delete, cancelled-identity, publish-auth, owner-receipt | 69 gate scripts (agent_authority_gate, autonomy_control_gate, canon_continuity_gate, ch1/ch2 control gates, ...) |
| OUTPUT GATES | what leaves the building: publish gates, unlist quorum (36 receipts), telegram gates, hub/dropbox receipts | ghatiya_auto_unlist_agent, youtube_unlist_executor, ch1_telegram_publish/unlist_gate |
| GUARD AGENTS (after all that) | watchdogs + self-repair + investigators: 24x7 watchdog, hygiene_gate, storage_hygiene_gate, empire_direction_validator, empire_growth_self_repair_loop, heartbeat_watchdog, ci_billing_recovery_watch, autonomous_unlist_quorum | empire-auto-ops cron + tests |

## Premium 100/100 score systems
- Brand art: premium cinematic scoring (CH2 cover/DP 8/8, 3x-verified)
- Caption/SEO: viral_caption_seo_framework score fields
- IG reels: instagram_quality_gate pass/fail + NEW premium_score bar (below)
- Trading: OOS 1000-closes bar = the only unlock metric

## Gaps found and CLOSED today
1. IG duty map (50 agents) lacked per-team quality bars -> added
   `quality_bars` + `premium_score_required: 100/100` to every team in
   config/instagram-agent-duty-map.json.
2. Duty map was untested -> tests/test_instagram_duty_map.py added (8 teams,
   50-agent sum, bars present, premium score pinned, publish-gate intact).

## Gaps still open (honest)
- memoria_3d_cgi_lighting_and_art specialist = owner hire (8/9 skills live).
- warehouse `schedule` tick not yet observed live (two-offset crons deployed).
- 1000 OOS closes = passive accrual (359/1000); 14-day track = 2/14.

## Rule reminders encoded in the grid
- unverified never passes; None = unmeasured; fabricated 0.0 forbidden.
- never-delete (unlist-only, 36 receipts); cancelled identity can never return.
- real-money and IG publish = owner-GO only; zero manual elsewhere.
