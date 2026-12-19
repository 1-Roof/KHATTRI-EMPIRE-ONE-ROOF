# Multi-Agent Validation Bar (Generic Architecture)

> Generic software-architecture summary of multi-agent decision systems.
> No strategy, parameters, or market values here — those live in private
> systems. This document is safe, ordinary engineering documentation.

## The bar a serious multi-agent decision system is measured against

1. **Department separation** — data collection, research, strategy, backtest,
   validation, risk, execution (paper or real) and monitoring are separate
   components with separate owners. No component grades its own homework.
2. **Quorum gates** — a candidate advances only when a high threshold of
   independent reviewers approve (e.g. "at least N of M"). The gate is
   fail-closed: missing, malformed or partial reviews never count as approval.
3. **Risk veto** — the risk component can block any candidate regardless of
   how many other reviewers approved it.
4. **Rejection discipline** — most candidates *should* die at the gates.
   Count and report rejections; a system that approves everything is broken.
5. **Regime awareness** — behaviour adapts to changing conditions (quiet vs
   stressed regimes), and the system is allowed to change its hypothesis.
6. **Refuse to work** — when reviewers disagree, the correct output is "no
   action", never a coin flip.
7. **Human GO at deployment** — automation may prepare and prove everything,
   but the deployment switch stays with the owner.

## Where this repo implements it

- `scripts/trading_paper_desk.py` — generic fail-closed tallies: `quorum_ok`,
  `risk_veto`, `candidates_rejected`, `doubling_milestone` counters on every
  session receipt, rolled up by `readiness_from_ledger`.
- `tests/test_trading_paper_desk_skillbar.py` — the quorum/veto/rejection
  contract: missing votes never pass, vetoes block, malformed input fails
  closed.
- `.claude/skills/council-five-views` — multi-view review process.
- The real-money lock and the owner-GO gate are enforced in the private
  trading module and its readiness counters.

## Honesty boundaries

- Tallies are not predictions. Approving quorum does not mean profit.
- Counters record what a session reported; they never invent numbers.
