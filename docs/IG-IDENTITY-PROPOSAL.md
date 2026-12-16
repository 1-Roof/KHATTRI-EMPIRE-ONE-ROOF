# Instagram — New Distinct Identity Proposal (post-Veloce-Desk)

> **Status: PROPOSAL ONLY.** Owner cancelled Veloce Desk (2026-12 era); the
> system records `HOLD — cancelled Veloce Desk content never ships; new
> direction needs owner GO` (`scripts/overall_empire_score.py`). Channel
> identity change = owner-GO class. Nothing here is wired: configs, voice
> host, and engines still carry Veloce Desk and stay untouched until the
> Owner picks a candidate and says GO.

## What already exists (reuse, don't rebuild)

- **Engine:** `scripts/instagram_asset_render_engine.py` — 1080×1920 luxury
  editorial frames; `instagram_content_pipeline.py` — Reels draft flow;
  quality/readiness gates + fail-closed autopilot (`IG_AUTOPILOT_ENABLED`,
  `IG_PUBLISH_AUTHORIZED` = currently off, by design).
- **Voice:** `instagram-voice-identity.json` — `ig-reels-disclosed-ai-studio-v2`
  (kokoro af_bella / chatterbox luxury-editorial), airgapped
  (RULE_15: never reuses CH1/CH2/CH3/FB voices). Only the host NAME carries
  Veloce Desk.
- **Persona:** `instagram-persona-strategy.json` — owner-decided
  `disclosed_ai_independent_visual_storydesk`, draft-only, canon pending.
- **Owner visual preference recorded:** "Cyber-gold" theme
  (`config/owner-voice-theme-preferences.json`).
- **Separation rule (owner):** IG does NOT reuse CH2/CH3/FB scripts, voices,
  media or research.

## Candidate identities (pick one → then GO)

### A. AURUM LOOM — "weave your scroll-stopper"
- **Positioning:** disclosed-AI visual studio that turns one idea per Reel
  into a single luxury editorial visual story (cyber-gold on near-black).
- **Pillars:** (1) one-idea visual explainers, (2)3-second hook frames,
  (3) "made with disclosed AI" craft notes.
- **Sample reel:** caption — "Gold thread, one idea. AURUM LOOM turns a
  single thought into a visual story you can feel. #AurumLoom
  #VisualStory #DisclosedAI" / narration — "One idea. One frame. Woven in
  gold."
- **Why:** "Loom" = weaving distinct from every sibling channel; leans the
  recorded cyber-gold preference; short, ownable, no name collisions with
  CH1–CH3/FB.

### B. SIGNAL GILDED — "gild the signal, kill the noise"
- **Positioning:** anti-noise feed: each Reel gilds one true signal (fact,
  micro-trend, small win) in a premium editorial card.
- **Pillars:** (1) signal-vs-noise cards, (2) weekly "gilded list",
  (3) disclosed-AI process reels.
- **Sample reel:** caption — "One signal, gilded. SIGNAL GILDED cuts the
  noise so the idea shines. #SignalGilded #DisclosedAI" / narration —
  "Signal in, noise out. This one shines."
- **Why:** audience-suitable original angle (attention economy) with zero
  overlap with storytelling siblings; editorial engine fits card format.

### C. VELVET CIRCUIT — "soft stories, electric ideas"
- **Positioning:** warm-luxury tech-humanity stories: soft velvet visuals +
  electric circuitry accents (cyber-gold kept as accent, not dominant).
- **Pillars:** (1) human×AI micro-stories, (2) circuit-diagram reveals,
  (3) calm-motion quote reels.
- **Sample reel:** caption — "Soft story, electric idea. VELVET CIRCUIT
  makes the future feel touchable. #VelvetCircuit #DisclosedAI" /
  narration — "The future, soft to the touch."
- **Why:** distinct warmth vs A/B; keeps disclosed-AI identity front.

## After Owner picks (the GO work, in order)

1. Replace brand strings in `instagram-caption-seo-profile.json`,
   `instagram-topic-bank.json`, voice host name, pipeline copy,
   engine defaults (all currently Veloce Desk).
2. Re-theme topic bank to the chosen pillars; keep RULE_15 airgap +
   disclosed-AI lines intact.
3. Tests + gates + scoped validation per engineering flow; publish stays
   held until `IG_PUBLISH_AUTHORIZED` owner path as-is.

FB note: identity already distinct and live-configured
(`FACEBOOK_STORY_NARRATOR`, native-cut + branding overlay, CH2 crosspost
hash-bound). Its remaining kit blockers are owner-class (source-release
receipt, Page binding) — no FB identity work pending.
