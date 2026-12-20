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

EXISTING BUILT PERCEIVERS (ye already REAL hain — kaam inse hi hota hai):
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
