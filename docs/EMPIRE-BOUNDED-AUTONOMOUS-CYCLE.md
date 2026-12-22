# Empire bounded autonomous cycle

## What runs

`.github/workflows/empire-agent-dispatch.yml` requests a best-effort GitHub Actions
schedule every 30 minutes and also supports a manual dispatch. One run executes
the existing bounded local dispatch checks, then asks the configured **free-only**
provider chain for one short priority/handoff recommendation tied to one of the
99 owner-assigned responsibility records. The output is validated and uploaded
with the local dispatch receipt as a 30-day workflow artifact.

## What it can and cannot do

- The model may recommend one next step. It cannot execute the recommendation.
- Workflow credentials are limited to model inference; this workflow has read-only
  repository and Models permissions. It cannot publish, deploy, merge, delete,
  spend money, or grant permissions.
- A missing or unavailable provider produces an explicit no-recommendation result;
  it does not invent a model answer. The artifact records the provider trail and
  whether a recommendation passed schema validation.
- Owner-assigned roles remain accountability labels, not 99 live workers. The
  dispatch's `agent_workers_verified` remains zero unless independent workers are
  actually verified by separate evidence.
- GitHub Actions is ephemeral, best-effort scheduled compute. Schedules can be
  delayed, skipped, disabled, or quota-limited. A 30-minute cron is not a 24/7
  process, uptime SLA, or guarantee that every interval ran. No always-on runtime
  is claimed, and no paid host is added.
- Artifacts provide bounded handoff history for 30 days; they are not durable
  memory, a database, or proof of continuous operation.

## Verification

Run locally with `python -B scripts/empire_agent_dispatch_cycle.py`. The command writes a
cycle receipt under `state/` and returns nonzero when no model can answer or the
model output fails validation. The local checks still run first. A successful
GitHub workflow run is needed to prove the scheduled environment actually
executed this workflow; a cron definition alone is not runtime evidence.
