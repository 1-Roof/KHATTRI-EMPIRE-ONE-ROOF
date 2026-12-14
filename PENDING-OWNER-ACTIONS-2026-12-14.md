# Pending Owner Actions — single source of truth (updated 2026-12-1400:30 UTC)

Har item = ek baar kar do; uske baad koi dobara yaad nahi dilayega. Ye file har session me
re-read hoti hai — jab koi item clear ho, uska status yahin update hota hai.

## A. Permission / access (mere haath se impossible — design ya security control ki wajah se)

| # | Item | Exact minimum action | Status |
|---|------|----------------------|--------|
| A1 | **Agent ginti (322) actually register** | `scripts/scoped_pr_validation.py` = control-plane blob-pinned + bootstrap single-use (PR606) already consumed. Allowlist these3 paths (owner-side edit ya jo bhi aapka owner-flow hai): `config/agent-registry.json`, `config/agent-hiring-policy.json`, `config/agent-authority-matrix.json`. Roster draft ready hai: `parked-unregistered/agent-crew-expansion-322.json` (50×5 platforms +72 trading =322) — path allowlist hote hi apply kar dunga. | PENDING (aapki ek permission) |
| A2 | **CH2 voice pack ka engine naam** | Voice-22/25/55/08 (GOLU/KHATTRI/ROCKY/PROFESSOR) kis tool se bane? Ek line answer → main license verify karke rights evidence bharunga → CH2 + FB dono unblock. (Repo/metadata/engine-research me nahi mila — sirf aap jaante ho ya bata sako.) | PENDING (1 line) |
| A3 | **Independent human originality review (CH2/EP01)** | Contract `toonbaazi/production/originality-review-contract.json` reviewer ko `human_independent=true, is_owner=false, is_author=false` mangta hai — na main (AI/author), na aap (owner) reviewer ban sakte. Kisi dusre insaan se review karwa ke receipt: `toonbaazi/output/tb-s01e01/evidence/originality-review.json` | PENDING (human) |
| A4 | **Facebook Page binding** | Lock note: "no Page binding approved". FB publish ke liye aapka FB Page + Graph token/approval = account-side action. | PENDING |
| A5 | **Instagram nayi direction ka scope** | Naya IG content = `scripts/instagram_content_pipeline.py`, `scripts/instagram_asset_render_engine.py`, `scripts/instagram_quality_gate.py`, `config/instagram-*` = SAB scope OUT. Render-skip (PR644) lagu hai; naya content banane ke liye ye paths allowlist karo (ya naye direction ke liye jo bhi files choose ho). Sath me: IG identity/name ka final (combo sample preview = direction reference, "LUXURY ISN'T LOUD" reel). | PENDING (scope + name) |
| A6 | **Google connections (Jarvis AI recovery)** | Sirf aap: `https://myaccount.google.com/connections` par se JARVIS AI (2026-11-09 granted) reconnect karo. Details: `JARVIS-RECOVERY-INVESTIGATION-2026-12-13.md`. | PENDING |
| A7 | **`PERSIST.zip` extract confirm** | `docs/PR218-LEGACY-BOUNDARY` ke MIXED-RECOVERY-HOLD me — mera rule: bina confirmation open/extract nahi. Haan bolo toh extract + inventory. | PENDING (confirm) |
| A8 | **Unlist `sfgfzPJPLJ0` confirm** | Verify kiya: TARGET_VIDEO_IDS (35) me NAHI + receipt nahi = kabhi authorized hi nahi hua → owner-pending. Executor exact confirmation phrase maangta hai (design). "Unlist karo" bolo = agla cycle me chala dunga. | PENDING (confirm) |
| A9 | **Real-money trading GO** | Tumhara "all go" = paper/backtest chal raha hai. Real-money = standing rule: SEPARATE explicit GO (exact words). Tab tak paper-only. | PENDING (separate GO) |

## B. Mera side (auto — tumhe kuch nahi karna)

| # | Item | Status |
|---|------|--------|
| B1 | CH1 strips visual QC + CH1 lane reopen (lock PR) | RUN LIVE — strips aate hi inspect + PR |
| B2 | CH3 strips visual QC (run `49184145320` dispatched00:18) | RUN LIVE |
| B3 | Quota date-reset verify (12-13 → 12-14) | run persist ke saath |
| B4 | CH2 evidence package (engine aate hi rights receipt + registry transcription) | READY, A2 ka wait |
| B5 | License determination (chatterbox MIT ✓ piper GPL ✓ OpenVoice MIT ✓ edge-tts LICENSE file pending) | PRE-DONE |
| B6 | Trading backtest (paper, free data, zero orders) | DONE first-run; repeatable on demand |

## C. Already closed (yaad mat rakhna)

- CH1 timeout30→45 (PR643) • IG cancelled-direction render-skip (PR644) • CH1 frame-strip loop (PR645) • CH3 frame-strip loop (PR646) — sab merged + live-verified.
- Repo name = `KHATTRI-EMPIRE-ONE-ROOF` (already) — local folder `youtube-uploader` unchanged.
- Jarvis investigation = complete (report delivered).
- CH1 voice = am_onyx enforced (PR639); Wikimedia = banned (PR640); Openverse ladder v2 = live-proven.
