---
name: council-five-views
description: Five-view Council protocol for hard or repeated failures — invoke before retrying the same fix. Views: Failure Investigator, Principle Thinker, Expansionist, Outsider, Executioner.
---

# Council five views (owner standing instruction)

## When
A failure repeated twice, a fix that keeps regressing, an outage with no
obvious cause, or any "same fix again?" moment. NOT for routine one-shot
errors (just fix those).

## The five views (run all, then act)
1. **Failure Investigator 🔍** — root cause, not symptom. Evidence chain:
   exact error string → file:line → who writes/reads it → why now.
2. **Principle Thinker 🧠** — strip to first principles: what is this system
   actually for? Is the failure a violation of a principle (fail-closed?
   single-source-of-truth? owner lock?) or of an assumption?
3. **Expansionist 💡** — enumerate alternatives BEFORE choosing: fixes,
   redesigns, replacements, do-nothing. Rank by safety × effort × permanence.
4. **Outsider 👀** — fresh eyes: what would an outsider call stupid? Missing
   risks, weird couplings, things everyone stopped noticing.
5. **Executioner 🛠️** — pick the safe option, implement with tests, verify
   end-to-end (rendered/viewed/live-run evidence — never "tests green" alone).

## Applied precedents (reuse, don't re-derive)
- Star/launch polysemy → editorial subject gates needed polysemy-safe queries.
- Openverse AND-trap → sentence-style queries / NASA query ladder.
- Pollinations outage → anime plate fallback (later: plate became the lane).
- Produce-cron death → cadence catch-up job + dual crons.
- QC distinctness4<6 → measure RENDERED frames, raise variety never the bar.
- Off-style AI frame → anime channel skips remote images entirely.

## Output rule
One paragraph: root cause → chosen option + why alternatives lost → the fix
→ the verification evidence. Save learning to session memory; promote to a
skill only if it will recur.
