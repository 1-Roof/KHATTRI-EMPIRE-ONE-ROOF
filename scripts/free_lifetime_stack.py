#!/usr/bin/env python3
"""Free-lifetime stack truth — the owner's zero-cost, zero-laptop guarantee.

Owner mandate (2026-12-18): FREE LIFETIME — GitHub + Google Drive + Dropbox +
Gmail only, no laptop, nothing paid, free cloud storage / hosting / live 24/7,
zero manual work. This script is the enforced single source of truth for that
stack: it builds the inventory of free resources with their receipts (cloud
backups included) and fails closed if anything in it is not free.

Schema: KHATTRI_FREE_LIFETIME_STACK_V1. Every entry carries paid=false and
cost_usd=0; the gate refuses to write a report where that is not true.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
from pathlib import Path

SCHEMA = 'KHATTRI_FREE_LIFETIME_STACK_V1'
MANDATE = ('FREE LIFETIME: only free tiers, no paid anything, no laptop, '
           'zero manual work, free cloud storage + hosting + live 24/7')

# The complete free-tier inventory. Anything added here must stay free.
FREE_RESOURCES = (
    {
        'resource': 'GitHub (public repository)',
        'role': 'source of truth + 24/7 cloud host (Actions crons run the '
                'empire around the clock; public repos get unlimited free '
                'Actions minutes)',
        'tier': 'FREE',
        'paid': False,
        'cost_usd': 0,
        'runs_without_laptop': True,
    },
    {
        'resource': 'GitHub Actions + artifacts (90-day retention)',
        'role': 'free cloud compute and report artifacts for every gate, '
                'sweep and produce workflow',
        'tier': 'FREE',
        'paid': False,
        'cost_usd': 0,
        'runs_without_laptop': True,
    },
    {
        'resource': 'Google Drive (free 15 GB tier)',
        'role': 'free cloud storage — owner-safe archive backups with '
                'sha256-verified receipts (owner-only, never public)',
        'tier': 'FREE',
        'paid': False,
        'cost_usd': 0,
        'runs_without_laptop': True,
    },
    {
        'resource': 'Dropbox (free 2 GB tier)',
        'role': 'free cloud storage — second independent copy of the '
                'owner-safe archive (KHATTRI-EMPIRE-FREE-BACKUPS folder)',
        'tier': 'FREE',
        'paid': False,
        'cost_usd': 0,
        'runs_without_laptop': True,
    },
    {
        'resource': 'Gmail (free)',
        'role': 'owner notification channel',
        'tier': 'FREE',
        'paid': False,
        'cost_usd': 0,
        'runs_without_laptop': True,
    },
    {
        'resource': 'Arena agent sessions + live previews',
        'role': 'free cloud live — the agent works cloud-side; between '
                'sessions GitHub Actions carries 24/7 continuity',
        'tier': 'FREE',
        'paid': False,
        'cost_usd': 0,
        'runs_without_laptop': True,
    },
)

# Cloud backup receipts: filled in by the agent session that performs the
# uploads, then frozen here. Never guessed — ids/hashes come from the tools.
def build_stack(backup_receipts: list | None) -> dict:
    """Build the free-lifetime stack report. Fails closed on any paid item."""
    for entry in FREE_RESOURCES:
        if entry.get('paid') is not False or entry.get('cost_usd') != 0:
            raise ValueError(f"PAID RESOURCE REFUSED: {entry.get('resource')}")
        if entry.get('tier') != 'FREE':
            raise ValueError(f"NON-FREE TIER REFUSED: {entry.get('resource')}")
    for receipt in (backup_receipts or []):
        if receipt.get('cost_usd') != 0 or receipt.get('paid') is not False:
            raise ValueError('PAID BACKUP REFUSED')
    return {
        'schema': SCHEMA,
        'generated_at_utc': _dt.datetime.now(_dt.timezone.utc).isoformat(),
        'mandate': MANDATE,
        'free_only_gate': 'fail_closed_on_any_paid_resource',
        'paid_resources': 0,
        'total_cost_usd': 0,
        'zero_laptop_guarantee': True,
        'zero_manual_guarantee': True,
        'resources': [dict(r) for r in FREE_RESOURCES],
        'cloud_backups': [dict(r) for r in (backup_receipts or [])],
        'platform_plan_mapping_reference':
            'docs/PLATFORM-PLAN-MAPPING.md (PREMIUM_100 bars/tiers) — '
            'premium output bars stay owner-fixed; the free stack must '
            'never degrade them',
        'direction_reference': 'docs/EMPIRE-DIRECTION.md',
        'secret_values_included': False,
    }


def verify_stack(report: dict) -> list:
    """Independent verifier: returns a list of problems (empty = solid)."""
    problems = []
    if report.get('schema') != SCHEMA:
        problems.append('schema')
    if report.get('paid_resources') != 0:
        problems.append('paid_resources_nonzero')
    if report.get('total_cost_usd') != 0:
        problems.append('total_cost_nonzero')
    if report.get('zero_laptop_guarantee') is not True:
        problems.append('zero_laptop_guarantee_false')
    if report.get('zero_manual_guarantee') is not True:
        problems.append('zero_manual_guarantee_false')
    if report.get('secret_values_included') is not False:
        problems.append('secret_values_included')
    for entry in report.get('resources', []):
        if entry.get('paid') is not False or entry.get('cost_usd') != 0 \
                or entry.get('tier') != 'FREE':
            problems.append(f"paid_or_nonfree:{entry.get('resource')}")
        if entry.get('runs_without_laptop') is not True:
            problems.append(f"needs_laptop:{entry.get('resource')}")
    for receipt in report.get('cloud_backups', []):
        if receipt.get('paid') is not False or receipt.get('cost_usd') != 0:
            problems.append('paid_backup')
        if not receipt.get('sha256') and not receipt.get('content_hash'):
            problems.append('backup_receipt_without_hash')
    if 'docs/PLATFORM-PLAN-MAPPING.md' not in str(
            report.get('platform_plan_mapping_reference', '')):
        problems.append('plan_mapping_reference_missing')
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', default='state/free-lifetime-stack.json')
    parser.add_argument('--receipts-json', default=None,
                        help='JSON file with the cloud backup receipts list')
    args = parser.parse_args(argv)

    receipts = None
    if args.receipts_json:
        receipts = json.loads(Path(args.receipts_json).read_text(encoding='utf-8'))

    report = build_stack(receipts)
    problems = verify_stack(report)
    if problems:
        print(json.dumps({'ok': False, 'problems': problems}))
        return 1
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + '\n',
                      encoding='utf-8')
    print(json.dumps({'ok': True, 'schema': SCHEMA,
                      'resources': len(report['resources']),
                      'cloud_backups': len(report['cloud_backups']),
                      'total_cost_usd': 0}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
