# GSD Core — vendored install (Run 40)

Upstream: gsd-build/get-shit-done (MIT), tarball `main` downloaded 2026-12-25.
Vendored payload (upstream installer layout, minus tests/sdk/docs/.changeset):
`agents/` (33), `commands/` (67), `get-shit-done/` (299 templates/workflows),
`hooks/` (15), `bin/` (3) + upstream `LICENSE`.
Usage: prompts in `commands/`/`agents/` are executed by the agent in-session;
project state lives in repo-root `.planning/` (see `STATE.md`).
Update path: re-download tarball, replace payload dirs, re-pin validator lists.
