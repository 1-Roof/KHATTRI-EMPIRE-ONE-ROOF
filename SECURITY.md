# Security Policy

## Reporting a vulnerability

Please report security issues privately through GitHub: open the **Security** tab of this repository and choose **Report a vulnerability**. Do not open a public issue, and do not include credentials or personal data in your report.

Describe the affected file or workflow, the steps to reproduce the problem, and its impact. Reports are handled on a best-effort basis; no response time is guaranteed.

## Scope

Only the current `main` branch is supported. Older commits, branches and artifacts receive no fixes.

## Handling of credentials

- Credentials are never stored in this repository. Workflows read them from encrypted GitHub Actions secrets with the least access they need.
- Logs and reports state only whether a credential is present, never its value.
- A credential that may have been exposed is revoked first, then replaced, and the related logs are reviewed.

## Dependencies

Third-party actions are pinned to full commit hashes. Dependency and code scanning alerts are reviewed and fixed when a corrected version is available.
