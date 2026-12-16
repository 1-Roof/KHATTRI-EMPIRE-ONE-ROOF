---
name: scoped-pr-cycle
description: Full scoped-PR cycle for this repo — scope check, owner-auth marker, race handling, merge, branch restore. Use for ANY pull request to KHATTRI-EMPIRE-ONE-ROOF.
---

# Scoped PR cycle (verified 2026-12, PRs 724–727)

## 1. Scope check before writing
```python
import sys; sys.path.insert(0,'scripts')
import scoped_pr_validation as s
print(p in s.SCOPED_PATHS, p in s.CONTROL_PATHS)  # allowed = SCOPED - CONTROL
```
- CONTROL paths (workflow/envccheck/upload/verifier/scanner-requirements/
  test-support-catalog + AGENTS.md + CLAUDE.md + first-asset-manifest.json +
  channel_kit_operations_gate.py + ch3_trend_research.py +
  config/ch3-trend-signals.json + owner-operating-memory) = owner-GO class,
  never touch without explicit owner GO.
- Outside SCOPED_PATHS entirely (docs/, config/, .claude/) = PR scope rejects
  it → direct-push ONLY with explicit owner instruction for that act.

## 2. Push branch, create PR, post marker IMMEDIATELY
```python
import sys, json; sys.path.insert(0,'scripts')
import scoped_pr_validation as s
ident = s.Identity(<pr>, '<branch>', <base_sha>, <head_sha>, '', 'pull_request')
body = s.MARKER + '\n' + json.dumps(s.expected_document(ident), sort_keys=True)
# write body to file, then: gh pr comment <pr> --body-file <file>
```
- Get OIDs: `gh api graphql` query `pullRequest(number: N){baseRefOid headRefOid}`
  (old `gh pr view --json baseRefOid` = unknown flag).
- Exactly ONE marker per PR. Post BEFORE checks read comments.

## 3. Race: "ScopeError: comment metadata incomplete"
= checks fetched comments while totalCount=0 (marker not yet visible).
Fix: `gh run rerun <run_id> --failed` for BOTH failed runs (scoped-pr +
scoped-final are separate workflow runs). Do NOT repost the marker.

## 4. Checks → merge → restore
- Wait: scoped-pr success + scoped-final success (skipped = pre-marker
  attempts, fine).
- `gh pr merge <n> --squash` (exit code = truth; never pipe it).
- Restore: `git fetch && git checkout -f -B <branch> origin/main`
  (⚠ `checkout -f` DISCARDS uncommitted edits — commit first).
- If remote branch still holds an old squash-merged head →
  `git push --force-with-lease origin <branch>` is safe (squash preserved it).

## 5. Live verify after merge
Dispatch produce (if content lane): `gh workflow run ch3-daily-produce.yml
-f dry_run=true` → wait via `gh run list --workflow=<file>` → annotations via
`gh api .../check-runs/<id>/annotations`. Success conclusion = fail-closed
gates passed. Pull persisted evidence (`git checkout` new main) and VIEW
strips — never claim publish-ready from scores alone.
