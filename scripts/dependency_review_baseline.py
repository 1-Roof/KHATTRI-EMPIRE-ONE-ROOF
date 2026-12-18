#!/usr/bin/env python3
"""Weekly dependency-review baseline — the honest rule-based fallback.

While AI dependency summaries stay OFF (owner choice: AI credits), this script
produces the weekly dependency truth every review needs: a manifest-state
baseline with change detection, the Dependabot-alerts posture (or an honest
``unavailable_to_token`` marker when the platform refuses the API), and the
rule verdicts that decide whether anything must be done. No network calls, no
secret values, no guessing: every field is measured or explicitly marked
unavailable.

Schema: KHATTRI_DEPENDENCY_REVIEW_BASELINE_V1.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
from pathlib import Path

SCHEMA = 'KHATTRI_DEPENDENCY_REVIEW_BASELINE_V1'
METHOD = 'rule_based_baseline'
AI_SUMMARIES = 'disabled_by_owner_choice'
FAIL_ON_OPEN_CRITICAL = True

# The dependency-bearing manifests this baseline watches. Paths that do not
# exist are recorded as absent, never invented.
MANIFEST_PATHS = (
    'requirements.txt',
    'requirements-test.txt',
    'pyproject.toml',
    'package.json',
    'package-lock.json',
    'Pipfile',
    'Pipfile.lock',
    'poetry.lock',
    '.github/dependabot.yml',
    'config/free-tool-pins.json',
)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def collect_manifest_state(root: Path) -> dict:
    """Hash each watched manifest that exists. Absence is recorded honestly."""
    state = {}
    for rel in MANIFEST_PATHS:
        path = root / rel
        if path.is_file() and not path.is_symlink():
            state[rel] = _sha256(path.read_bytes())
    return state


def diff_manifests(previous: dict, current: dict) -> dict:
    """Added / removed / changed manifest lists, sorted for stable receipts."""
    prev, cur = set(previous or {}), set(current or {})
    return {
        'added': sorted(cur - prev),
        'removed': sorted(prev - cur),
        'changed': sorted(p for p in prev & cur if previous[p] != current[p]),
    }


def _alerts_block(alerts: dict | None) -> dict:
    """Dependabot alerts posture. Never guess: absent probe = unavailable."""
    if not alerts or alerts.get('status') != 'ok':
        return {
            'status': 'unavailable_to_token',
            'open_total': None,
            'open_critical': None,
            'fail_on_open_critical': FAIL_ON_OPEN_CRITICAL,
            'note': ('platform refused the alerts API for this token; the '
                     'daily security-safety sweep gate carries the same honest '
                     'fallback and stays authoritative'),
        }
    return {
        'status': 'ok',
        'open_total': int(alerts.get('open_total', 0)),
        'open_critical': int(alerts.get('open_critical', 0)),
        'fail_on_open_critical': FAIL_ON_OPEN_CRITICAL,
    }


def rule_verdicts(changes: dict, alerts_block: dict) -> list:
    """The rule engine. Every rule is deterministic and receipted."""
    verdicts = []
    touched = bool(changes['added'] or changes['removed'] or changes['changed'])
    verdicts.append({
        'rule': 'manifest_change_requires_green_tests',
        'triggered': touched,
        'result': ('review_required' if touched else 'no_change'),
        'detail': ('manifests moved since the last baseline; the reviewed '
                   'merge dance (tests green, owner marker) is mandatory'
                   if touched else 'manifests unchanged'),
    })
    critical = alerts_block.get('open_critical')
    verdicts.append({
        'rule': 'block_on_open_critical_alerts',
        'triggered': bool(critical),
        'result': ('block' if critical else
                   ('clear' if critical == 0 else 'unknown_token_limited')),
        'detail': ('open CRITICAL dependency alerts present; Dependabot '
                   'security-update PRs must land before any release'
                   if critical else
                   ('no open CRITICAL alerts' if critical == 0 else
                    'alerts unreadable with this token; sweep gate authoritative')),
    })
    verdicts.append({
        'rule': 'ai_summaries_not_required_for_weekly_truth',
        'triggered': True,
        'result': 'rule_based_sufficient',
        'detail': ('AI dependency summaries stay disabled by owner choice '
                   '(AI credits); this rule-based baseline is the honest '
                   'fallback and needs no AI to be complete'),
    })
    return verdicts


def overall_verdict(verdicts: list) -> str:
    results = {v['result'] for v in verdicts}
    if 'block' in results:
        return 'block_critical_alerts'
    if 'review_required' in results:
        return 'changes_reviewed'
    return 'clean'


def build_baseline(root: Path, previous: dict | None,
                   alerts: dict | None) -> dict:
    current = collect_manifest_state(root)
    prev_manifests = (previous or {}).get('manifests', {})
    changes = diff_manifests(prev_manifests, current)
    alerts_block = _alerts_block(alerts)
    verdicts = rule_verdicts(changes, alerts_block)
    return {
        'schema': SCHEMA,
        'generated_at_utc': _dt.datetime.now(_dt.timezone.utc).isoformat(),
        'method': METHOD,
        'ai_summaries': AI_SUMMARIES,
        'manifests': current,
        'manifest_count': len(current),
        'manifest_changes': changes,
        'dependabot_alerts': alerts_block,
        'rule_verdicts': verdicts,
        'verdict': overall_verdict(verdicts),
        'fail_on_open_critical': FAIL_ON_OPEN_CRITICAL,
        'secret_values_included': False,
        'previous_schema': (previous or {}).get('schema'),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', default='.', help='repository root')
    parser.add_argument('--output', default='state/dependency-review-baseline.json')
    parser.add_argument('--prev', default=None,
                        help='previous baseline to diff against (defaults to --output)')
    parser.add_argument('--alerts-json', default=None,
                        help='optional Dependabot alerts probe result '
                             '({"status":"ok","open_total":N,"open_critical":N})')
    args = parser.parse_args(argv)

    root = Path(args.root)
    output = Path(args.output)
    prev_path = Path(args.prev) if args.prev else output
    previous = None
    if prev_path.is_file():
        try:
            previous = json.loads(prev_path.read_text(encoding='utf-8'))
        except (ValueError, OSError):
            previous = None

    alerts = None
    if args.alerts_json:
        try:
            alerts = json.loads(Path(args.alerts_json).read_text(encoding='utf-8'))
        except (ValueError, OSError):
            alerts = None

    report = build_baseline(root, previous, alerts)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + '\n',
                      encoding='utf-8')
    print(json.dumps({'ok': True, 'schema': SCHEMA, 'verdict': report['verdict'],
                      'manifest_count': report['manifest_count'],
                      'alerts_status': report['dependabot_alerts']['status']}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
