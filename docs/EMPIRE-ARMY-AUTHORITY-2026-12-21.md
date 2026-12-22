# EMPIRE ARMY · AUTHORITY · MEMORY · SKILLS — Complete Architecture (2026-12-21)

Owner vision: "sabki upar special army — koi memory, koi security, koi manager, koi account
handler… sab sikh ke ONE MASTER MEMORY… free limit khatam toh next wale ko pata chal jaye…
offline tu hai toh 1-2 agents tera kaam continue kare… kisko authority deni kaise… 1x2x4x8x
…128x… skills (image/short-drama/movie) ke special agents with real gates… ghatiya kaise
hoga ab… learning+implementation sab jagah… sirf /empire likhun — 100% honest report."

===============================================================================
1. ARMY STRUCTURE — kaun kaun, kya karta hai (existing + added)
===============================================================================
ONE MASTER BRAIN (existing control plane + master_control_panel_gate) — single decision
point. Uske neeche SPECIALIST AGENTS (sabka alag kaam, sabko gates):

| Specialist | Kaam | Existing component |
|---|---|---|
| Memory/Continuity agent | state/, receipts, session-memory, OWNER-BRIEF refresh | memory_history dept + resume_brief.py |
| Security agent | secret scans, PII, public-surface, token lifecycle | security_and_data_guards dept |
| Manager/Coordinator | dispatch, lane assignment, stuck detection | empire_agent_dispatch + channel_agent_teams (6 teams) |
| Account handlers (×5) | CH1/CH2/CH3/IG/FB — identity, locks, platform ops | per-channel teams + publish-authority gates |
| Unlist army | purana/ghatiya dhundhna + safe unlist (views ≠ bachav) | ghatiya_auto_unlist_agent (cron 25 */6) |
| Review army | full AV + 5 independent rounds + rights | review gates + av-reviews |
| Trading army | paper-only research non-stop (real-money lock) | trading_desk dept |
| SKILL agents (NEW — owner screenshot) | image-gen, short-drama, movie-maker capabilities | see §5 |

Rule: roster = naam nahi, DUTY + INPUT + OUTPUT + EVIDENCE (§2.7). Idle = fail.

===============================================================================
2. AUTHORITY LADDER — kisko authority, kaise deni
===============================================================================
OWNER (aap) — sirf ye aapke haath me (kabhi delegate nahi):
  GO orders (renders/publish batches), unlist orders, identity/name changes, real-money
  trading GO, rights disputes, PR-merge order (abhi diya ja chuka hai), philosophy calls.

MASTER BRAIN — in sabko authority HAI (within safeguards):
  fixes, learning, research, renders (authorized lanes), auto-unlist (quorum+AV),
  reports, dispatch, recovery, security containment, backup/restore (verified),
  deploy of TESTED changes (green suite + secret scan required).

LANE AGENTS — assigned duty ke andar full authority; duty ke bahar ZERO.
  Publish/unlist/trading = gate + lock ke bina kabhi nahi (independent controls
  preserved — master brain bhi inhe bypass nahi kar sakta = §5.5).

Authority ka proof = RECEIPT (kaam + evidence). Bina receipt ke authority claim = fake.

===============================================================================
3. ONE MASTER MEMORY + SHARED MEMORY (free limit khatam → next continues)
===============================================================================
Mechanism (ALREADY REAL — ye "one master memory" hai):
  1. state/ + receipts = permanent shared memory (har action ka record, source+version+time).
  2. OWNER-BRIEF.md = har naya agent/session PEHLE ye padhta hai ("read this first, 60s").
  3. Dispatch handoffs (state/agent-dispatch-*.json) = kaam ka next-step har run.
  4. Session memory = conversation continuity.
LIMIT-KHATAM PROTOCOL: jab ek agent/session khatam hota hai — uska last state repo me
  hota hai (checkpoint). Next agent OWNER-BRIEF + state padh ke WAHIN se continue karta
  hai — koi kaam dobara nahi, koi kaam chhutta nahi (§0.3 repeat-safe rules).
Test bhi hota hai: "retrieval and application after handoffs/restarts" (§7.2).

===============================================================================
4. OFFLINE CONTINUITY — main offline, kaam kaise chalta hai
===============================================================================
MAIN OFFLINE (chat band) → ye sab AUTOMATICALLY chalta hai (GitHub clock, 24/7 best-effort):
  - 6 ghante: unlist-dhundhta army  |  roz: CH1/CH3/IG/FB production + publish locks
  - hourly: dispatch + watchdog + self-sync + token-lifecycle
  - mera kaam (review/fix/coordination) = last handoff file me likha hota hai →
    online agents wahi continue karte hain (1-2 dedicated: manager + memory agent).
