# Jarvis phone-app recovery + plugin inventory — investigation (2026-12-13)

Read-only investigation. **No destructive change performed** (per owner instruction).

## 1. "Jarvis" identity found

- **JARVIS AI (Google connection):** Gmail security alert, 2026-11-09 09:33 UTC —
  "You allowed JARVIS AI access to some of your Google Account data"
  (`praveenkhattri51296@gmail.com`). This is the only JARVIS AI record in the
  mailbox (searched incl. spam/trash, `search_scope.complete=true`).
  Connection-management link (from the alert, owner-only):
  `https://myaccount.google.com/connections/overview/AUKa-R4icy5aBW8pV6KR_nFzjuz54y82rkNmUBrpP87ChK2ZPpRK_Qhe4Nm-olpLk-H8S5sVlq6zYP1eOIvtLiYawpA`
  → recovery/re-install path = open that page (signed in), read the app's
  listed website, reinstall from there. Sandbox cannot open account UI (login wall).
- **Repo-side Jarvis = retired family** (registry `retired_families`: babloo,
  jarvis, dark_channel, cloud_autopilot, ecosystem_lock, panel_vault, auto_publish,
  render_queue, short_from_long, tool_scout — "wapas nahi ayengi", AGENTS.md).
  `jarvis` is a FORBIDDEN_NAME in `scripts/scoped_pr_validation.py`,
  `scripts/protected_checkout_scope.py` and control-plane hygiene
  (trading|finance|money|bank|jarvis). `config/retention-policy.json` line 43
  keeps `jarvis` retired. No `jarvis-offline.yml` exists in `.github/workflows/`
  (only a historical label in `config/pipeline-registry.json`).

## 2. Recovery candidates and their state

| Item | Where | State |
|---|---|---|
| `JARVIS-PATCH.zip` (1,335,923 B, MD5 5b9965a4…,334 members) | Google Drive, active | **DO NOT INSPECT** — `docs/SECRET-REVIEW-2026-11-13.md` marks it `BLOCKED_UNAUTHORIZED_SCOPE` ("must not be inspected or rescanned"). A bounded, non-executing ZIP-directory listing was already done in PR218 (`docs/PR218-LEGACY-BRIDGE-BOUNDARY.md`):334 members,16 sensitive-name entries excluded,106 Python candidates,1 member (`scripts/immutable_media.py`) statically reviewed as design reference only. The generated `reports/pr218-jarvis-member-inventory.json` is CI scan input and is **not** committed to the repo. |
| `JARVIS-BRAIN` bundle | Google Drive trash (trashed 2026-11-12) | **Not found in trash now** (`name contains 'JARVIS' and trashed=true` → 0 files; active search → only JARVIS-PATCH.zip). Likely hit Drive's30-day auto-delete (~2026-12-12). No copy in Dropbox (filename+content search), GitHub (only repo = KHATTRI-EMPIRE-ONE-ROOF; `money-trading-bot-` =403), or local checkout. **Recovery from accessible sources: not possible.** |
| Old cloud Jarvis workspaces + Vault V1 | Drive | Already "recoverably retired" (docs/IMPLEMENTATION-STATUS.md) — same trash-purge exposure as above; not present now. |
| `PERSIST.zip` (kernel/journal/supervisor/memo), mirror zips with "bridge/installer material" | `MIXED-RECOVERY-HOLD-MANIFEST.txt` inventory | Unreviewed mixed archives, preserved, **not extracted** (PR218 boundary). Any phone-app payload would live here — extraction needs explicit owner confirmation (destructive-adjacent). |
| Phone-app artifacts (apk/android/mobile) | Drive/Dropbox/repo/GitHub | **Zero** matches. Repo phone assets = kit `live-status.html` + `manifest.json` (PWA, "No second phone app is needed" — PR218). |

## 3. Plugin inventory (verified)

- **Runtime repo plugins: none — disabled by design.**
  `config/master-control-panel.json`: `plugins_enabled_by_default: false`.
  `config/one-roof-extension-hooks.json`: "There is no plugin loader, active
  plugin, remote code execution, or automatic activation."
  `config/supreme-v1-architecture-map.json`: "plugins are disabled and cloud
  writes are not wired."
- **CI plugins:** pinned `detect-secrets`1.5.0 line-plugin set for the artifact
  secret gate (reviewed plugin set + positive control, per SECRET-REVIEW);
  pytest plugin autoload/cache disabled in CI runs.
- **Jarvis plugin/module inventory:** only the PR218 bounded member listing
  above (not persisted in repo). No further inspection allowed (scope block).
- No plugin inventory exists for the Google-connected JARVIS AI app (its
  internals are third-party; only the owner's Google Account connection page
  can show granted scopes).

## 4. What needs the owner (cannot be done from sandbox)

1. Open the Google connections link above → confirm JARVIS AI connection still
   exists, read app name/website → reinstall on phone from the official site.
2. If the goal is recovering Jarvis *code* from `JARVIS-PATCH.zip` /
   `PERSIST.zip`: explicit confirmation required (scope block + unreviewed
   archives). Nothing will be extracted or executed without it.
3. If "plugin inventory" meant a different system (e.g. a specific app's
   plugins), name it and the inventory will be built the same verified way.
