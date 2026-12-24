# Public Repository Security Policy

This policy defines what may appear in this public repository and how it is protected. To report a vulnerability, see [SECURITY.md](../SECURITY.md).

## 1. Principles

- The repository is public. Everything committed to it must be treated as permanently visible.
- Only material that is needed for public automation belongs here. Working data is kept in private storage.
- A licence restricts use; it does not provide confidentiality.

## 2. Content that must never be committed

- Passwords, API keys, access or refresh tokens, cookies and private keys.
- Personal data, including private email addresses, telephone numbers, postal addresses and identity documents.
- Links that grant access to private storage.

## 3. Controls

| Control | Purpose |
|---|---|
| Encrypted GitHub Actions secrets | Supply credentials to workflows at run time |
| `scripts/public_surface_scan.py` | Checks tracked files for credentials and personal data |
| Automated secret scanning in continuous integration | Checks changes for known credential formats |
| Code scanning and dependency alerts | Identify vulnerable code and packages |
| Actions pinned to full commit hashes | Prevent unreviewed changes to third-party actions |
| Publishing disabled by default | Prevents release without the owner's approval |

Exceptions to the scan must be recorded in `config/public-surface-allowlist.json` with a reason. The scan and its tests must not be weakened to allow new content.

## 4. Logs and artifacts

Workflow logs and artifacts of a public repository can be read by others. They must contain no credentials, personal data or private links. Reports state only whether a credential is present.

## 5. Removal of content

Content is removed only after a private backup has been verified by a restore and hash comparison, and after the owner has approved the removal. Removing a file or rewriting history does not withdraw copies that others may already hold.

## 6. Incident response

1. Revoke the affected credential.
2. Issue a replacement with the least access required.
3. Review the related logs and access records.
4. Correct the cause and add a check that prevents recurrence.

## 7. Licence

The repository is licensed under the [PolyForm Strict License 1.0.0](../LICENSE). It permits noncommercial use only and does not permit distribution or changes. GitHub's terms separately allow users to view and fork public repositories on GitHub. Third-party material is listed in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