MAIN ONLINE → coordination mode: dispatch, verify, gaps fill, owner se short Hinglish.
HONEST LIMITS: free quota/cron delays ho sakte hain (GH cron gaps documented) —
  watchdog + dual-cron se compensate; "guaranteed 24/7" KA VAADA NAHI, verified-continuity hai.

===============================================================================
5. SKILLS (owner screenshot: MiniMax-H3-Image / Short Drama / Movie Maker class)
===============================================================================
Har skill = SKILL AGENT + apne gates + free-first policy:
  - image-gen skill   → bars: character-canon match, resolution, no-watermark, rights
  - short-drama skill → bars: story beats, language gate, duration, AV review
  - movie-maker skill → bars: animation bans (no loop-fill/slideshow), fps, rights
PHILOSOPHY (owner): "paisa kharid sakta hai, par free resources + seekh ke bana skill
  paid se bhi tagda" — PEHLE free/self-hosted (apne empire ke tokens, open models,
  learned skills); paid tools sirf SEEKHNE ke liye reference; kabhi card/charge nahi.
  Skill aati hai = test + audit ke baad (registry me proof ke saath).

===============================================================================
6. SCALING — 1x → 2x → 4x → 8x → … → 128x (measured, fake nahi)
===============================================================================
Har doubling = EVIDENCE-based: bottleneck mili → us lane me capability add → test →
  measured throughput. Agent-ginna scaling nahi; actual OUTPUT+QUALITY measure hoti hai.
Trading bhi isi loop me (paper-only, non-stop; real-money = alag owner GO).

===============================================================================
7. AUTO-UPGRADE LOOP — "m sikh ke bataun, tu add karle" (owner teaching)
===============================================================================
  aap kuch sikhate ho → main RECEIPT me record karta hoon (source: owner, date, scope)
  → usse rule/code/config me lagata hoon (note nahi, FIX) → test green → deploy →
  agle run se khud apply hota hai. Aapko dobara batana NAHI padta. (Yehi loop aaj
  tak chala hai: views-rule, language-gates, ghatiya-delete — sab isi ke examples.)

===============================================================================
8. "AGENT PURANE RULES ME FASS JATA HAI" — iska fix
===============================================================================
Rule (recorded): OWNER KA LATEST WORD = current authority (§0.2/§8.4). "Sab set hai,
real banao" = EXECUTE karo, purani interpretation dobara mat chhedo. Stuck/loop =
  no-infinite-loops detection (§39) pakadta hai → different recovery path.

===============================================================================
9. /empire RUN REPORT — aap sirf /empire likhein, har run me mile:
===============================================================================
  ✅ 5 channels (names + state + platform verify)  ✅ lanes A-J status (evidence)
  ✅ gates: numbers + pass/fail + kya seekha  ✅ taraki vs pichhla run (real diff)
  ✅ galtion se seekha (root-causes + fixes)  ✅ auto-upgrade log  ✅ blockers (sach)
  ❓ unknowns explicitly. % sirf defined denominator ke saath. 100% = tabhi jab
  SAB kuch verified — warna wahi honest %.

===============================================================================
10. "GHATIYA KAISE HOGA AB" — atomic gates ka dimag
===============================================================================
Har cheez pe gate (V3 registry): video/voice/title/description/thumbnail/names/music
  — real numbers + learnings-gate + output-of-output + final T1→T4. Atomic level tak
  check; fail = rok + fix + retest. Ghatiya ka chance = jo bach bhi jaye, unlist army +
  root-cause loop. PERFECT ka vaada nahi — PAR EVIDENCE-BINA-KUCH-PASS ka vaada hai.

===============================================================================
11. MASTER BRAIN — sab agents ka ek hi panna (2026-12-22)
===============================================================================
Har agent kaam se pehle ye chalata hai. Ye registries se TAAZA banta hai, apna koi
alag memory/state nahi rakhta, isliye doosra hierarchy ya purani copy nahi banti.

  python3 -B scripts/brain_chain_proof.py --master            kaun kiske neeche, duty, lane, lock
  python3 -B scripts/brain_chain_proof.py --detective --live  tooti kadiyan, saboot ke saath
  python3 -B scripts/brain_chain_proof.py --council           5 routing harness ka muqabla

  Hierarchy: Owner -> One Roof Core -> 5 orchestrators -> channel lead -> pod lead -> role.
  Detective sirf dekhta hai: na delete, na publish, na trade. FAIL = pehle wo theek karo.
  Council: 72 task, 6 tarah ki kharabi (simulation). `chain_with_cooldown` jeeta: 60 jawab,
    115 calls; purani chain 60 jawab, 186 calls. Wahi ab `free_llm_adapter.py` me chalta hai.
  Role ka naam roster me hona = kaam ka saboot NAHI. Saboot = receipt.
