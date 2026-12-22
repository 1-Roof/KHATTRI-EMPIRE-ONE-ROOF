# PERCEIVER AGENTS — jo DEKH aur SUN sakte hain (human-jaise) + unki AUTHORITY (2026-12-21)

Owner: "authority online agents and dekh sun sake jo vo agents as a human vo alg lagao
sab kaam unke hissab se banto formulla vhi dhundho sikho and then auto all auto."

===============================================================================
1. PERCEIVER CLASS — alag category, alag authority
===============================================================================
PERCEIVER = agent jiska kaam DEKHNA + SUNNA hai (frames dekhna, audio sunna) — bilkul
human reviewer jaisa. Ye "stats/label" agents se ALAG hain:

  Perceivers (dekh-sun)              |  Analysts (numbers/labels)
  -----------------------------------|------------------------------
  av_full_video_review_gate          |  quantitative composition check
  av_review (≥324px playback)        |  language_reason_gate (numbers)
  playback_realism + audio listen    |  cover ratio / title metrics
  character-canon VISUAL match       |  rights scans, security scans

SUDHAAR (2026-12-22): neeche ke 5 naam PLAN hain. Repo me inki koi file nahi hai,
isliye inka koi PASS maujood nahi. `brain_chain_proof.py --detective` ye batata rehta hai.

PLANNED PERCEIVERS (abhi bane nahi):
  - scripts/av_full_video_review_gate.py — poora video dekh-sun ke verdict
  - scripts/av_review.py — ≥324px playback, freeze/motion/SOX audio
  - scripts/composition_poll.py — reviewer votes (61d81d64, 3×3 rejects)
  - playback_realism_gate.py — frames dekh ke realistic playback check
  - character_visual_canon_gate.py — visual canon comparison

===============================================================================
2. PERCEPTION AUTHORITY — inka faisla SABSE BADA (quality pe)
===============================================================================
  - Perceiver ka FAIL = HARD VETO — koi stat/label/claim override nahi kar sakta
    (owner rule ka practical form: "label ≠ number" + "counts ≠ proof").
  - Perceiver ka PASS bhi SIRF tab valid jab uske saath EVIDENCE ho
    (frames + scores + reviewer words) — warna UNVERIFIED.
  - 5 independent perceivers (rounds) >= 3 clear = tier; 2-2 split = REVIEW_AGAIN
    (independent user/lane labels: PROBE_PASSED).
  - Perceiver panel = har delivery ki FINAL authority (output-of-output gates me).

===============================================================================
3. SAB KAAM INKE HISSAAB SE BANTA HAI (routing rule)
===============================================================================
  Har pipeline: plan -> build -> ANALYST gates -> PERCEIVER panel -> deliver.
  Bina perceiver verdict ke delivery COUNT NAHI hoti (na publish, na complete).
  Ye routing ab registry V6 me machine-readable: perceiver_routing.

===============================================================================
4. FORMULA (wahi dhundho-sikho loop) + AUTO ALL AUTO
===============================================================================
  Har perceiver REJECTION -> root-cause -> rule/gate update -> agla run me khud
  apply (auto-upgrade loop). Phir sab AUTOMATIC:
    auto-production (schedules) -> auto-gates -> auto-perceivers (AV) ->
    auto-unlist (quorum me AV route = perceiver auto) -> auto-reports (/empire).
  OWNER sirf GO/identity/rights/real-money pe (authority ladder intact).

===============================================================================
5. HONEST LIMIT (galti ka chance)
===============================================================================
  Perceivers human-jaise dekh-sun ke CHECK karte hain (frames + audio + playback);
  ye human judgment ki IMPROVED-CONSISTENCY approximation hai — 100% perfect ka
  vaada NAHI. Par: bina perception-evidence ke pass = kabhi nahi.

===============================================================================
6. A/V REVIEW — 2026-12-22 (12 frames per video + audio measurement)
===============================================================================
Ek hi reviewer ne 5 nazariyon se dekha; ye 5 alag log nahi hain. Awaaz NAAPI gayi
(loudness, silence), kaan se suni nahi gayi. Kisi video ko PASS nahi mila.

| View | CH2 EP01 preview (7:29) | CH3 latest (0:33) | IG latest (0:06) |
|---|---|---|---|
| Tasveer | Achhi, 3 kirdaar ek jaise; 720p | Simple shapes, blocky gradient | Sirf test chehra |
| Harkat | Dekhe gaye frames me pose lagbhag still | Halki | 6 second poora freeze |
| Awaaz | 449s me 247s lagbhag chup (-45 dB se neeche); sabse lamba 41s | -14.0 LUFS, theek | Audio track hai hi nahi |
| Kahani/text | Subtitle saaf, par chhota | "NASA BREAKING" ko sanstha samajh liya; headline adhuri | "shot 1/1" debug text |
| Reference bar | Hard Toonz se neeche: lagataar narration nahi | Neeche | Neeche |
| **Faisla** | **FAIL (awaaz)** | **FAIL (script, visual)** | **FAIL (placeholder)** |

CH2 ka 20s sample bhi FAIL: 12.3s lagbhag chup, jabki us dauraan subtitle me dialogue hai.
