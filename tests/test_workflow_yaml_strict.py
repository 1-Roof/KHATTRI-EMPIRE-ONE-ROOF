"""tests/test_workflow_yaml_strict.py — STRICT workflow YAML gate (2026-12-21).

Root cause learned: a security sweep inserted `persist-credentials: false` /
`fetch-depth: 0` as a SECOND `with:` key on the cache-restore step in 3
workflows. PyYAML silently accepts duplicate keys (last wins, clobbering the
first block) but GitHub Actions REJECTS the file at load -> 0s 'workflow file
issue' red runs. This gate FAILS any workflow with duplicate mapping keys so
that class of corruption can never ship silently again.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parent.parent / '.github' / 'workflows'


class _StrictLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate mapping keys."""


def _no_duplicates(loader: yaml.SafeLoader, node: yaml.MappingNode, deep=False):
    keys = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if isinstance(key, (list, dict)):
            key = str(key)  # unhashable-safe
        if key in keys:
            raise yaml.constructor.ConstructorError(
                None, None, f'duplicate mapping key: {key!r}', key_node.start_mark)
        keys.add(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep=deep)


_StrictLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _no_duplicates)


def _workflow_files() -> list[Path]:
    return sorted(WORKFLOWS.glob('*.yml')) + sorted(WORKFLOWS.glob('*.yaml'))


def test_workflow_dir_not_empty():
    assert len(_workflow_files()) >= 10


@pytest.mark.parametrize('path', _workflow_files(), ids=lambda p: p.name)
def test_workflow_parses_strict_no_duplicate_keys(path: Path):
    text = path.read_text(encoding='utf-8')
    yaml.load(text, Loader=_StrictLoader)  # raises on duplicate keys


@pytest.mark.parametrize('path', _workflow_files(), ids=lambda p: p.name)
def test_workflow_has_no_stray_second_with_block(path: Path):
    """The exact corruption pattern: a step-level second `with:` line.

    A valid step has at most one `with:` at its own indent under `uses:`/`name:`.
    """
    lines = path.read_text(encoding='utf-8').splitlines()
    step_indent = None
    seen_with = False
    for line in lines:
        stripped = line.strip()
        indent = len(line) - len(line.lstrip())
        if stripped.startswith('- '):
            step_indent = indent
            seen_with = False
        elif step_indent is not None and indent > step_indent:
            if stripped == 'with:':
                assert not seen_with, f'{path.name}: duplicate with: block at {line!r}'
                seen_with = True
            elif stripped and not stripped.startswith('#'):
                if stripped.split(':')[0] not in (
                        'with', 'uses', 'name', 'run', 'env', 'id', 'if',
                        'continue-on-error', 'timeout-minutes', 'working-directory',
                        'shell', 'with'.split()[0]):
                    pass
        elif stripped and indent <= (step_indent or 0):
            step_indent = None
            seen_with = False
