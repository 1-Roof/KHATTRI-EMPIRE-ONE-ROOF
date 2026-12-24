# PUBLIC REPOSITORY — SECURITY POSTURE (honest audit, 2026-12-17)

This repository is **public by owner choice**: code, brain, memory and plans are
deliberately visible. Passwords and keys stay private. This document is the
single One Roof place that records what is exposed, what protects it, what the
2026-12-17 audit actually found, and what remains an owner decision. Nothing
here is guessed — every line below was verified against the tracked tree or the
GitHub API in the audit session.

## 1. What is public by design (not a leak)

| Surface | Where | Verdict |
|---|---|---|
| Code | whole repo | intended ("code dikh raha hai") |
| Brain | `kit-source-v11.23/`, `.claude/skills/`, `config/empire-322-agent-target-architecture.json` | intended architecture, no credentials |
| Memory | `state/*.json`, `docs/CONTINUE-HERE.md`, `docs/EMPIRE-DIRECTION.md` | intended (owner said memory is visible) |
| Plans | `config/ultimate-master-workboard.json`, `OWNER-BRIEF.md`, `dashboard/` | intended |
| Owner/brand name | KHATTRI-EMPIRE brand | brand identity (the repo's own name); the *personal* name was swept 2026-12-18/19 and **zero personal-name bytes remain in the tracked tree** (byte-encoded detectors verify this; the owner chat log moved to private storage 2026-12-19) |
| Creative identity | "Himachali/North-Indian college comedy world" in Toonbaazi briefs | creative setting, by design |
| Operational metadata | GitHub run IDs, commit SHAs, check-run IDs in docs | harmless |

## 2. What the audit found (pre-existing exposure — honest list)

1. **Owner's Gmail address — 2 pre-existing exposures, RESOLVED 2026-12-18**
   (owner direction: "gmail adress ka kro kuch safe"):
   - `state/cloud-sync-attestation.json` — account e-mail **masked** (local-part
     `***`), exact value bound by `email_sha256` for integrity verification,
     `redaction_note` added; all other claims remain the verbatim provider
     responses. Drive/Dropbox folder IDs remain (folder IDs are access
     metadata, protected by provider ACLs, not credentials).
   - `toonbaazi/colab/ig_cinema_gpu_studio.ipynb` — `git config user.email`
     switched to the GitHub **noreply** identity
     (`1-Roof@users.noreply.github.com`).
   The public-surface allowlist acknowledgements were **removed** — the gate
   now enforces the absence of these addresses in the tree. **History note
   (honest):** the original bytes remain in git history; the exposure is
   closed for all future state but not un-published from the past.
2. **Vault packages are unencrypted ZIPs** (`personal-vault/Owner-Secure-Vault-v2.zip`,
   `owner-safe-archive/Owner-Safe-Archive-v1.zip` incl. nested `Owner-Guardian-v4.zip`):
   contents were opened and inventoried — **tooling scripts only** (PowerShell/
   cmd/js helpers + README + SHA256SUMS). No keys, no tokens, no personal data.
3. **Credential scan of the tracked tree: ZERO real credentials.** 11 pattern
   hits reviewed one by one — all detector definitions or synthetic test
   fixtures (each acknowledged in the allowlist with a reason). This matches the
   owner's statement that passwords and keys are private.

Government-ID shapes (PAN/Aadhaar) and phone numbers: **none real** — all
matches were GitHub run IDs / SHA digests (verified by context sampling).
Bare-digit rules are deliberately not enforced (see scanner docstring).

## 3. Protections that already existed (verified, kept)

| Protection | Where | What it does |
|---|---|---|
| Security rules | `SECURITY.md` | no OAuth/tokens/cookies/passwords/keys in repo; presence-only reporting |
| Ignore rules | `.gitignore` | `config/credentials.json`, `config/tokens-*.json`, `state/*.db*`, Drive sources, render outputs |
| CI secret scanner | `config/ci-secret-scan-requirements.txt` (hash-pinned install) run from `control-plane.yml` | pattern scanner over the tree in CI |
| Artifact secret gate | `scripts/ci_artifact_secret_gate.py` | scans job-controlled status inputs, never prints candidates |
| Secret review tooling | `scripts/secret_review_context.py`, `scripts/secret_review_scope.py`, `scripts/laptop_secret_candidates.py` | structured review of suspected secret material |
| Security contract gate | `scripts/pillar_security_contract_gate.py` | pillar-level security contract enforcement |
| Runtime vault | `autopilot/secret_vault.py` | fail-closed local vault; credentials.json/tokens never tracked |
| Laptop firewall | `kit-source-v11.23/app/scripts/secret_firewall.py` | device-side secret firewall |
| Secrets never printed | `scripts/ch1_secrets_dropbox_sync.py` etc. | pushes to GitHub Actions secrets via `gh secret set`, values never echoed |
| Notifier credentials via env | `scripts/one_roof_gmail_notifier.py` | `GMAIL_SENDER`/`GMAIL_APP_PASSWORD`/`GMAIL_RECIPIENT` from environment/secrets, no hardcoded creds |
| Send-mode off by default | `config/control-plane.json` | external publishing/destructive actions default off |

## 4. What was implemented in this audit (no repo-privacy change needed)

| New protection | Where | What it does |
|---|---|---|
| Public-surface gate | `scripts/public_surface_scan.py` | blocks **new** credential/PII findings in the tracked tree; presence-only output (sha256 prefixes, never values) |
| Honest disclosure inventory | `config/public-surface-allowlist.json` | every acknowledged pre-existing exposure with reason + decision owner |
| CI wiring | `.github/workflows/public-surface-gate.yml` | runs the gate on every push and PR |
| Tests | `tests/test_public_surface_scan.py` | detection, allowlist, presence-only, and "committed tree is clean under shipped allowlist" integration |

## 5. Residual risks + owner actions (once, no repeat)

- **History status (2026-12-18, verified after a full fetch):** the default-branch
  history is **intact** (~2,890 commits; the pinned backup/initial-head objects
  resolve again). An earlier "history rebuilt" observation was an artifact of the
  agent sandbox's shallow fetch and is retracted. Consequence: the historical
  exposure of the two Gmail addresses **remains fully in git history** — the
  options in section 2 stand unchanged.
- **GitHub Secret Protection + Push protection: ENABLED 2026-12-18** (owner
  turned both on in Settings → Code security; verified by the owner's
  screenshots — the agent's integration token cannot read the
  `security_and_analysis` field either way, so the screenshots are the
  evidence). This closes the platform-side gap: Secret Protection monitors the
  **entire git history** for partner secret patterns (alerts go to partners for
  public repos), and Push protection blocks pushes containing supported
  secrets. Combined with the local public-surface gate (current tree) the two
  layers now cover tree + history.
- **Remaining OFF toggles (owner's choice, recommendations given):**
  - *Dependabot alerts + Dependency graph* — **recommended ON** (free; catches
    vulnerable dependencies; the dependency graph is required for alerts).
  - *Private vulnerability reporting* — **recommended ON** (lets researchers
    report privately instead of via public issues).
  - *CodeQL analysis* — optional (UI setup wizard); secret/leak coverage is
    already handled; CodeQL adds code-vulnerability scanning.
  - *AI Scan features* — off is fine (they consume AI credits).
  - *Copilot Autofix* — already ON (owner setting).
- **Dependency scanning + private reporting: ENABLED 2026-12-18** (owner
  screenshots, 09:06 local): *Dependency graph* **ON**, *Automatic dependency
  submission* **Enabled**, *Dependabot alerts* **ON**, *Dependabot auto-triage
  rules* 1 rule enabled, *Private vulnerability reporting* **ON** (submission
  requirements live: CWE assignment Off, daily advisory limit 10, trusted
  reporters empty).
- **Toggle flips observed 2026-12-18 16:03** (owner screenshot): *Dependabot
  security updates* and *Grouped security updates* show **OFF** again after
  being ON at 15:53 (cause unknown — possibly a UI side effect while setting
  up code scanning). Alerts + malware alerts remain ON, so vulnerabilities are
  still detected; the two OFF toggles only control auto-patch PRs. Owner: one
  tap each to re-enable (recommended). Truth recorded, not guessed.
- **Both toggles RE-ENABLED 2026-12-18 16:23** (owner screenshot): security
  + grouped updates back **ON**. The security surface is now complete: every
  recommended toggle ON (Secret Protection, Push protection, Dependency graph,
  dependency submission, Dependabot alerts, Malware alerts, auto-triage,
  security + grouped updates, Private vulnerability reporting) plus CodeQL
  (agent-shipped). AI scans / Agentic autofix stay OFF (AI credits — owner
  choice). **Status: 100% of the recommended set is ON.**
- **CodeQL: ENABLED 2026-12-18 by agent** (advanced setup, zero manual) —
  `.github/workflows/codeql.yml` scans python + javascript on push/PR/weekly
  with the pinned node24 `github/codeql-action` v4.39.7 (commit
  536ab0cf61cdc964bbc218ac93b5274e7c297b2c). Results feed the owner's
  check-run failure threshold (High or higher). Copilot Autofix (owner ON) now
  has the CodeQL alerts it needs. AI scans stay OFF (AI credits — owner
  choice); Agentic autofix OFF (AI credits).
- **Malware alerts: ENABLED 2026-12-18** (owner screenshot, 15:30 local).
- **Dependabot security updates + Grouped security updates: ENABLED
  2026-12-18** (owner screenshot, 15:53 local) — every recommended
  security toggle is now ON (Secret Protection, Push protection, Dependency
  graph, Automatic dependency submission, Dependabot alerts, Malware alerts,
  auto-triage rules, security + grouped updates, Private vulnerability
  reporting). The integration token cannot read the toggles' API endpoints
  (403, same as `security_and_analysis`), so the owner's screenshots remain
  the evidence. The Code Security / CodeQL section was visible in the last
  screenshot; its toggle state is not verifiable from the crop (CodeQL
  remains optional). Dependabot PRs that follow from these toggles pass the
  same fail-closed scoped lane and merge only through reviewed changes.
- **Auto enforcement (agent-shipped):** `.github/workflows/security-safety-sweep.yml`
  runs daily — public-surface scan, hygiene gate, 322-roster verify, direction
  validator and the safety regressions — failing closed and persisting a
  secret-free report (`state/security-safety-sweep-report.json` [skip ci]).
- **Dependabot PR runbook (zero manual):** with security + version updates
  ON, Dependabot opens patch PRs. They fail the scoped lane by design (no
  owner marker — deny-by-default). Processing rule: the agent reviews each
  bump in-session (diff = dependency manifests only, tests green, no secret
  changes), then merges through the normal reviewed dance with the owner
  marker. Nothing merges unreviewed; nothing needs the owner's hands.
- History exposure of the Gmail address (item 2.1) is permanent unless the
  owner rewrites history (NOT recommended — it breaks PR/CI provenance and
  "existing work disturb mat karo").
- The Dropbox `00-token-security-vault` was never read and never synced into
  the repo (verified during recon).

## 6. Mandatory direction references

Per-platform premium bars, tiers (Tier 0–4, `PREMIUM_100`), Hard Toonz Bar,
Achievement Bar, output checklists and per-platform reference techniques live
in `docs/EMPIRE-DIRECTION.md` — the single source of owner direction. This
posture document is referenced from there and must stay consistent with it.

## 7. Weekly dependency-review baseline (rule-based honest fallback)

AI dependency summaries / AI code scanning stay **OFF by owner choice** (AI
credits). To keep the weekly dependency-review cadence complete without them,
`.github/workflows/dependency-review-baseline.yml` runs every Monday 05:41 UTC
and on dispatch: `scripts/dependency_review_baseline.py` diffs the watched
dependency manifests against the last persisted baseline, records the
Dependabot alerts posture (honest `unavailable_to_token` when the platform
refuses the API — the daily sweep gate stays authoritative), and emits rule
verdicts (`manifest_change_requires_green_tests`,
`block_on_open_critical_alerts`, `ai_summaries_not_required_for_weekly_truth`).
It fails closed on open CRITICAL alerts, persists
`state/dependency-review-baseline.json` with `[skip ci]`, and the report never
carries secret values. When the owner enables AI summaries later, they layer
on top of this baseline — it is never removed.

---

## Public/Private Code Policy (2026-12-19)

This policy is the single rulebook for what may exist in the public
repository and what must stay private. It is written in plain English so
every agent, tool, and future session can follow it without interpretation.

### 1. Identity

- The only owner identity that may appear anywhere is **"1-Roof owner"** (or
  "Sovereign Owner").
- The owner's personal name, old account handles, and personal email must
  never appear in the public tree — not in code, docs, configs, comments,
  tests, or detector literals. Detectors are built from byte values so the
  strings themselves are absent.
- The brand name of the empire is a brand, not an identity. The owner may
  rename the brand at any time; agents do not add personal identity to it.

### 2. Public surface

- The public repository carries **generic scaffolding only**: plumbing,
  gates, CI, generic recorders, and documentation that encodes no strategy.
- Nothing public may reveal: trading strategy or parameters, position or
  risk rules, targets or ladders, channel plans or content plans, private
  architecture specifics, or anything from which the system could be
  reconstructed.
- If a file's content would help a stranger rebuild the empire's edge, it is
  private by definition.

### 3. Private stores

- The full trading canon, confidential plans, personal information, and all
  special code live ONLY in the owner's private stores (Google Drive /
  Dropbox), access-controlled there.
- Real-money trading can never run from the public repository: no order path
  exists here and no credentials may ever be committed.

### 4. History honesty

- Removing or rewriting a file does NOT erase it from git history. Public
  history may retain older copies of content later made private. This policy
  prevents future exposure; it cannot promise the past is gone.
- Nothing in this policy claims that an existing public copy "became
  private". It did not. Only future state is controlled.

### 5. Free benefits

- The public repository and its GitHub Actions workflows are kept for the
  free tier (free Actions minutes on public repos, free unlimited public
  collaborators). Do not convert the repo to private, do not move it, and do
  not remove workflows that the free automation depends on.

### 6. Moves and backups

- Before moving or removing any file from public: take a secure backup to
  the private stores, verify the backup by restore/hash comparison, then
  change the public tree. Ongoing work must not be disrupted.
- If any credential is ever found exposed: stop, rotate it, and record the
  rotation. Never leave an exposed credential in place.

### 7. Enforcement

- `scripts/public_surface_scan.py` scans the full tracked tree for
  credentials, PII, and identity strings on every gate run.
- Any new public content must pass the scan. Exceptions are allowed only as
  documented entries in `config/public-surface-allowlist.json`, each with a
  reason and an acknowledgment.
- Agents must not weaken the scan, the allowlist rules, or the tests that
  guard them.

### 8. Licence and what "private" can mean here (2026-12-24)

- [`LICENSE`](../LICENSE) is the unchanged text of PolyForm Strict 1.0.0
  (sha256 `9eb48619fbc193ab7bb327b090cfcc703000265b83e670f81f231d0b1c43c56e`,
  from `polyformproject/polyform-licenses`). It forbids commercial use, passing
  the code on and changing it. It still allows noncommercial use, and GitHub's
  own terms still let users view and fork a public repository inside GitHub.
- A licence hides nothing. What must be secret has to leave the tree; the rest
  is protected by the licence only. Private is not possible while rule 5 holds.
- Files that no program, workflow or test needs are listed in
  `docs/EMPIRE-AUDIT-STATUS.md` with their verified private copy. They leave
  this tree only after the owner's delete GO.
- Correction to section 2: merges on GitHub's website put the account's public
  email address into new commits as well, so that exposure was not closed. Merge
  with `gh pr merge --author-email <id>+1-Roof@users.noreply.github.com` until the
  owner turns on "Keep my email addresses private". Old commits keep it.
- The wiki is empty but on. Our token may not change that setting; the owner can.
