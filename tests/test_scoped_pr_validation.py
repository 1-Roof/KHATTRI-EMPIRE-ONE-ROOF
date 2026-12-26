"""Synthetic fixtures for the separate, non-protected PR validation lane."""
import base64
import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import owner_validation_authorization as full_auth
from scripts import protected_checkout_scope as scope
from scripts import scoped_pr_validation as scoped

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / '.github/workflows/control-plane.yml'

# Exact changed-file set from merged PR #391; these become eligible for the
# restricted shallow/sparse PR lane, not for privileged execution or publishing.
PR391_SCOPED_PATHS = frozenset({
    '.github/workflows/ch1-daily-produce.yml',
    '.github/workflows/ch3-daily-produce.yml',
    'config/ch3-voice-identity.json',
    'config/owner-voice-theme-preferences.json',
    'scripts/ch1_daily_autopilot.py',
    'scripts/ch1_voiceover.py',
    'scripts/ch1_youtube_publish.py',
    'scripts/ch3_asset_render_engine.py',
    'scripts/ch3_youtube_publish.py',
    'scripts/empire_studio_assets.py',
    'scripts/git_persist_state.py',
    'scripts/owner_voice_theme_heal.py',
    'tests/test_ch1_daily_autopilot.py',
    'tests/test_ch1_voiceover.py',
    'tests/test_ch1_youtube_publish.py',
    'tests/test_ch3_asset_render_engine.py',
    'tests/test_ch3_decision_engine.py',
    'tests/test_ch3_live_feed_and_publish.py',
    'tests/test_ch3_quality_gate.py',
    'tests/test_cross_channel_quality_and_dedup.py',
    'tests/test_git_persist_state.py',
    'tests/test_owner_voice_theme_heal.py',
    'tests/test_owner_voice_theme_preference_proposal.py',
})


def bootstrap_identity():
    return scoped.Identity(
        scoped.BOOTSTRAP_PR, scoped.BOOTSTRAP_BRANCH, scoped.BOOTSTRAP_BASE,
        'a' * 40, 'b' * 40, 'pull_request',
    )


def standard_identity(number=75, event_name='pull_request'):
    base = 'c' * 40
    workflow_sha = base if event_name == 'pull_request_target' else 'b' * 40
    return scoped.Identity(number, 'arena/standard-branch', base, 'a' * 40, workflow_sha, event_name)


def pr_base_fields(identity):
    return {
        'number': identity.number, 'state': 'OPEN', 'isCrossRepository': False,
        'baseRefOid': identity.base, 'headRefOid': identity.head,
        'baseRefName': 'main', 'headRefName': identity.branch,
        'baseRepository': {'nameWithOwner': scoped.REPOSITORY},
        'headRepository': {'nameWithOwner': scoped.REPOSITORY},
        'baseRef': {'target': {'__typename': 'Commit', 'oid': identity.base}},
        'headRef': {'target': {'__typename': 'Commit', 'oid': identity.head}},
    }


def files_page(identity, nodes, *, total=None, has_next=False, end_cursor=None, changed_files=None):
    count = len(nodes) if total is None else total
    pr = pr_base_fields(identity)
    pr['changedFiles'] = count if changed_files is None else changed_files
    pr['files'] = {
        'totalCount': count,
        'pageInfo': {'hasNextPage': has_next, 'endCursor': end_cursor},
        'nodes': nodes,
    }
    return {'data': {'repository': {'pullRequest': pr}}}


def comments_page(identity, nodes, *, total=None, has_next=False, end_cursor=None):
    count = len(nodes) if total is None else total
    pr = pr_base_fields(identity)
    pr['comments'] = {
        'totalCount': count,
        'pageInfo': {'hasNextPage': has_next, 'endCursor': end_cursor},
        'nodes': nodes,
    }
    return {'data': {'repository': {'pullRequest': pr}}}


def history_page(identity, oids, *, has_next=False, end_cursor=None):
    return {'data': {'repository': {
        'pullRequest': pr_base_fields(identity),
        'object': {
            '__typename': 'Commit', 'oid': identity.head,
            'history': {
                'pageInfo': {'hasNextPage': has_next, 'endCursor': end_cursor},
                'nodes': [{'oid': oid} for oid in oids],
            },
        },
    }}}


def owner_comment(identity, database_id=123):
    body = scoped.MARKER + '\n' + json.dumps(scoped.expected_document(identity), sort_keys=True)
    return {'databaseId': database_id, 'author': {'login': scoped.OWNER}, 'body': body}


def trees(base_mode='standard'):
    entries = [
        {'path': path, 'mode': '100644', 'type': 'blob',
         'sha': (scoped.TEST_SUPPORT_CATALOG_BLOB_SHA1 if path == scoped.TEST_SUPPORT_CATALOG
                 else hashlib.sha1(path.encode()).hexdigest())}
        for path in sorted(scoped.SCOPED_PATHS | scoped.EXCLUDED_PATHS)
    ]
    head = {'truncated': False, 'tree': copy.deepcopy(entries)}
    running = {'truncated': False, 'tree': copy.deepcopy(entries)}
    base = {'truncated': False, 'tree': copy.deepcopy(entries)}
    if base_mode == 'bootstrap':
        for row in base['tree']:
            if row['path'] in scoped.BOOTSTRAP_BASE_CONTROL_BLOBS:
                mode, kind, oid = scoped.BOOTSTRAP_BASE_CONTROL_BLOBS[row['path']]
                row['mode'], row['type'], row['sha'] = mode, kind, oid
    return head, running, base


def make_router(identity, file_pages, comment_pages, history_pages, head_tree, running_tree, base_tree):
    def fetch(path, _token, payload=None):
        if path == '/graphql':
            query = payload['query']
            cursor = payload['variables'].get('after')
            if 'files(first:100' in query:
                return copy.deepcopy(file_pages[cursor])
            if 'comments(first:100' in query:
                return copy.deepcopy(comment_pages[cursor])
            if 'history(first:100' in query:
                return copy.deepcopy(history_pages[cursor])
            raise AssertionError('unexpected query')
        if identity.head in path:
            return copy.deepcopy(head_tree)
        if identity.workflow_sha in path:
            return copy.deepcopy(running_tree)
        if identity.base in path:
            return copy.deepcopy(base_tree)
        raise AssertionError('unexpected path: ' + path)
    return fetch


def event(identity):
    return {
        'number': identity.number, 'repository': {'full_name': scoped.REPOSITORY},
        'pull_request': {
            'number': identity.number, 'state': 'open',
            'head': {'sha': identity.head, 'ref': identity.branch,
                     'repo': {'full_name': scoped.REPOSITORY}},
            'base': {'sha': identity.base, 'ref': 'main',
                     'repo': {'full_name': scoped.REPOSITORY}},
        },
    }


class ScopedMetadataTests(unittest.TestCase):
    def setUp(self):
        self.identity = bootstrap_identity()
        self.standard = standard_identity()
        self.head_tree, self.running_tree, self.base_tree = trees('bootstrap')
        self.std_head, self.std_running, self.std_base = trees('standard')

    def test_pr391_paths_are_explicitly_in_scoped_checkout_allowlist(self):
        self.assertEqual(len(PR391_SCOPED_PATHS), 23)
        self.assertLessEqual(PR391_SCOPED_PATHS, scoped.SCOPED_PATHS)
        self.assertTrue(PR391_SCOPED_PATHS.isdisjoint(scoped.EXCLUDED_PATHS))
        catalog = json.loads((ROOT / scoped.TEST_SUPPORT_CATALOG).read_text(encoding='utf-8'))
        self.assertEqual(catalog['schema'], 'SCOPED_PR_TEST_SUPPORT_V1')
        self.assertEqual(set(catalog['paths']), scoped.TEST_SUPPORT_PATHS)
        self.assertLessEqual(len(scoped.TEST_SUPPORT_PATHS), 192)
        self.assertTrue(scoped.TEST_SUPPORT_PATHS.isdisjoint(scoped.EXCLUDED_PATHS))
        self.assertTrue(scoped.TEST_SUPPORT_PATHS <= scoped.CONTROL_PATHS)
        self.assertTrue(scoped.TEST_SUPPORT_PATHS.isdisjoint(scoped.BOOTSTRAP_ALLOWED_CHANGES))
        for relative in scoped.TEST_SUPPORT_PATHS:
            with self.subTest(support_path=relative):
                candidate = ROOT / relative
                self.assertTrue(candidate.is_file())
                self.assertFalse(candidate.is_symlink())
        for relative in PR391_SCOPED_PATHS:
            with self.subTest(path=relative):
                candidate = ROOT / relative
                self.assertTrue(candidate.is_file())
                self.assertFalse(candidate.is_symlink())

    def test_valid_exact_head_is_scoped_and_excludes_protected_paths(self):
        scoped._validate_scope_policy()
        scoped.validate_tree(self.head_tree, self.running_tree)
        scoped.validate_bootstrap_base_tree(self.head_tree, self.base_tree)
        self.assertEqual(scoped.EXCLUDED_PATHS, scope.EXCLUDED_PATHS)
        self.assertTrue(scoped.SCOPED_PATHS.isdisjoint(scoped.EXCLUDED_PATHS))
        self.assertTrue(scoped.CONTROL_PATHS <= scoped.SCOPED_PATHS)
        self.assertTrue(scoped.BOOTSTRAP_ALLOWED_CHANGES <= scoped.SCOPED_PATHS)
        self.assertTrue(scoped.BOOTSTRAP_REMOVABLE_PATHS.isdisjoint(scoped.SCOPED_PATHS))
        self.assertTrue(scoped.BOOTSTRAP_REMOVABLE_PATHS.isdisjoint(scoped.EXCLUDED_PATHS))
        self.assertTrue(scoped.BOOTSTRAP_REMOVABLE_PATHS.isdisjoint(scoped.TEST_SUPPORT_PATHS))
        self.assertFalse(scoped.expected_document(self.identity)['protected_reads_authorized'])
        self.assertFalse(scoped.expected_document(self.identity)['history_blob_reads_authorized'])
        self.assertFalse(scoped.expected_document(self.identity)['youtube_publish_authorized'])
        self.assertFalse(scoped.expected_document(self.identity)['independent_review_claimed'])
        with patch.dict(os.environ, {'OWNER_VALIDATION_CONTEXT': 'owner-scoped-pr',
                                     'OWNER_VALIDATION_REPOSITORY': scoped.REPOSITORY,
                                     'OWNER_VALIDATION_PR': str(scoped.BOOTSTRAP_PR),
                                     'GH_TOKEN': 'fixture'}, clear=True):
            self.assertFalse(full_auth.runtime_authorized(ROOT))

    def test_paginated_files_comments_and_history_succeed_across_multiple_pages(self):
        identity = self.standard
        f_pages = {
            None: files_page(identity, [{'path': 'README.md', 'changeType': 'MODIFIED'}],
                             total=2, has_next=True, end_cursor='file-page-1'),
            'file-page-1': files_page(identity, [{'path': 'main.py', 'changeType': 'MODIFIED'}],
                                      total=2, has_next=False, end_cursor='file-page-2'),
        }
        c_pages = {
            None: comments_page(identity, [{'databaseId': 10, 'author': {'login': 'reviewer'}, 'body': 'note 1'}],
                                total=3, has_next=True, end_cursor='comment-page-1'),
            'comment-page-1': comments_page(identity, [owner_comment(identity, database_id=20)],
                                            total=3, has_next=True, end_cursor='comment-page-2'),
            'comment-page-2': comments_page(identity, [{'databaseId': 30, 'author': None, 'body': 'note 3'}],
                                            total=3, has_next=False, end_cursor='comment-page-3'),
        }
        mid = 'd' * 40
        h_pages = {
            None: history_page(identity, [identity.head, mid], has_next=True, end_cursor='hist-page-1'),
            'hist-page-1': history_page(identity, ['e' * 40, identity.base], has_next=False, end_cursor='hist-page-2'),
        }
        calls = []
        router = make_router(identity, f_pages, c_pages, h_pages, self.std_head, self.std_running, self.std_base)
        def tracked(path, token, payload=None):
            calls.append((path, None if payload is None else payload['variables'].get('after')))
            return router(path, token, payload)
        scoped.verify_live(identity, 'fixture', tracked)
        graphql_cursors = [cursor for path, cursor in calls if path == '/graphql']
        # Ancestry is collected before comments so one owner authorization can be
        # checked against the commits it is allowed to cover.
        expected_one_pass = [None, 'file-page-1', None, 'hist-page-1', None, 'comment-page-1', 'comment-page-2']
        self.assertEqual(graphql_cursors, expected_one_pass * 2)

    def test_pagination_rejects_cycles_missing_cursors_empty_pages_and_count_drift(self):
        identity = self.standard
        allowed = scoped.SCOPED_PATHS - scoped.CONTROL_PATHS
        # Repeated cursor cycle in files
        cyclic_files = {
            None: files_page(identity, [{'path': 'README.md', 'changeType': 'MODIFIED'}],
                             total=3, has_next=True, end_cursor='same-cursor'),
            'same-cursor': files_page(identity, [{'path': 'main.py', 'changeType': 'MODIFIED'}],
                                      total=3, has_next=True, end_cursor='same-cursor'),
        }
        with self.assertRaises(scoped.ScopeError):
            scoped.collect_changed_files(identity, 'fixture',
                                         lambda _p, _t, pl: copy.deepcopy(cyclic_files[pl['variables']['after']]),
                                         allowed)
        # Missing cursor with hasNextPage=True
        missing_cursor = {None: files_page(identity, [{'path': 'README.md', 'changeType': 'MODIFIED'}],
                                           total=2, has_next=True, end_cursor=None)}
        with self.assertRaises(scoped.ScopeError):
            scoped.collect_changed_files(identity, 'fixture',
                                         lambda _p, _t, pl: copy.deepcopy(missing_cursor[pl['variables']['after']]),
                                         allowed)
        # Empty nodes on non-final page
        empty_page = {None: files_page(identity, [], total=1, has_next=True, end_cursor='cur-1')}
        with self.assertRaises(scoped.ScopeError):
            scoped.collect_changed_files(identity, 'fixture',
                                         lambda _p, _t, pl: copy.deepcopy(empty_page[pl['variables']['after']]),
                                         allowed)
        # Total count drift between page 1 and page 2
        drift_pages = {
            None: files_page(identity, [{'path': 'README.md', 'changeType': 'MODIFIED'}],
                             total=2, has_next=True, end_cursor='cur-1'),
            'cur-1': files_page(identity, [{'path': 'main.py', 'changeType': 'MODIFIED'}],
                                total=3, has_next=False, end_cursor='cur-2'),
        }
        with self.assertRaises(scoped.ScopeError):
            scoped.collect_changed_files(identity, 'fixture',
                                         lambda _p, _t, pl: copy.deepcopy(drift_pages[pl['variables']['after']]),
                                         allowed)
        # Over provider 3000-file truncation ceiling and zero files
        for bad_total in (0, scoped.MAX_CHANGED_FILES + 1):
            bad = files_page(identity, [{'path': 'README.md', 'changeType': 'MODIFIED'}], total=bad_total)
            with self.subTest(bad_total=bad_total), self.assertRaises(scoped.ScopeError):
                scoped.collect_changed_files(identity, 'fixture', lambda *_a: copy.deepcopy(bad), allowed)
        # Duplicate path across pages (exact and case-insensitive)
        for second_path in ('README.md', 'readme.md'):
            dup_pages = {
                None: files_page(identity, [{'path': 'README.md', 'changeType': 'MODIFIED'}],
                                 total=2, has_next=True, end_cursor='cur-1'),
                'cur-1': files_page(identity, [{'path': second_path, 'changeType': 'MODIFIED'}],
                                    total=2, has_next=False, end_cursor='cur-2'),
            }
            with self.subTest(second_path=second_path), self.assertRaises(scoped.ScopeError):
                scoped.collect_changed_files(identity, 'fixture',
                                             lambda _p, _t, pl: copy.deepcopy(dup_pages[pl['variables']['after']]),
                                             allowed)
        # Pagination page budget exceeded for files, comments, and history
        with patch.object(scoped, 'MAX_FILE_PAGES', 1):
            with self.assertRaises(scoped.ScopeError):
                scoped.collect_changed_files(identity, 'fixture',
                                             lambda _p, _t, _pl: files_page(
                                                 identity, [{'path': 'README.md', 'changeType': 'MODIFIED'}],
                                                 total=2, has_next=True, end_cursor='cur-1'),
                                             allowed)
        with patch.object(scoped, 'MAX_COMMENT_PAGES', 1):
            with self.assertRaises(scoped.ScopeError):
                scoped.collect_comments(identity, 'fixture',
                                        lambda _p, _t, _pl: comments_page(
                                            identity, [owner_comment(identity)],
                                            total=2, has_next=True, end_cursor='cur-1'))
        with patch.object(scoped, 'MAX_HISTORY_PAGES', 1):
            with self.assertRaises(scoped.ScopeError):
                scoped.verify_ancestry(identity, 'fixture',
                                       lambda _p, _t, _pl: history_page(
                                           identity, [identity.head], has_next=True, end_cursor='cur-1'))

    def test_stale_head_base_branch_fork_ancestry_and_extra_fields_block(self):
        identity = self.standard
        allowed = scoped.SCOPED_PATHS - scoped.CONTROL_PATHS
        base_file_page = files_page(identity, [{'path': 'README.md', 'changeType': 'MODIFIED'}])
        variants = []
        for key, value in (('number', 76), ('state', 'CLOSED'), ('isCrossRepository', True),
                           ('baseRefOid', 'f' * 40), ('headRefOid', 'f' * 40),
                           ('baseRefName', 'not-main'), ('headRefName', 'other')):
            item = copy.deepcopy(base_file_page)
            item['data']['repository']['pullRequest'][key] = value
            variants.append(item)
        item = copy.deepcopy(base_file_page)
        item['data']['repository']['pullRequest']['headRepository']['nameWithOwner'] = 'foreign/repo'
        variants.append(item)
        # baseRef is the LIVE base-branch tip and legitimately moves while a run is
        # in flight; the frozen pin is baseRefOid (asserted exhausted above). Only a
        # malformed or non-commit live tip is rejected, which is covered by
        # test_live_base_tip_may_advance_but_stays_strictly_typed.
        for bad_ref in ({'target': {'__typename': 'Tree', 'oid': 'f' * 40}},
                        {'target': {'__typename': 'Commit', 'oid': 'not-a-sha'}},
                        {'target': {'__typename': 'Commit'}},
                        {'target': 'f' * 40},
                        {}):
            item = copy.deepcopy(base_file_page)
            item['data']['repository']['pullRequest']['baseRef'] = bad_ref
            variants.append(item)
        # Unrequested extra field must fail closed
        item = copy.deepcopy(base_file_page)
        item['data']['repository']['pullRequest']['files']['nodes'][0]['patch'] = 'unexpected'
        variants.append(item)
        for item in variants:
            with self.subTest(), self.assertRaises(scoped.ScopeError):
                scoped.collect_changed_files(identity, 'fixture', lambda *_a: copy.deepcopy(item), allowed)
        # Ancestry missing base or wrong initial commit or duplicate commit OID
        for bad_oids in ([identity.head, 'f' * 40], ['f' * 40, identity.base], [identity.head, identity.head]):
            h_bad = history_page(identity, bad_oids, has_next=False)
            with self.subTest(bad_oids=bad_oids), self.assertRaises(scoped.ScopeError):
                scoped.verify_ancestry(identity, 'fixture', lambda *_a: copy.deepcopy(h_bad))
        # Queries must never request source patches, blobs, or commit messages
        for query in (scoped.FILES_QUERY, scoped.COMMENTS_QUERY, scoped.HISTORY_QUERY):
            lowered = query.lower()
            for forbidden in ('patch', 'blob', 'commitmessage', 'text'):
                self.assertNotIn(forbidden, lowered)

    def test_a_phone_posted_crlf_authorization_is_accepted(self):
        """GitHub's mobile editor always writes CR LF for a comment line break.

        An owner typing the authorization on a phone therefore produces
        ``MARKER CR LF {json}``. That has to authorize, or the gate is
        unusable on the only device the owner has.
        """
        identity = self.standard
        body = scoped.MARKER + '\r\n' + json.dumps(
            scoped.expected_document(identity), sort_keys=True)
        page = comments_page(identity, [{
            'databaseId': 501, 'author': {'login': scoped.OWNER}, 'body': body,
        }])
        marked = scoped.collect_comments(identity, 'fixture', lambda *_a: copy.deepcopy(page))
        self.assertEqual(len(marked), 1)

    def test_the_line_ending_is_the_only_thing_forgiven(self):
        """A second terminator, or CR LF inside the payload, still fails closed."""
        identity = self.standard
        document = json.dumps(scoped.expected_document(identity), sort_keys=True)
        for body in (
            scoped.MARKER + '\r\n\r\n' + document,
            scoped.MARKER + '\n\n' + document,
            scoped.MARKER + '\r\n' + document.replace('{', '{\r\n', 1),
            scoped.MARKER + ' \r\n' + document,
            scoped.MARKER + '\r' + document,
        ):
            page = comments_page(identity, [{
                'databaseId': 502, 'author': {'login': scoped.OWNER}, 'body': body,
            }])
            with self.subTest(body=body[:40]), self.assertRaises(scoped.ScopeError):
                scoped.collect_comments(identity, 'fixture', lambda *_a: copy.deepcopy(page))

    def test_owner_comment_must_be_unique_exact_and_unambiguous_across_pages(self):
        identity = self.standard
        base_page = comments_page(identity, [owner_comment(identity)])
        variants = []
        for value in (None, {'login': 'another-user'}):
            item = copy.deepcopy(base_page)
            item['data']['repository']['pullRequest']['comments']['nodes'][0]['author'] = value
            variants.append(item)
        for field, value in (('head_sha', 'f' * 40), ('base_sha', 'f' * 40),
                             ('protected_reads_authorized', True), ('history_blob_reads_authorized', True),
                             ('youtube_publish_authorized', True), ('independent_review_claimed', True),
                             ('pull_request', str(identity.number))):
            item = copy.deepcopy(base_page)
            document = scoped.expected_document(identity)
            document[field] = value
            item['data']['repository']['pullRequest']['comments']['nodes'][0]['body'] = (
                scoped.MARKER + '\n' + json.dumps(document)
            )
            variants.append(item)
        item = copy.deepcopy(base_page)
        body = item['data']['repository']['pullRequest']['comments']['nodes'][0]['body']
        target = f'"pull_request": {identity.number}'
        item['data']['repository']['pullRequest']['comments']['nodes'][0]['body'] = body.replace(
            target, target + ', ' + target
        )
        variants.append(item)
        for item in variants:
            with self.subTest(), self.assertRaises(scoped.ScopeError):
                scoped.collect_comments(identity, 'fixture', lambda *_a: copy.deepcopy(item))
        # Second marked owner comment hidden on page 2 must fail closed
        split_dup = {
            None: comments_page(identity, [owner_comment(identity, database_id=101)],
                                total=2, has_next=True, end_cursor='c1'),
            'c1': comments_page(identity, [owner_comment(identity, database_id=102)],
                                total=2, has_next=False, end_cursor='c2'),
        }
        with self.assertRaises(scoped.ScopeError):
            scoped.collect_comments(identity, 'fixture',
                                    lambda _p, _t, pl: copy.deepcopy(split_dup[pl['variables']['after']]))
        # Duplicate databaseId across pages must fail closed
        dup_id = {
            None: comments_page(identity, [owner_comment(identity, database_id=101)],
                                total=2, has_next=True, end_cursor='c1'),
            'c1': comments_page(identity, [{'databaseId': 101, 'author': None, 'body': 'other'}],
                                total=2, has_next=False, end_cursor='c2'),
        }
        with self.assertRaises(scoped.ScopeError):
            scoped.collect_comments(identity, 'fixture',
                                    lambda _p, _t, pl: copy.deepcopy(dup_id[pl['variables']['after']]))

    def test_live_base_tip_may_advance_but_the_frozen_base_is_still_pinned(self):
        """Scheduled state commits move main; that must not read as an identity break.

        The frozen pin is baseRefOid (set when the PR opened) plus content equality
        of every control blob at that commit. The live tip is checked for type and
        shape only -- it must never be trusted as the validated base.
        """
        identity = self.standard
        allowed = scoped.SCOPED_PATHS - scoped.CONTROL_PATHS
        page = files_page(identity, [{'path': 'README.md', 'changeType': 'MODIFIED'}])
        advanced = copy.deepcopy(page)
        advanced['data']['repository']['pullRequest']['baseRef']['target']['oid'] = 'e' * 40
        # A moved live tip is accepted ...
        scoped.collect_changed_files(identity, 'fixture', lambda *_a: copy.deepcopy(advanced), allowed)
        # ... but the frozen base pin is not: a different baseRefOid still fails.
        moved_base = copy.deepcopy(advanced)
        moved_base['data']['repository']['pullRequest']['baseRefOid'] = 'e' * 40
        with self.assertRaises(scoped.ScopeError):
            scoped.collect_changed_files(identity, 'fixture', lambda *_a: copy.deepcopy(moved_base), allowed)
        # ... and no live tip is ever accepted as the tree we validate against.
        self.assertNotIn(advanced['data']['repository']['pullRequest']['baseRef']['target']['oid'],
                         (identity.head, identity.workflow_sha))

    def test_owner_may_cover_later_commits_but_only_ones_on_this_branch(self):
        """One authorization survives later pushes, yet no foreign head is accepted.

        The owner cannot sign a SHA that does not exist yet, so the document may list
        a bounded set of later commit OIDs. Each must be an ancestor of the validated
        head, the list must be exact and uniquely typed, and the document may only add
        those two keys -- every denial flag is still compared exactly.
        """
        identity = self.standard
        later = 'f' * 40
        ancestors = (identity.head, later)
        doc = dict(scoped.expected_document(identity), head_ancestors=[identity.head, later])
        def comment(document=doc):
            return {'databaseId': 123, 'author': {'login': scoped.OWNER},
                    'body': scoped.MARKER + '\n' + json.dumps(document)}
        names = ('databaseId', 'author', 'body')
        page = {'data': {'repository': {'pullRequest': dict(
            pr_base_fields(identity), comments={
                'totalCount': 1, 'pageInfo': {'hasNextPage': False, 'endCursor': None},
                'nodes': [comment()]})}}}
        fetch = lambda *_a: copy.deepcopy(page)

        # The real case: the owner authorized an earlier commit X, the agent pushed a
        # later commit Y, and X still covers Y because X is an ancestor of Y.
        earlier = identity.head
        later_identity = scoped.Identity(identity.number, identity.branch, identity.base,
                                         later, identity.workflow_sha, identity.event)
        moved = {'data': {'repository': {'pullRequest': dict(
            pr_base_fields(later_identity), comments={
                'totalCount': 1, 'pageInfo': {'hasNextPage': False, 'endCursor': None},
                'nodes': [comment(dict(doc, head_sha=earlier, head_ancestors=[earlier]))]})}}}
        scoped.collect_comments(later_identity, 'fixture', lambda *_a: copy.deepcopy(moved),
                                (later, earlier))
        # The same authorization, but with no ancestry proof supplied, must not carry.
        with self.assertRaises(scoped.ScopeError):
            scoped.collect_comments(later_identity, 'fixture', lambda *_a: copy.deepcopy(moved), None)
        # Nor when the owner's commit is not on this branch's history at all.
        with self.assertRaises(scoped.ScopeError):
            scoped.collect_comments(later_identity, 'fixture', lambda *_a: copy.deepcopy(moved),
                                    (later,))
        # ... but an authorization for an unrelated commit grants nothing.
        unrelated = {'data': {'repository': {'pullRequest': dict(
            pr_base_fields(later_identity), comments={
                'totalCount': 1, 'pageInfo': {'hasNextPage': False, 'endCursor': None},
                'nodes': [comment(dict(doc, head_sha='e' * 40,
                                       head_ancestors=['e' * 40]))]})}}}
        with self.assertRaises(scoped.ScopeError):
            scoped.collect_comments(later_identity, 'fixture', lambda *_a: copy.deepcopy(unrelated),
                                    (later, earlier))

        bad = [
            dict(doc, head_ancestors=[]),
            dict(doc, head_ancestors=[identity.head] * 3),
            dict(doc, head_ancestors=['not-a-sha']),
            dict(doc, head_ancestors=[identity.head, 'e' * 40]),      # not on this branch
            dict(doc, head_ancestors=identity.head),                  # wrong type
            dict(doc, head_ancestors=[identity.head] * (scoped.MAX_AUTHORIZED_HEADS + 1)),
            dict(doc, youtube_publish_authorized=True),                # denial must stay
            dict(doc, protected_reads_authorized=True),
            dict(doc, history_blob_reads_authorized=True),
            dict(doc, independent_review_claimed=True),
            dict(doc, owner='someone-else'),
            dict(doc, repository='someone/else'),
            dict(doc, branch='arena/other'),
            dict(doc, schema='OTHER_MARKER'),
            {k: v for k, v in doc.items() if k != 'head_ancestors'},
        ]
        for variant in bad:
            item = copy.deepcopy(page)
            item['data']['repository']['pullRequest']['comments']['nodes'] = [comment(variant)]
            with self.subTest(variant=variant), self.assertRaises(scoped.ScopeError):
                scoped.collect_comments(identity, 'fixture', lambda *_a, i=item: copy.deepcopy(i), ancestors)
        # An unlisted, off-branch head is still rejected even when the list is valid.
        foreign_identity = scoped.Identity(identity.number, identity.branch, identity.base,
                                           'e' * 40, identity.workflow_sha, identity.event)
        foreign = {'data': {'repository': {'pullRequest': dict(
            pr_base_fields(foreign_identity),
            comments=copy.deepcopy(page['data']['repository']['pullRequest']['comments']))}}}
        with self.assertRaises(scoped.ScopeError):
            scoped.collect_comments(identity, 'fixture', lambda *_a: copy.deepcopy(foreign), ancestors)
        # Two marked owner comments stay ambiguous and fail closed.
        both = copy.deepcopy(page)
        both['data']['repository']['pullRequest']['comments'].update(
            totalCount=2, nodes=[comment(), comment()])
        with self.assertRaises(scoped.ScopeError):
            scoped.collect_comments(identity, 'fixture', lambda *_a: copy.deepcopy(both), ancestors)
        self.assertEqual(set(names), {'databaseId', 'author', 'body'})

    def test_strict_scope_control_rejects_out_of_scope_excluded_and_control_changes(self):
        identity = self.standard
        allowed = scoped.SCOPED_PATHS - scoped.CONTROL_PATHS
        for path, kind in (('state/restore-receipt.json', 'MODIFIED'), ('unreviewed.txt', 'ADDED'),
                           ('README.md', 'RENAMED'), ('README.md', 'COPIED'),
                           ('scripts/../README.md', 'MODIFIED'), ('.git/config', 'MODIFIED'),
                           ('trading/bot.py', 'ADDED'), ('docs/archive.zip', 'ADDED'),
                           (scoped.WORKFLOW, 'MODIFIED'), (scoped.VERIFIER, 'MODIFIED'),
                           (scoped.SCANNER_REQUIREMENTS, 'MODIFIED')):
            item = files_page(identity, [{'path': path, 'changeType': kind}])
            with self.subTest(path=path, kind=kind), self.assertRaises(scoped.ScopeError):
                scoped.collect_changed_files(identity, 'fixture', lambda *_a: copy.deepcopy(item), allowed)
        # Out-of-scope file hidden on page 2 must fail closed
        page2_bad = {
            None: files_page(identity, [{'path': 'README.md', 'changeType': 'MODIFIED'}],
                             total=2, has_next=True, end_cursor='p1'),
            'p1': files_page(identity, [{'path': 'AGENTS.md', 'changeType': 'MODIFIED'}],
                             total=2, has_next=False, end_cursor='p2'),
        }
        with self.assertRaises(scoped.ScopeError):
            scoped.collect_changed_files(identity, 'fixture',
                                         lambda _p, _t, pl: copy.deepcopy(page2_bad[pl['variables']['after']]),
                                         allowed)
        # Dedicated bootstrap must reject changes outside BOOTSTRAP_ALLOWED_CHANGES
        outside = sorted(scoped.SCOPED_PATHS - scoped.CONTROL_PATHS - scoped.BOOTSTRAP_ALLOWED_CHANGES)[0]
        f_bad = {None: files_page(self.identity, [{'path': outside, 'changeType': 'MODIFIED'}])}
        c_ok = {None: comments_page(self.identity, [owner_comment(self.identity)])}
        h_ok = {None: history_page(self.identity, [self.identity.head, self.identity.base])}
        router = make_router(self.identity, f_bad, c_ok, h_ok, self.head_tree, self.running_tree, self.base_tree)
        with self.assertRaises(scoped.ScopeError):
            scoped.verify_live(self.identity, 'fixture', router)

    def test_test_support_catalog_hash_and_read_only_blobs_are_bound(self):
        scoped.validate_test_support_catalog_tree(self.head_tree)
        changed_catalog = copy.deepcopy(self.head_tree)
        next(row for row in changed_catalog['tree'] if row['path'] == scoped.TEST_SUPPORT_CATALOG)['sha'] = 'f' * 40
        with self.assertRaises(scoped.ScopeError):
            scoped.validate_test_support_catalog_tree(changed_catalog)
        changed_support = copy.deepcopy(self.head_tree)
        support = next(iter(scoped.TEST_SUPPORT_PATHS))
        next(row for row in changed_support['tree'] if row['path'] == support)['sha'] = 'e' * 40
        with self.assertRaises(scoped.ScopeError):
            scoped.validate_bootstrap_base_tree(changed_support, self.base_tree)

    def test_tree_controls_excluded_immutability_and_stop_paths_fail_closed(self):
        tree = copy.deepcopy(self.std_head)
        tree['truncated'] = True
        with self.assertRaises(scoped.ScopeError):
            scoped.validate_tree(tree, self.std_running)
        # Protected blob alias in HEAD
        tree = copy.deepcopy(self.std_head)
        protected = next(row['sha'] for row in tree['tree'] if row['path'] in scoped.EXCLUDED_PATHS)
        next(row for row in tree['tree'] if row['path'] == 'README.md')['sha'] = protected
        with self.assertRaises(scoped.ScopeError):
            scoped.validate_tree(tree, self.std_running)
        # Modified excluded path between base and head fails when check_excluded_unchanged=True
        tree = copy.deepcopy(self.std_head)
        next(row for row in tree['tree'] if row['path'] in scoped.EXCLUDED_PATHS)['sha'] = '9' * 40
        with self.assertRaises(scoped.ScopeError):
            scoped.validate_tree(tree, self.std_base, check_excluded_unchanged=True)
        # Tracked STOP (case-insensitive) in head or reference fails closed
        for stop_name in ('STOP', 'stop', 'STOP/halt'):
            tree = copy.deepcopy(self.std_head)
            tree['tree'].append({'path': stop_name, 'mode': '100644', 'type': 'blob', 'sha': 'c' * 40})
            with self.subTest(stop_name=stop_name), self.assertRaises(scoped.ScopeError):
                scoped.validate_tree(tree, self.std_running)
        # Control blob drift against running or base fails closed
        for control in scoped.CONTROL_PATHS:
            ref = copy.deepcopy(self.std_running)
            next(row for row in ref['tree'] if row['path'] == control)['sha'] = 'e' * 40
            with self.subTest(control=control), self.assertRaises(scoped.ScopeError):
                scoped.validate_tree(self.std_head, ref)

    def test_bootstrap_is_exact_strictly_from_main_and_rejects_pr73_or_target(self):
        for identity in (
            scoped.Identity(scoped.BOOTSTRAP_PR, 'arena/4d8f4850-youtube-uploader',
                            scoped.BOOTSTRAP_BASE, 'a' * 40, 'b' * 40, 'pull_request'),
            scoped.Identity(scoped.BOOTSTRAP_PR, scoped.BOOTSTRAP_BRANCH,
                            'c' * 40, 'a' * 40, 'b' * 40, 'pull_request'),
            scoped.Identity(75, 'arena/other', 'c' * 40, 'a' * 40, 'b' * 40, 'pull_request_target'),
        ):
            with self.subTest(), self.assertRaises(scoped.ScopeError):
                scoped.validate_identity(identity)
        self.assertTrue(scoped.is_bootstrap_identity(self.identity))
        pr790 = scoped.Identity(
            scoped.PR790_PR, scoped.PR790_BRANCH, scoped.PR790_BASE,
            'c' * 40, scoped.PR790_BASE, 'pull_request',
        )
        self.assertTrue(scoped.is_bootstrap_identity(pr790))
        self.assertEqual(scoped.allowed_changes_for_identity(pr790) & scoped.PR790_PATHS,
                         scoped.PR790_PATHS)
        # A different PR, a different branch, or a different base gets no part
        # of this narrowly-scoped authorization.
        for other in (
            scoped.Identity(791, scoped.PR790_BRANCH, scoped.PR790_BASE,
                            'c' * 40, scoped.PR790_BASE, 'pull_request'),
            scoped.Identity(scoped.PR790_PR, 'arena/other', scoped.PR790_BASE,
                            'c' * 40, scoped.PR790_BASE, 'pull_request'),
            scoped.Identity(scoped.PR790_PR, scoped.PR790_BRANCH, 'd' * 40,
                            'c' * 40, 'd' * 40, 'pull_request'),
        ):
            self.assertFalse(scoped.is_bootstrap_identity(other))
            self.assertTrue(scoped.PR790_PATHS.isdisjoint(
                scoped.allowed_changes_for_identity(other)))
        target_bootstrap = scoped.Identity(
            scoped.BOOTSTRAP_PR, scoped.BOOTSTRAP_BRANCH, scoped.BOOTSTRAP_BASE,
            'a' * 40, scoped.BOOTSTRAP_BASE, 'pull_request_target',
        )
        scoped.validate_identity(target_bootstrap)
        self.assertFalse(scoped.is_bootstrap_identity(target_bootstrap))
        # PR #73 is never a bootstrap PR
        pr73 = scoped.Identity(73, 'arena/4d8f4850-youtube-uploader', scoped.BOOTSTRAP_BASE,
                               'a' * 40, 'b' * 40, 'pull_request')
        self.assertFalse(scoped.is_bootstrap_identity(pr73))
        # Exact bootstrap passes with pinned base controls and the separately authorized data catalog.
        expected_changes = frozenset({
            scoped.WORKFLOW,
            scoped.VERIFIER,
            'config/free-tool-pins.json',
            'docs/FREE-TOOL-CHAINS.md',
            'scripts/free_tool_fallback_chains.py',
            'state/free-tool-fallback-chains.json',
            'tests/test_free_tool_fallback_chains.py',
            'scripts/free_llm_adapter.py',
            'tests/test_free_llm_adapter.py',
            'scripts/hf_storage_adapter.py',
            'tests/test_hf_storage_adapter.py',
            'scripts/qwen_local_brain.py',
            'tests/test_qwen_local_brain.py',
            'scripts/brain_chain_proof.py',
            '.github/workflows/brain-chain-proof.yml',
            'scripts/free_llm_adapter.py',
            'tests/test_free_llm_adapter.py',
            'scripts/free_tool_fallback_chains.py',
            'tests/test_free_tool_fallback_chains.py',
            'scripts/empire_clone_to_hf.py',
            'tests/test_empire_clone_to_hf.py',
            '.github/workflows/empire-lifetime-clone.yml',
            'config/pipeline-registry.json',
            'kit-source-v11.23/app/config/pipeline-registry.json',
            'scripts/ch1_script_writer.py',
            'tests/test_ch1_script_writer.py',

            'docs/scoped-pr-validation.md',
            'tests/test_scoped_pr_validation.py',
            'scripts/youtube_unlist_executor.py',
            'tests/test_youtube_unlist_executor.py',
            'scripts/telegram_render_dedup.py',
            'tests/test_cross_channel_quality_and_dedup.py',
            '.github/workflows/unlist-approval.yml',
            '.github/workflows/unlist-lane-doctor.yml',
            'config/pipeline-registry.json',
            'scripts/ch1_youtube_oauth_consent.py',
            'tests/test_ch1_youtube_oauth_consent.py',
            'deployment/ch1_ch2_worker/Dockerfile',
            'deployment/tests/test_ch1_ch2_worker.py',
            'deployment/railway/ch1-ch2-worker.ts',
            'deployment/vps/ch1-ch2-worker.service.example',
            'deployment/ch1_ch2_worker/Dockerfile.one-roof',
            'deployment/ch1_ch2_worker/Dockerfile.one-roof.dockerignore',
            'render.yaml',
            'scripts/one_roof_live_snapshot.py',
            'tests/test_one_roof_live_snapshot.py',
            '.github/workflows/one-roof-live-snapshot.yml',
            'docs/ONE-ROOF-STATUS.md',
            'docs/ONE-ROOF-LIVE.md',
            'state/one-roof-live.json',
            'Dockerfile',
            '.dockerignore',
            'scripts/production_scoreboard.py',
            'tests/test_production_scoreboard.py',
            'docs/SCOREBOARD.md',
            'state/production-readiness.json',
            '.github/workflows/one-roof-live-snapshot.yml',
            'docs/AUDIT-ALL-SURFACES.md',
            'state/youtube-publish-receipts/ch1-2026-12-07-video-ids.json',
            'config/scoped-pr-test-support.json',
            'scripts/ultimate_status.py',
            'tests/test_ultimate_status_safety.py',
            'tests/test_backend_audit_receipt_hook.py',
            'config/canon-execution-lock.json',
            'state/backend-audit-receipt.json',
            'state/safe-mutation-evidence.json',
            'state/security-control-center.json',
            'config/ultimate-master-workboard.json',
            'dashboard/ultimate-workboard.html',
            'kit-source-v11.23/app/config/ultimate-master-workboard.json',
            'kit-source-v11.23/app/config/pipeline-registry.json',
            'tests/test_ch2_master_ingest.py',
            'scripts/ch2_master_ingest.py',
            '.github/workflows/ch2-master-release.yml',
            # PR #467: rename wiring only — identity checks plus the tests pinning them.
            'scripts/ch1_youtube_oauth_consent.py',
            'tests/test_ch1_youtube_oauth_consent.py',
            'scripts/owner_validation_authorization.py',
            'tests/test_owner_validation_authorization.py',
            'tests/test_ci_checkout_scope.py',
            # PR #473: scoring honesty only — the exact detector files whose
            # hand-written False / hard-coded scores were replaced by real
            # evidence, plus the tests that pin the new "a declared render must
            # exist" guard. No scope becomes broader than these named files.
            'scripts/overall_empire_score.py',
            'tests/test_overall_empire_score.py',
            'scripts/instagram_readiness_gate.py',
            'tests/test_instagram_readiness_gate.py',
            'scripts/git_transport_preflight.py',
            'tests/test_git_transport_preflight.py',
            'tests/test_channel_readiness_notifier.py',
            'tests/test_empire_24x7_watchdog.py',
            'tests/test_instagram_cinema_and_resumable.py',
            'instagram/production/first-post-manifest.json',
            # Control-pinned scripts the batch must correct, named explicitly:
            # these are catalog entries, so CONTROL_PATHS inherits them and only
            # a bootstrap may update them.
            'scripts/ch3_readiness_gate.py',
            'tests/test_ch3_readiness_gate.py',
            'scripts/v1_delete_audit.py',
            'tests/test_v1_delete_audit.py',
            '.gitignore',
            'tests/test_ch3_live_feed_and_publish.py',
        })
        # PR #505 re-pin: the exact files this bootstrap edits, so the pin cannot
        # drift into "whatever the branch happens to touch".
        expected_changes |= {
            '.github/workflows/envcheck.yml',
            'docs/EMPIRE-AUDIT-VERIFIED.md',
            '.github/workflows/ch1-daily-produce.yml',
            '.github/workflows/control-plane.yml',
            'channel-kits/ch2/kit.json',
            'config/operator-command-contract.json',
            'config/owner-voice-theme-preferences.json',
            'config/ultimate-master-workboard.json',
            'dashboard/ultimate-workboard.html',
            'docs/FREE-TOOL-CHAINS.md',
            'docs/scoped-pr-validation.md',
            'kit-source-v11.23/app/config/operator-command-contract.json',
            'kit-source-v11.23/app/config/ultimate-master-workboard.json',
            'scripts/ch1_daily_autopilot.py',
            'scripts/ch1_script_writer.py',
            'scripts/ch1_voiceover.py',
            'scripts/ch1_youtube_publish.py',
            'scripts/ch3_asset_render_engine.py',
            'scripts/empire_studio_assets.py',
            'scripts/overall_empire_score.py',
            'scripts/owner_voice_theme_heal.py',
            'scripts/scoped_pr_validation.py',
            'tests/test_ch1_daily_autopilot.py',
            'tests/test_ch1_owner_receipt_gate.py',
            'tests/test_ch1_script_writer.py',
            'tests/test_ch1_voiceover.py',
            'tests/test_ch1_youtube_publish.py',
            'tests/test_ch3_asset_render_engine.py',
            'tests/test_cross_channel_quality_and_dedup.py',
            'tests/test_kit_v1123_loop.py',
            'tests/test_overall_empire_score.py',
            'tests/test_scoped_pr_validation.py',
        }
        expected_changes |= {
            # PR #505: the owner-facing display rename of the brain proof workflow.
            '.github/workflows/empire-ai-brain-proof.yml',
        }
        expected_changes |= {
            # PR #521: the roof audit compares the CH1 Actions allowlist against
            # every ch1-*.yml actually present, so the two handoff workflows must
            # be registered, their pinned tests updated, and the data-only test
            # support catalog kept in step with the file it materializes.
            'config/channel-kit-registry.json',
            'config/scoped-pr-test-support.json',
            'tests/test_pillar_control_plane_report.py',
            'config/channel-kit-registry.json',
        }
        expected_changes |= {
            # PR #506: CH1 script-stage evidence needs a real CLI entry point and
            # the test that pins it; both are named scoped sources, not catalog.
            'scripts/ch1_workflow_status.py',
            'tests/test_ch1_workflow_status.py',
        }
        expected_changes |= {
            # PR #506: CH2 could not use the keyframes that already existed.
            'scripts/ch2_video_assembler.py',
            'tests/test_ch2_video_assembler.py',
        }
        expected_changes |= {
            # PR #508: CH3's renderer held one flat gradient card per shot, which
            # is the slideshow the owner rejected. It now uses the shared camera
            # engine (eased moves over layered plates) plus a motion regression
            # test that measures real frames from real ffmpeg encodes.
            'scripts/cinematic_scene_engine.py',
            'tests/test_ch3_cinematic_motion.py',
        }
        expected_changes |= {
            # PR #509: CH1's live blocker was a revoked refresh token, but every
            # failure collapsed into one opaque string and the committed state
            # file dropped the provider's reason entirely. Both now carry a
            # secret-redacted diagnostic, so the next failure is one line to read
            # instead of a runner to sit at.
            'scripts/empire_token_lifecycle.py',
            'scripts/empire_analytics_sync.py',
            'tests/test_empire_token_lifecycle.py',
            'tests/test_empire_analytics_sync.py',
        }
        expected_changes |= {
            # PR #510: the owner has no laptop, so the one-time consent could not
            # be run at a desktop. This is the browser-only bridge -- consent in
            # any browser, exchange in Actions -- with the same narrow scopes and
            # the same existing secret writer, plus tests that pin both.
            'scripts/ch1_youtube_consent_handoff.py',
            'tests/test_ch1_consent_handoff.py',
            'scripts/ch1_owner_control_handoff.py',
            'tests/test_ch1_owner_control_handoff.py',
            '.github/workflows/ch1-owner-control-handoff.yml',
            '.github/workflows/ch2-scope-widen.yml',
            '.github/workflows/ch1-consent-handoff.yml',
        }
        expected_changes |= {
            # PR #576: five paths that were refused by this lane with "changed
            # path outside scoped inputs", which is why fixes that made a gate
            # act on its own measurement could be written, tested, and still not
            # land. Registering them adds no permission: the allowlist is still
            # deny-by-default and every excluded path stays excluded.
            #
            #   ch2_render_technical_qc.py    - the picture count every publisher calls
            #   ch2_quality_gate_runner.py    - was pinned to one episode forever
            #   empire_auto_updater.py        - reported a host verdict it then ignored
            'scripts/ch2_render_technical_qc.py',
            'tests/test_ch2_render_technical_qc.py',
            'scripts/ch2_quality_gate_runner.py',
            'scripts/empire_auto_updater.py',
            'tests/test_empire_auto_updater.py',
        }
        expected_changes |= {
            # PR #581: CH3's draft never carried the duration its own premium gate
            # reads, so `length_fit_shorts` was unsatisfiable by construction.
            'scripts/ch3_live_feed.py',
            'tests/test_ch3_live_feed.py',
        }
        expected_changes |= {
            # PR #583: the premium gate graded CH3's base criterion without the
            # voice identity the CLI loads, and read the duration only from
            # extra. Registering the paths does not relax any check.
            'scripts/empire_premium_grade_gate.py',
            'tests/test_empire_premium_grade_gate.py',
            'tests/test_ch3_live_feed_and_publish.py',
        }
        expected_changes |= {
            # The workboard generator wrote only the master board, so the
            # packaged mirror drifted and the auto-update test sweep stayed red.
            'scripts/build_ultimate_workboard.py',
            'tests/test_build_ultimate_workboard.py',
        }
        expected_changes |= {
            'requirements-test.txt',
            '.github/workflows/empire-auto-update.yml',
        }
        expected_changes |= {
            'scripts/offline_backtest_engine.py',
            'tests/test_offline_backtest_engine.py',
        }
        expected_changes |= {
            'scripts/facebook_asset_render_engine.py',
            '.github/workflows/facebook-daily-produce.yml',
            'scripts/facebook_graph_publish.py',
            'tests/test_facebook_graph_publish.py',
            'tests/test_facebook_asset_render_engine.py',
            'tests/test_facebook_asset_render_integration.py',
        }
        expected_changes |= {
            # Nothing published without the owner's GO. Registering the lock, the
            # five publishers it gates, the workflows that read it and the tests
            # for both does not relax any check -- the lock can only remove a
            # refusal, and every lane's own gates still apply behind it.
            'config/owner-publish-lock.json',
            'scripts/owner_publish_lock.py',
            'tests/test_owner_publish_lock.py',
            'docs/OWNER-PUBLISH-LOCK.md',
            'scripts/ch2_youtube_publish.py',
            'scripts/ch3_youtube_publish.py',
            'scripts/instagram_graph_publish.py',
            'tests/test_ch2_youtube_publish.py',
            'tests/test_ch3_youtube_publish.py',
            'tests/test_instagram_graph_publish.py',
            'tests/test_instagram_cinema_and_resumable.py',
            'tests/test_one_roof_wiring_and_publishers.py',
            '.github/workflows/ch1-daily-produce.yml',
            '.github/workflows/ch1-publish-approved.yml',
            '.github/workflows/ch3-daily-produce.yml',
            '.github/workflows/instagram-daily-produce.yml',
            'tests/test_cross_channel_quality_and_dedup.py',
            # The same change lands the CH2 luxury tier on the render QC it runs.
            '.github/workflows/ch2-daily-produce.yml',
            'tests/test_ch2_autonomy_dedup_and_strict_qc.py',
            # The drift audit, and the 24/7 loop that now runs it.
            'scripts/publish_gate_drift_audit.py',
            'tests/test_publish_gate_drift_audit.py',
            'scripts/empire_auto_updater.py',
            # The auto-approve switch must yield to the owner lock, and the
            # exposure record must exist to answer "what went out".
            'scripts/ch1_telegram_publish_gate.py',
            'tests/test_ch1_telegram_publish_gate.py',
            'tests/test_ch1_daily_autopilot.py',
            'scripts/publish_exposure_audit.py',
            'tests/test_publish_exposure_audit.py',
        }
        expected_changes |= {
            # The offline fallback renderer and its regression suite: distinct
            # per-seed scene compositions, registered so the fix lands reviewed.
            'scripts/ch1_video_assembler.py',
            'tests/test_ch1_video_assembler.py',
        }
        expected_changes |= {
            # The dated official-policy receipt this bootstrap produces so the
            # CH2 pre-render policy gate can verify instead of staying pending,
            # plus the gate test that had to become hermetic once it exists.
            'toonbaazi/output/tb-s01e01/evidence/platform-policy-review.json',
            'tests/test_platform_policy_review_gate.py',
        }
        expected_changes |= {
            # The 2026-12-17 bootstrap: the dependency-bump control file, the
            # render requirements floor raises, and every named ordinary scoped
            # source this bootstrap changes. Paths are registered, no check is
            # relaxed, and the deny-by-default allowlist is unchanged.
            'config/ci-secret-scan-requirements.txt',
            'requirements-render.txt',
            '.claude/skills/empire/SKILL.md',
            'config/empire-10x-100x-multipliers-matrix.json',
            'config/empire-322-agent-target-architecture.json',
            'config/empire-master-scaling-and-seo-architecture.json',
            'config/empire-universal-tier-bar-architecture.json',
            'config/empire-zero-mistake-safety-architecture.json',
            'docs/EMPIRE-DIRECTION.md',
            'scripts/ch2_control_gate.py',
            'scripts/empire_direction_validator.py',
            'scripts/overall_ceiling.py',
            'scripts/production_gate.py',
            'tests/test_empire_10x_100x_multipliers.py',
            'tests/test_empire_322_agent_architecture.py',
            'tests/test_empire_direction_validator.py',
            'tests/test_empire_master_scaling_and_seo.py',
            'tests/test_empire_universal_tier_bar.py',
            'tests/test_empire_zero_mistake_safety.py',
            'tests/test_production_gate.py',
            'tests/test_ultimate_workboard.py',
        }
        expected_changes |= {
            # The 2026-12-17 Wikimedia-ban bootstrap: the Instagram render
            # engine joins the named scoped sources so its structural ban fix
            # lands reviewed. Paths are registered, no check is relaxed.
            'scripts/instagram_asset_render_engine.py',
        }
        expected_changes |= {
            # The 2026-12-17 QC-enforcement bootstrap: the 8-point checklist,
            # the canonical visible-text AI ban, their tests, and the quality
            # gates that import the canonical patterns. Paths are registered,
            # no check is relaxed.
            'scripts/final_output_checklist.py',
            'scripts/visible_text_ai_ban.py',
            'tests/test_final_output_checklist.py',
            'scripts/facebook_quality_gate.py',
            'scripts/instagram_quality_gate.py',
        }
        expected_changes |= {
            # The 2026-12-18 trading-desk bootstrap #6: the owner-authorized
            # read-only paper desk (exact name-fence exceptions).
            'scripts/trading_paper_desk.py',
            'tests/test_trading_paper_desk.py',
        }
        expected_changes |= {
            # The 2026-12-18 gmail-safety bootstrap #5: owner-directed
            # redaction of the two Gmail-address exposures.
            'state/cloud-sync-attestation.json',
            'toonbaazi/colab/ig_cinema_gpu_studio.ipynb',
        }
        expected_changes |= {
            # The 2026-12-18 plan-mapping bootstrap #4: the mandatory
            # per-platform plan mapping and the One Roof brief wiring.
            'config/platform-plan-mapping.json',
            'docs/PLATFORM-PLAN-MAPPING.md',
            'tests/test_platform_plan_mapping.py',
        }
        expected_changes |= {
            # The 2026-12-17 public-surface bootstrap #3: the public-repo
            # leak gate (scanner, allowlist, workflow, posture doc). Paths
            # registered, no check is relaxed.
            'scripts/public_surface_scan.py',
            'tests/test_public_surface_scan.py',
            'config/public-surface-allowlist.json',
            '.github/workflows/public-surface-gate.yml',
            'docs/PUBLIC-REPO-SECURITY-POSTURE.md',
        }
        expected_changes |= {
            # The 2026-12-17 QC-enforcement bootstrap #2: CH2 review closure
            # artifacts and the review-board test. Paths registered, no check
            # is relaxed. The trading paper desk stays out of scope behind the
            # Trading Canon name fence (FORBIDDEN_NAMES).
            'tests/test_ch2_review_board.py',
            'toonbaazi/output/tb-s01e01/evidence/render-technical-qc-measurement.json',
            'toonbaazi/production/episodes/tb-s01e01/review-status.json',
        }
        expected_changes |= {
            # 2026-12-18 ghatiya-auto-unlist bootstrap #7: the
            # quorum-gated, view-preserving auto-unlist agent for ghatiya
            # underperformers (owner directive; never-delete, receipted;
            # Facebook/Instagram report-only).
            '.github/workflows/ghatiya-auto-unlist.yml',
            'config/ghatiya-auto-unlist-policy.json',
            'scripts/ghatiya_auto_unlist_agent.py',
            'tests/test_ghatiya_auto_unlist_agent.py',
        }
        expected_changes |= {
            # 2026-12-18 322-roster bootstrap #8: the One Roof 322-agent
            # target roster, its generator/verifier and hierarchy doc.
            'config/empire-322-agent-roster.json',
            'docs/ONE-ROOF-HIERARCHY.md',
            'scripts/empire_322_roster.py',
            'tests/test_empire_322_roster.py',
        }
        expected_changes |= {
            # 2026-12-18 security-sweep bootstrap #9: the daily
            # security-safety sweep and its structural pins.
            '.github/workflows/security-safety-sweep.yml',
            'tests/test_security_safety_sweep.py',
        }
        expected_changes |= {
            # 2026-12-18 codeql bootstrap #10: the CodeQL advanced-setup
            # code-scanning workflow and its structural pins.
            '.github/workflows/codeql.yml',
            'tests/test_codeql_workflow.py',
        }
        expected_changes |= {
            # 2026-12-18 dependency-baseline bootstrap #11: the weekly
            # rule-based dependency-review baseline (manifest diff, honest
            # Dependabot alerts fallback, rule verdicts) and its structural pins.
            '.github/workflows/dependency-review-baseline.yml',
            'scripts/dependency_review_baseline.py',
            'tests/test_dependency_review_baseline.py',
        }
        expected_changes |= {
            # 2026-12-18 free-lifetime bootstrap #12: the free-only stack
            # truth (zero-cost inventory, cloud backup receipts,
            # zero-laptop / zero-manual guarantee) and its structural pins.
            'docs/FREE-LIFETIME-STACK.md',
            'scripts/free_lifetime_stack.py',
            'tests/test_free_lifetime_stack.py',
            'state/free-lifetime-stack.json',
            'state/free-lifetime-cloud-backup-receipts.json',
        }
        expected_changes |= {
            # Bootstrap #789 registers only the cloud-sync files being changed.
            '.github/workflows/one-roof-drive-sync.yml',
            '.github/workflows/one-roof-dropbox-sync.yml',
            'scripts/one_roof_cloud_sync.py',
            'tests/test_one_roof_cloud_sync.py',
        }
        expected_changes |= {
            # Bootstrap #793 registers only the CH2 reference-learning lane.
            '.github/workflows/ch2-reference-learning.yml',
            'docs/FREE-REFERENCE-LEARNING.md',
            'scripts/reference_learning_pack.py',
            'tests/test_reference_learning_pack.py',
        }
        expected_changes |= {
            # Bootstrap #796 registers only the rerun cap and the merge guard.
            'scripts/empire_24x7_watchdog.py',
            'scripts/empire_auto_merge.py',
            'tests/test_empire_auto_merge.py',
        }
        expected_changes |= {
            # Bootstrap #797 registers only the publish guard, its two test
            # files and the control-panel doc.
            'docs/MASTER-CONTROL-PANEL.md',
            'scripts/publish_guard.py',
            'tests/test_publish_guard.py',
            'tests/test_publish_guard_lanes.py',
        }
        expected_changes |= {
            # Bootstrap #799 registers only the cloud-sync setup, the
            # full-suite PR gate and their tests.
            '.github/workflows/pr-full-tests.yml',
            '.github/workflows/ch3-plates-seed.yml',
            'scripts/cloud_sync_setup.py',
            'scripts/pr_full_tests.py',
            'tests/test_cloud_sync_setup.py',
            'tests/test_pr_full_tests.py',
        }
        expected_changes |= {
            # Bootstrap #800: CH3 plates, CH2 mouth rig, A/V gate, Instagram topics.
            'ch3/assets/plates/plates.json',
            'config/channel-agent-teams.json',
            'config/instagram-memory-flix-topics.json',
            'docs/STYLE-REF-LEARNINGS.md',
            'instagram/production/drafts/IG-DRAFT-001.json',
            'instagram/production/evidence/IG-PAPERBOAT-01-av-gate.json',
            'instagram/production/evidence/IG-PAPERBOAT-01-viewing.json',
            'instagram/production/keyframes/ig-healing-paperboat-01/a1.jpg',
            'instagram/production/keyframes/ig-healing-paperboat-01/a2.jpg',
            'instagram/production/keyframes/ig-healing-paperboat-01/a3.jpg',
            'instagram/production/keyframes/ig-healing-paperboat-01/a4.jpg',
            'instagram/production/keyframes/ig-healing-paperboat-01/b1.jpg',
            'instagram/production/keyframes/ig-healing-paperboat-01/b2.jpg',
            'instagram/production/keyframes/ig-healing-paperboat-01/b3.jpg',
            'instagram/production/keyframes/ig-healing-paperboat-01/b4.jpg',
            'instagram/production/keyframes/ig-healing-paperboat-01/scenes.json',
            'scripts/av_full_video_review_gate.py',
            'scripts/ch2_2d_rig_engine.py',
            'scripts/ch2_ep01_sound_mix.py',
            'scripts/ch2_ep01_voice_clean.py',
            'scripts/ch2_mouth_rig.py',
            'scripts/ch2_shorts_extractor.py',
            'scripts/ig_framebyframe_engine.py',
            'scripts/instagram_content_pipeline.py',
            'tests/test_av_full_video_review_gate.py',
            'toonbaazi/output/tb-s01e01/evidence/ep01-av-gate.json',
            'toonbaazi/output/tb-s01e01/evidence/ep01-viewing.json',
            'toonbaazi/output/tb-s01e01/evidence/ep01-voice-readback.json',
            'toonbaazi/output/tb-s01e01/evidence/ep01-voiced-timeline.json',
            'toonbaazi/production/episodes/tb-s01e01/generated-concepts/EP01_S04_A_FIX1_KEYFRAME.jpg',
            'toonbaazi/production/episodes/tb-s01e01/mouth-rig.json',
            'toonbaazi/production/fb-packaging-spec.md',
            'toonbaazi/series-canon.json',
        }
        expected_changes |= {
            # Bootstrap #805: the last three workflows that commit to main directly.
            '.github/workflows/channel-branding-generate.yml',
            '.github/workflows/daily-review-report.yml',
            '.github/workflows/market-warehouse-sync.yml',
        }
        expected_changes |= {
            # Bootstrap #806: painted stills and scene plans for the window-seat
            # and power-cut Instagram topics.
            'instagram/production/keyframes/ig-nostalgia-powercut-01/s1.jpg',
            'instagram/production/keyframes/ig-nostalgia-powercut-01/s2.jpg',
            'instagram/production/keyframes/ig-nostalgia-powercut-01/s3.jpg',
            'instagram/production/keyframes/ig-nostalgia-powercut-01/s4.jpg',
            'instagram/production/keyframes/ig-nostalgia-powercut-01/s5.jpg',
            'instagram/production/keyframes/ig-nostalgia-powercut-01/scenes.json',
            'instagram/production/keyframes/ig-relation-lastseat-01/s1.jpg',
            'instagram/production/keyframes/ig-relation-lastseat-01/s2.jpg',
            'instagram/production/keyframes/ig-relation-lastseat-01/s3.jpg',
            'instagram/production/keyframes/ig-relation-lastseat-01/s4.jpg',
            'instagram/production/keyframes/ig-relation-lastseat-01/s5.jpg',
            'instagram/production/keyframes/ig-relation-lastseat-01/scenes.json',
        }
        expected_changes |= {
            # Bootstrap #811: triage reads the agent teams and no longer hides a crash.
            '.github/workflows/empire-agent-dispatch.yml',
            'docs/EMPIRE-BOUNDED-AUTONOMOUS-CYCLE.md',
            'scripts/empire_agent_dispatch_cycle.py',
            'tests/test_empire_agent_cycle.py',
            'tests/test_empire_mistake_ledger.py',
        }
        expected_changes |= {
            # Bootstrap #815: in-scene dialogue clips for the painted
            # window-seat and power-cut Instagram topics.
            'instagram/production/keyframes/ig-nostalgia-powercut-01/d1.mp3',
            'instagram/production/keyframes/ig-nostalgia-powercut-01/d2.mp3',
            'instagram/production/keyframes/ig-nostalgia-powercut-01/d3.mp3',
            'instagram/production/keyframes/ig-relation-lastseat-01/d1.mp3',
            'instagram/production/keyframes/ig-relation-lastseat-01/d2.mp3',
            'instagram/production/keyframes/ig-relation-lastseat-01/d3.mp3',
        }
        expected_changes |= {
            # Bootstrap #820: tests that already failed on main.
            'tests/test_ch1_launch_schedule_gate.py',
            'tests/test_empire_agent_dispatch.py',
            'tests/test_laptop_secret_candidates.py',
            'tests/test_pre_ch2_line_gate.py',
        }
        expected_changes |= {
            # Bootstrap #822: owner rules, sync safety and the audit status.
            'README.md',
            'config/gate-registry.json',
            'docs/CH1-CONTINUITY.md',
            'docs/CH1-YOUTUBE-LAUNCH-RUNBOOK.md',
            'docs/EMPIRE-AUDIT-STATUS.md',
            'docs/OVERALL-EMPIRE-PENDING-EVIDENCE-2026-12-23.md',
            'docs/OWNER-MASTER-DIRECTION.md',
            'docs/PERCEIVER-AGENTS-2026-12-21.md',
            'scripts/build_original_channel_shorts.py',
            'scripts/ch3_nasa_ban_gate.py',
            'state/av-five-round-review-20261223.json',
            'state/overall-empire-continuation-20261223.json',
            'tests/test_brain_chain_proof.py',
            'tests/test_git_persist_state.py',
        }
        expected_changes |= {
            # Bootstrap #826: every gate, five A/V reviews and honest 24/7 evidence.
            '.github/workflows/empire-gate-sweep.yml',
            'config/empire-gate-sweep.json',
            'config/owner-one-time-go.json',
            'scripts/av_auto_review.py',
            'scripts/empire_ai_brain_proof.py',
            'scripts/empire_coverage_verifier.py',
            'scripts/empire_gate_sweep.py',
            'scripts/empire_live_truth.py',
            'scripts/go_readiness_alert.py',
            'scripts/owner_one_time_go.py',
            'tests/test_empire_24x7_completion.py',
        }
        expected_changes |= {
            # Bootstrap #827: a keyless second brain and A/V faults for the orchestrator.
            'scripts/runner_brain.py',
        }
        expected_changes |= {
            # Bootstrap #839: alert repairs, the free router, proven tools and the phone login.
            '.claude/skills/humanizer/LICENSE',
            '.claude/skills/humanizer/SKILL.md',
            '.claude/skills/ponytail/LICENSE',
            '.claude/skills/ponytail/SKILL.md',
            '.github/workflows/empire-token-lifecycle.yml',
            '.github/workflows/empire-tools-proof.yml',
            'bridge/owner-pairing/bridge_pair.py',
            'config/ch1-secrets-dropbox.json',
            'config/empire-tools.json',
            'config/free-empire-video-stack.json',
            'dashboard/animatic-review-v1.html',
            'dashboard/animatic-review.html',
            'deployment/ch1_ch2_worker/worker.py',
            'docs/CONTINUE-HERE.md',
            'docs/MULTI-CHANNEL-VOICE-CONTENT-ALIGNMENT.md',
            'kit-source-v11.23/VERSION.json',
            'kit-source-v11.23/app/deployment/ch1_ch2_worker/worker.py',
            'kit-source-v11.23/app/scripts/boot_preflight.py',
            'kit-source-v11.23/app/scripts/laptop_24x7_worker.py',
            'kit-source-v11.23/safe_cleanup.py',
            'main.py',
            'scripts/build_active_animatic_review.py',
            'scripts/build_animatic_review.py',
            'scripts/ch1_secrets_dropbox_sync.py',
            'scripts/empire_tools.py',
            'scripts/free_router.py',
            'scripts/meta_login.py',
            'scripts/one_roof_keepalive.py',
            'scripts/owner_intervention_gate.py',
            'scripts/pillar_owner_approval.py',
            'scripts/pillar_owner_approval_cli.py',
            'state/empire-tools-proof.json',
            'tests/test_ch1_secrets_dropbox_sync.py',
            'tests/test_empire_tools.py',
            'tests/test_kit_v1123.py',
            'tests/test_meta_login.py',
            'tests/test_owner_pairing.py',
            'tests/test_pillar_owner_approval.py',
            'tests/test_secret_vault.py',
        }
        expected_changes |= {
            # Bootstrap #844: the licence file.
            'LICENSE',
        }
        expected_changes |= {
            # Bootstrap #847: the private workspace.
            '.github/actions/private-workspace/action.yml',
            '.github/actions/private-workspace/main.js',
            '.github/actions/private-workspace/post.js',
            '.github/actions/private-workspace/workspace.py',
            '.github/workflows/private-workspace.yml',
            'SECURITY.md',
            'docs/THIRD-PARTY-NOTICES.md',
            'scripts/build_public_skeleton.py',
            'scripts/git_persist_state.py',
            'tests/test_command_gate.py',
            'tests/test_private_workspace.py',
            'tests/test_repository_hygiene.py',
        }
        expected_changes |= {
            # Bootstrap #848: the Python 3.12 tests.
            'tests/test_rights_clearance_gate.py',
            'tests/test_v1_vision_prep.py',
            'tests/test_voice_audition_registry.py',
        }
        expected_changes |= {
            # Bootstrap #849: the canon gate.
            'scripts/canon_continuity_gate.py',
            'tests/test_canon_continuity_gate.py',
        }
        expected_changes |= {
            # Bootstrap #850: thumbnail lock and the private ledger.
            'scripts/channel_thumbnail_toolkit.py',
            'tests/test_channel_thumbnail_toolkit.py',
        }
        expected_changes |= {
            # Bootstrap #852: freeai catalogue, digen refused, lane skills.
            '.claude/skills/ch2-anime-fight-direction/SKILL.md',
            '.claude/skills/faceless-story-hooks/SKILL.md',
        }
        expected_changes |= {
            # Bootstrap #855: DP declarations, Golu migration, IG first post, ECC.
            'channel-kits/ch2/branding/profile-picture.png',
            'channel-kits/instagram/branding/profile-picture.png',
            'config/canon-continuity-registry.json',
            'config/strict-line-progression.json',
            'instagram/production/drafts/IG-DAILY-LATEST.json',
            'instagram/production/rendered/IG-DAILY-LATEST.mp4',
            'kit-source-v11.23/app/config/canon-continuity-registry.json',
            'kit-source-v11.23/app/config/strict-line-progression.json',
            'kit-source-v11.23/app/toonbaazi/production/episodes/tb-s01e01/voice-casting-lock.json',
            'scripts/owner_control_center.py',
            'scripts/strict_line_progression_gate.py',
            'tests/test_strict_line_progression_gate.py',
            'tests/test_voice_system_gate.py',
            'toonbaazi/UNIFIED-CH1-CH2-MASTER/MASTER-INDEX.json',
            'toonbaazi/production/voice-production-system.json',
        }
        expected_changes |= {
            # Bootstrap #857: Run 13 CH3 handoff wired.
            'scripts/ch3_independent_review_handoff.py',
            'tests/test_ch3_independent_review_handoff.py',
        }
        expected_changes |= {
            # Bootstrap #858: Run 14 Facebook first post.
            'facebook/production/drafts/FB-FIRST-POST.json',
            'facebook/production/first-post-manifest.json',
            'facebook/production/rendered/FB-FIRST-POST.srt',
            'tests/test_facebook_readiness_gate.py',
        }
        expected_changes |= {
            # Bootstrap #859: Run 15 FB native cut + A/V wiring.
            'state/facebook-autopilot-state.json',
        }
        expected_changes |= {
            # Bootstrap #878: delete lane opened (Run 34); status row records it.
            'docs/EMPIRE-AUDIT-STATUS.md',
            'scripts/public_private_boundary_audit.py',
            '.claude/gsd/LICENSE',
            '.claude/gsd/README-PROVENANCE.md',
            '.claude/gsd/agents/gsd-advisor-researcher.md',
            '.claude/gsd/agents/gsd-ai-researcher.md',
            '.claude/gsd/agents/gsd-assumptions-analyzer.md',
            '.claude/gsd/agents/gsd-code-fixer.md',
            '.claude/gsd/agents/gsd-code-reviewer.md',
            '.claude/gsd/agents/gsd-codebase-mapper.md',
            '.claude/gsd/agents/gsd-debug-session-manager.md',
            '.claude/gsd/agents/gsd-debugger.md',
            '.claude/gsd/agents/gsd-doc-classifier.md',
            '.claude/gsd/agents/gsd-doc-synthesizer.md',
            '.claude/gsd/agents/gsd-doc-verifier.md',
            '.claude/gsd/agents/gsd-doc-writer.md',
            '.claude/gsd/agents/gsd-domain-researcher.md',
            '.claude/gsd/agents/gsd-eval-auditor.md',
            '.claude/gsd/agents/gsd-eval-planner.md',
            '.claude/gsd/agents/gsd-executor.md',
            '.claude/gsd/agents/gsd-framework-selector.md',
            '.claude/gsd/agents/gsd-integration-checker.md',
            '.claude/gsd/agents/gsd-intel-updater.md',
            '.claude/gsd/agents/gsd-nyquist-auditor.md',
            '.claude/gsd/agents/gsd-pattern-mapper.md',
            '.claude/gsd/agents/gsd-phase-researcher.md',
            '.claude/gsd/agents/gsd-plan-checker.md',
            '.claude/gsd/agents/gsd-planner.md',
            '.claude/gsd/agents/gsd-project-researcher.md',
            '.claude/gsd/agents/gsd-research-synthesizer.md',
            '.claude/gsd/agents/gsd-roadmapper.md',
            '.claude/gsd/agents/gsd-security-auditor.md',
            '.claude/gsd/agents/gsd-ui-auditor.md',
            '.claude/gsd/agents/gsd-ui-checker.md',
            '.claude/gsd/agents/gsd-ui-researcher.md',
            '.claude/gsd/agents/gsd-user-profiler.md',
            '.claude/gsd/agents/gsd-verifier.md',
            '.claude/gsd/bin/gsd-sdk.js',
            '.claude/gsd/bin/install.js',
            '.claude/gsd/bin/lib/ui-safety-gate.cjs',
            '.claude/gsd/commands/gsd/add-tests.md',
            '.claude/gsd/commands/gsd/ai-integration-phase.md',
            '.claude/gsd/commands/gsd/audit-fix.md',
            '.claude/gsd/commands/gsd/audit-milestone.md',
            '.claude/gsd/commands/gsd/audit-uat.md',
            '.claude/gsd/commands/gsd/autonomous.md',
            '.claude/gsd/commands/gsd/capture.md',
            '.claude/gsd/commands/gsd/cleanup.md',
            '.claude/gsd/commands/gsd/code-review.md',
            '.claude/gsd/commands/gsd/complete-milestone.md',
            '.claude/gsd/commands/gsd/config.md',
            '.claude/gsd/commands/gsd/debug.md',
            '.claude/gsd/commands/gsd/discuss-phase.md',
            '.claude/gsd/commands/gsd/docs-update.md',
            '.claude/gsd/commands/gsd/eval-review.md',
            '.claude/gsd/commands/gsd/execute-phase.md',
            '.claude/gsd/commands/gsd/explore.md',
            '.claude/gsd/commands/gsd/extract-learnings.md',
            '.claude/gsd/commands/gsd/fast.md',
            '.claude/gsd/commands/gsd/forensics.md',
            '.claude/gsd/commands/gsd/graphify.md',
            '.claude/gsd/commands/gsd/health.md',
            '.claude/gsd/commands/gsd/help.md',
            '.claude/gsd/commands/gsd/import.md',
            '.claude/gsd/commands/gsd/inbox.md',
            '.claude/gsd/commands/gsd/ingest-docs.md',
            '.claude/gsd/commands/gsd/manager.md',
            '.claude/gsd/commands/gsd/map-codebase.md',
            '.claude/gsd/commands/gsd/milestone-summary.md',
            '.claude/gsd/commands/gsd/mvp-phase.md',
            '.claude/gsd/commands/gsd/new-milestone.md',
            '.claude/gsd/commands/gsd/new-project.md',
            '.claude/gsd/commands/gsd/ns-context.md',
            '.claude/gsd/commands/gsd/ns-ideate.md',
            '.claude/gsd/commands/gsd/ns-manage.md',
            '.claude/gsd/commands/gsd/ns-project.md',
            '.claude/gsd/commands/gsd/ns-review.md',
            '.claude/gsd/commands/gsd/ns-workflow.md',
            '.claude/gsd/commands/gsd/pause-work.md',
            '.claude/gsd/commands/gsd/phase.md',
            '.claude/gsd/commands/gsd/plan-phase.md',
            '.claude/gsd/commands/gsd/plan-review-convergence.md',
            '.claude/gsd/commands/gsd/pr-branch.md',
            '.claude/gsd/commands/gsd/profile-user.md',
            '.claude/gsd/commands/gsd/progress.md',
            '.claude/gsd/commands/gsd/quick.md',
            '.claude/gsd/commands/gsd/resume-work.md',
            '.claude/gsd/commands/gsd/review-backlog.md',
            '.claude/gsd/commands/gsd/review.md',
            '.claude/gsd/commands/gsd/secure-phase.md',
            '.claude/gsd/commands/gsd/settings.md',
            '.claude/gsd/commands/gsd/ship.md',
            '.claude/gsd/commands/gsd/sketch.md',
            '.claude/gsd/commands/gsd/spec-phase.md',
            '.claude/gsd/commands/gsd/spike.md',
            '.claude/gsd/commands/gsd/stats.md',
            '.claude/gsd/commands/gsd/surface.md',
            '.claude/gsd/commands/gsd/thread.md',
            '.claude/gsd/commands/gsd/ui-phase.md',
            '.claude/gsd/commands/gsd/ui-review.md',
            '.claude/gsd/commands/gsd/ultraplan-phase.md',
            '.claude/gsd/commands/gsd/undo.md',
            '.claude/gsd/commands/gsd/update.md',
            '.claude/gsd/commands/gsd/validate-phase.md',
            '.claude/gsd/commands/gsd/verify-work.md',
            '.claude/gsd/commands/gsd/workspace.md',
            '.claude/gsd/commands/gsd/workstreams.md',
            '.claude/gsd/get-shit-done/bin/check-latest-version.cjs',
            '.claude/gsd/get-shit-done/bin/gsd-tools.cjs',
            '.claude/gsd/get-shit-done/bin/lib/active-workstream-store.cjs',
            '.claude/gsd/get-shit-done/bin/lib/adr-parser.cjs',
            '.claude/gsd/get-shit-done/bin/lib/artifacts.cjs',
            '.claude/gsd/get-shit-done/bin/lib/audit.cjs',
            '.claude/gsd/get-shit-done/bin/lib/cjs-command-router-adapter.cjs',
            '.claude/gsd/get-shit-done/bin/lib/cjs-sdk-bridge.cjs',
            '.claude/gsd/get-shit-done/bin/lib/clusters.cjs',
            '.claude/gsd/get-shit-done/bin/lib/code-review-flags.cjs',
            '.claude/gsd/get-shit-done/bin/lib/command-aliases.generated.cjs',
            '.claude/gsd/get-shit-done/bin/lib/command-routing-hub.cjs',
            '.claude/gsd/get-shit-done/bin/lib/commands.cjs',
            '.claude/gsd/get-shit-done/bin/lib/config-schema.cjs',
            '.claude/gsd/get-shit-done/bin/lib/config.cjs',
            '.claude/gsd/get-shit-done/bin/lib/configuration.generated.cjs',
            '.claude/gsd/get-shit-done/bin/lib/context-utilization.cjs',
            '.claude/gsd/get-shit-done/bin/lib/core.cjs',
            '.claude/gsd/get-shit-done/bin/lib/decisions.cjs',
            '.claude/gsd/get-shit-done/bin/lib/decisions.generated.cjs',
            '.claude/gsd/get-shit-done/bin/lib/docs.cjs',
            '.claude/gsd/get-shit-done/bin/lib/drift.cjs',
            '.claude/gsd/get-shit-done/bin/lib/fallow-runner.cjs',
            '.claude/gsd/get-shit-done/bin/lib/frontmatter.cjs',
            '.claude/gsd/get-shit-done/bin/lib/gap-checker.cjs',
            '.claude/gsd/get-shit-done/bin/lib/graphify.cjs',
            '.claude/gsd/get-shit-done/bin/lib/gsd2-import.cjs',
            '.claude/gsd/get-shit-done/bin/lib/init-command-router.cjs',
            '.claude/gsd/get-shit-done/bin/lib/init.cjs',
            '.claude/gsd/get-shit-done/bin/lib/install-profiles.cjs',
            '.claude/gsd/get-shit-done/bin/lib/installer-migration-authoring.cjs',
            '.claude/gsd/get-shit-done/bin/lib/installer-migration-report.cjs',
            '.claude/gsd/get-shit-done/bin/lib/installer-migrations.cjs',
            '.claude/gsd/get-shit-done/bin/lib/installer-migrations/000-first-time-baseline.cjs',
            '.claude/gsd/get-shit-done/bin/lib/installer-migrations/001-legacy-orphan-files.cjs',
            '.claude/gsd/get-shit-done/bin/lib/installer-migrations/002-codex-legacy-hooks-json.cjs',
            '.claude/gsd/get-shit-done/bin/lib/intel.cjs',
            '.claude/gsd/get-shit-done/bin/lib/learnings.cjs',
            '.claude/gsd/get-shit-done/bin/lib/milestone.cjs',
            '.claude/gsd/get-shit-done/bin/lib/model-catalog.cjs',
            '.claude/gsd/get-shit-done/bin/lib/model-profiles.cjs',
            '.claude/gsd/get-shit-done/bin/lib/phase-command-router.cjs',
            '.claude/gsd/get-shit-done/bin/lib/phase.cjs',
            '.claude/gsd/get-shit-done/bin/lib/phases-command-router.cjs',
            '.claude/gsd/get-shit-done/bin/lib/plan-scan.cjs',
            '.claude/gsd/get-shit-done/bin/lib/plan-scan.generated.cjs',
            '.claude/gsd/get-shit-done/bin/lib/planning-workspace.cjs',
            '.claude/gsd/get-shit-done/bin/lib/profile-output.cjs',
            '.claude/gsd/get-shit-done/bin/lib/profile-pipeline.cjs',
            '.claude/gsd/get-shit-done/bin/lib/project-root.generated.cjs',
            '.claude/gsd/get-shit-done/bin/lib/prompt-budget.cjs',
            '.claude/gsd/get-shit-done/bin/lib/review-reviewer-selection.cjs',
            '.claude/gsd/get-shit-done/bin/lib/roadmap-command-router.cjs',
            '.claude/gsd/get-shit-done/bin/lib/roadmap.cjs',
            '.claude/gsd/get-shit-done/bin/lib/runtime-artifact-layout.cjs',
            '.claude/gsd/get-shit-done/bin/lib/runtime-homes.cjs',
            '.claude/gsd/get-shit-done/bin/lib/runtime-slash.cjs',
            '.claude/gsd/get-shit-done/bin/lib/schema-detect.cjs',
            '.claude/gsd/get-shit-done/bin/lib/schema-detect.generated.cjs',
            '.claude/gsd/get-shit-done/bin/lib/secrets.cjs',
            '.claude/gsd/get-shit-done/bin/lib/secrets.generated.cjs',
            '.claude/gsd/get-shit-done/bin/lib/security.cjs',
            '.claude/gsd/get-shit-done/bin/lib/shell-command-projection.cjs',
            '.claude/gsd/get-shit-done/bin/lib/state-command-router.cjs',
            '.claude/gsd/get-shit-done/bin/lib/state-document.cjs',
            '.claude/gsd/get-shit-done/bin/lib/state-document.generated.cjs',
            '.claude/gsd/get-shit-done/bin/lib/state.cjs',
            '.claude/gsd/get-shit-done/bin/lib/surface.cjs',
            '.claude/gsd/get-shit-done/bin/lib/template.cjs',
            '.claude/gsd/get-shit-done/bin/lib/uat.cjs',
            '.claude/gsd/get-shit-done/bin/lib/validate-command-router.cjs',
            '.claude/gsd/get-shit-done/bin/lib/verify-command-router.cjs',
            '.claude/gsd/get-shit-done/bin/lib/verify.cjs',
            '.claude/gsd/get-shit-done/bin/lib/workstream-inventory-builder.generated.cjs',
            '.claude/gsd/get-shit-done/bin/lib/workstream-inventory.cjs',
            '.claude/gsd/get-shit-done/bin/lib/workstream-name-policy.cjs',
            '.claude/gsd/get-shit-done/bin/lib/workstream-name-policy.generated.cjs',
            '.claude/gsd/get-shit-done/bin/lib/workstream.cjs',
            '.claude/gsd/get-shit-done/bin/lib/worktree-safety.cjs',
            '.claude/gsd/get-shit-done/bin/verify-reapply-patches.cjs',
            '.claude/gsd/get-shit-done/contexts/dev.md',
            '.claude/gsd/get-shit-done/contexts/research.md',
            '.claude/gsd/get-shit-done/contexts/review.md',
            '.claude/gsd/get-shit-done/references/agent-contracts.md',
            '.claude/gsd/get-shit-done/references/ai-evals.md',
            '.claude/gsd/get-shit-done/references/ai-frameworks.md',
            '.claude/gsd/get-shit-done/references/artifact-types.md',
            '.claude/gsd/get-shit-done/references/autonomous-smart-discuss.md',
            '.claude/gsd/get-shit-done/references/checkpoints.md',
            '.claude/gsd/get-shit-done/references/common-bug-patterns.md',
            '.claude/gsd/get-shit-done/references/context-budget.md',
            '.claude/gsd/get-shit-done/references/continuation-format.md',
            '.claude/gsd/get-shit-done/references/debugger-philosophy.md',
            '.claude/gsd/get-shit-done/references/decimal-phase-calculation.md',
            '.claude/gsd/get-shit-done/references/doc-conflict-engine.md',
            '.claude/gsd/get-shit-done/references/domain-probes.md',
            '.claude/gsd/get-shit-done/references/execute-mvp-tdd.md',
            '.claude/gsd/get-shit-done/references/executor-examples.md',
            '.claude/gsd/get-shit-done/references/few-shot-examples/plan-checker.md',
            '.claude/gsd/get-shit-done/references/few-shot-examples/verifier.md',
            '.claude/gsd/get-shit-done/references/gate-prompts.md',
            '.claude/gsd/get-shit-done/references/gates.md',
            '.claude/gsd/get-shit-done/references/git-integration.md',
            '.claude/gsd/get-shit-done/references/git-planning-commit.md',
            '.claude/gsd/get-shit-done/references/ios-scaffold.md',
            '.claude/gsd/get-shit-done/references/mandatory-initial-read.md',
            '.claude/gsd/get-shit-done/references/model-profile-resolution.md',
            '.claude/gsd/get-shit-done/references/model-profiles.md',
            '.claude/gsd/get-shit-done/references/mvp-concepts.md',
            '.claude/gsd/get-shit-done/references/phase-argument-parsing.md',
            '.claude/gsd/get-shit-done/references/planner-antipatterns.md',
            '.claude/gsd/get-shit-done/references/planner-chunked.md',
            '.claude/gsd/get-shit-done/references/planner-gap-closure.md',
            '.claude/gsd/get-shit-done/references/planner-graphify-auto-update.md',
            '.claude/gsd/get-shit-done/references/planner-human-verify-mode.md',
            '.claude/gsd/get-shit-done/references/planner-mvp-mode.md',
            '.claude/gsd/get-shit-done/references/planner-reviews.md',
            '.claude/gsd/get-shit-done/references/planner-revision.md',
            '.claude/gsd/get-shit-done/references/planner-source-audit.md',
            '.claude/gsd/get-shit-done/references/planning-config.md',
            '.claude/gsd/get-shit-done/references/project-skills-discovery.md',
            '.claude/gsd/get-shit-done/references/questioning.md',
            '.claude/gsd/get-shit-done/references/revision-loop.md',
            '.claude/gsd/get-shit-done/references/scout-codebase.md',
            '.claude/gsd/get-shit-done/references/skeleton-template.md',
            '.claude/gsd/get-shit-done/references/sketch-interactivity.md',
            '.claude/gsd/get-shit-done/references/sketch-theme-system.md',
            '.claude/gsd/get-shit-done/references/sketch-tooling.md',
            '.claude/gsd/get-shit-done/references/sketch-variant-patterns.md',
            '.claude/gsd/get-shit-done/references/spidr-splitting.md',
            '.claude/gsd/get-shit-done/references/tdd.md',
            '.claude/gsd/get-shit-done/references/thinking-models-debug.md',
            '.claude/gsd/get-shit-done/references/thinking-models-execution.md',
            '.claude/gsd/get-shit-done/references/thinking-models-planning.md',
            '.claude/gsd/get-shit-done/references/thinking-models-research.md',
            '.claude/gsd/get-shit-done/references/thinking-models-verification.md',
            '.claude/gsd/get-shit-done/references/thinking-partner.md',
            '.claude/gsd/get-shit-done/references/ui-brand.md',
            '.claude/gsd/get-shit-done/references/universal-anti-patterns.md',
            '.claude/gsd/get-shit-done/references/user-profiling.md',
            '.claude/gsd/get-shit-done/references/user-story-template.md',
            '.claude/gsd/get-shit-done/references/verification-overrides.md',
            '.claude/gsd/get-shit-done/references/verification-patterns.md',
            '.claude/gsd/get-shit-done/references/verify-mvp-mode.md',
            '.claude/gsd/get-shit-done/references/workstream-flag.md',
            '.claude/gsd/get-shit-done/references/worktree-path-safety.md',
            '.claude/gsd/get-shit-done/templates/AI-SPEC.md',
            '.claude/gsd/get-shit-done/templates/DEBUG.md',
            '.claude/gsd/get-shit-done/templates/README.md',
            '.claude/gsd/get-shit-done/templates/SECURITY.md',
            '.claude/gsd/get-shit-done/templates/UAT.md',
            '.claude/gsd/get-shit-done/templates/UI-SPEC.md',
            '.claude/gsd/get-shit-done/templates/VALIDATION.md',
            '.claude/gsd/get-shit-done/templates/claude-md.md',
            '.claude/gsd/get-shit-done/templates/codebase/architecture.md',
            '.claude/gsd/get-shit-done/templates/codebase/concerns.md',
            '.claude/gsd/get-shit-done/templates/codebase/conventions.md',
            '.claude/gsd/get-shit-done/templates/codebase/integrations.md',
            '.claude/gsd/get-shit-done/templates/codebase/stack.md',
            '.claude/gsd/get-shit-done/templates/codebase/structure.md',
            '.claude/gsd/get-shit-done/templates/codebase/testing.md',
            '.claude/gsd/get-shit-done/templates/config.json',
            '.claude/gsd/get-shit-done/templates/context.md',
            '.claude/gsd/get-shit-done/templates/continue-here.md',
            '.claude/gsd/get-shit-done/templates/copilot-instructions.md',
            '.claude/gsd/get-shit-done/templates/debug-subagent-prompt.md',
            '.claude/gsd/get-shit-done/templates/dev-preferences.md',
            '.claude/gsd/get-shit-done/templates/discovery.md',
            '.claude/gsd/get-shit-done/templates/discussion-log.md',
            '.claude/gsd/get-shit-done/templates/milestone-archive.md',
            '.claude/gsd/get-shit-done/templates/milestone.md',
            '.claude/gsd/get-shit-done/templates/phase-prompt.md',
            '.claude/gsd/get-shit-done/templates/planner-subagent-prompt.md',
            '.claude/gsd/get-shit-done/templates/project.md',
            '.claude/gsd/get-shit-done/templates/requirements.md',
            '.claude/gsd/get-shit-done/templates/research-project/ARCHITECTURE.md',
            '.claude/gsd/get-shit-done/templates/research-project/FEATURES.md',
            '.claude/gsd/get-shit-done/templates/research-project/PITFALLS.md',
            '.claude/gsd/get-shit-done/templates/research-project/STACK.md',
            '.claude/gsd/get-shit-done/templates/research-project/SUMMARY.md',
            '.claude/gsd/get-shit-done/templates/research.md',
            '.claude/gsd/get-shit-done/templates/retrospective.md',
            '.claude/gsd/get-shit-done/templates/roadmap.md',
            '.claude/gsd/get-shit-done/templates/spec.md',
            '.claude/gsd/get-shit-done/templates/state.md',
            '.claude/gsd/get-shit-done/templates/summary-complex.md',
            '.claude/gsd/get-shit-done/templates/summary-minimal.md',
            '.claude/gsd/get-shit-done/templates/summary-standard.md',
            '.claude/gsd/get-shit-done/templates/summary.md',
            '.claude/gsd/get-shit-done/templates/user-profile.md',
            '.claude/gsd/get-shit-done/templates/user-setup.md',
            '.claude/gsd/get-shit-done/templates/verification-report.md',
            '.claude/gsd/get-shit-done/workflows/add-backlog.md',
            '.claude/gsd/get-shit-done/workflows/add-phase.md',
            '.claude/gsd/get-shit-done/workflows/add-tests.md',
            '.claude/gsd/get-shit-done/workflows/add-todo.md',
            '.claude/gsd/get-shit-done/workflows/ai-integration-phase.md',
            '.claude/gsd/get-shit-done/workflows/analyze-dependencies.md',
            '.claude/gsd/get-shit-done/workflows/audit-fix.md',
            '.claude/gsd/get-shit-done/workflows/audit-milestone.md',
            '.claude/gsd/get-shit-done/workflows/audit-uat.md',
            '.claude/gsd/get-shit-done/workflows/autonomous.md',
            '.claude/gsd/get-shit-done/workflows/check-todos.md',
            '.claude/gsd/get-shit-done/workflows/cleanup.md',
            '.claude/gsd/get-shit-done/workflows/code-review-fix.md',
            '.claude/gsd/get-shit-done/workflows/code-review.md',
            '.claude/gsd/get-shit-done/workflows/complete-milestone.md',
            '.claude/gsd/get-shit-done/workflows/debug.md',
            '.claude/gsd/get-shit-done/workflows/diagnose-issues.md',
            '.claude/gsd/get-shit-done/workflows/discovery-phase.md',
            '.claude/gsd/get-shit-done/workflows/discuss-phase-assumptions.md',
            '.claude/gsd/get-shit-done/workflows/discuss-phase-power.md',
            '.claude/gsd/get-shit-done/workflows/discuss-phase.md',
            '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/advisor.md',
            '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/all.md',
            '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/analyze.md',
            '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/auto.md',
            '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/batch.md',
            '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/chain.md',
            '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/default.md',
            '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/power.md',
            '.claude/gsd/get-shit-done/workflows/discuss-phase/modes/text.md',
            '.claude/gsd/get-shit-done/workflows/discuss-phase/templates/checkpoint.json',
            '.claude/gsd/get-shit-done/workflows/discuss-phase/templates/context.md',
            '.claude/gsd/get-shit-done/workflows/discuss-phase/templates/discussion-log.md',
            '.claude/gsd/get-shit-done/workflows/do.md',
            '.claude/gsd/get-shit-done/workflows/docs-update.md',
            '.claude/gsd/get-shit-done/workflows/edit-phase.md',
            '.claude/gsd/get-shit-done/workflows/eval-review.md',
            '.claude/gsd/get-shit-done/workflows/execute-phase.md',
            '.claude/gsd/get-shit-done/workflows/execute-phase/steps/codebase-drift-gate.md',
            '.claude/gsd/get-shit-done/workflows/execute-phase/steps/per-plan-worktree-gate.md',
            '.claude/gsd/get-shit-done/workflows/execute-phase/steps/post-merge-gate.md',
            '.claude/gsd/get-shit-done/workflows/execute-plan.md',
            '.claude/gsd/get-shit-done/workflows/explore.md',
            '.claude/gsd/get-shit-done/workflows/extract-learnings.md',
            '.claude/gsd/get-shit-done/workflows/fast.md',
            '.claude/gsd/get-shit-done/workflows/forensics.md',
            '.claude/gsd/get-shit-done/workflows/graduation.md',
            '.claude/gsd/get-shit-done/workflows/health.md',
            '.claude/gsd/get-shit-done/workflows/help.md',
            '.claude/gsd/get-shit-done/workflows/help/modes/brief.md',
            '.claude/gsd/get-shit-done/workflows/help/modes/default.md',
            '.claude/gsd/get-shit-done/workflows/help/modes/full.md',
            '.claude/gsd/get-shit-done/workflows/help/modes/topic.md',
            '.claude/gsd/get-shit-done/workflows/import.md',
            '.claude/gsd/get-shit-done/workflows/inbox.md',
            '.claude/gsd/get-shit-done/workflows/ingest-docs.md',
            '.claude/gsd/get-shit-done/workflows/insert-phase.md',
            '.claude/gsd/get-shit-done/workflows/list-phase-assumptions.md',
            '.claude/gsd/get-shit-done/workflows/list-workspaces.md',
            '.claude/gsd/get-shit-done/workflows/manager.md',
            '.claude/gsd/get-shit-done/workflows/map-codebase.md',
            '.claude/gsd/get-shit-done/workflows/milestone-summary.md',
            '.claude/gsd/get-shit-done/workflows/mvp-phase.md',
            '.claude/gsd/get-shit-done/workflows/new-milestone.md',
            '.claude/gsd/get-shit-done/workflows/new-project.md',
            '.claude/gsd/get-shit-done/workflows/new-workspace.md',
            '.claude/gsd/get-shit-done/workflows/next.md',
            '.claude/gsd/get-shit-done/workflows/node-repair.md',
            '.claude/gsd/get-shit-done/workflows/note.md',
            '.claude/gsd/get-shit-done/workflows/pause-work.md',
            '.claude/gsd/get-shit-done/workflows/plan-milestone-gaps.md',
            '.claude/gsd/get-shit-done/workflows/plan-phase.md',
            '.claude/gsd/get-shit-done/workflows/plan-review-convergence.md',
            '.claude/gsd/get-shit-done/workflows/plant-seed.md',
            '.claude/gsd/get-shit-done/workflows/pr-branch.md',
            '.claude/gsd/get-shit-done/workflows/profile-user.md',
            '.claude/gsd/get-shit-done/workflows/progress.md',
            '.claude/gsd/get-shit-done/workflows/quick.md',
            '.claude/gsd/get-shit-done/workflows/reapply-patches.md',
            '.claude/gsd/get-shit-done/workflows/remove-phase.md',
            '.claude/gsd/get-shit-done/workflows/remove-workspace.md',
            '.claude/gsd/get-shit-done/workflows/resume-project.md',
            '.claude/gsd/get-shit-done/workflows/review.md',
            '.claude/gsd/get-shit-done/workflows/scan.md',
            '.claude/gsd/get-shit-done/workflows/secure-phase.md',
            '.claude/gsd/get-shit-done/workflows/session-report.md',
            '.claude/gsd/get-shit-done/workflows/settings-advanced.md',
            '.claude/gsd/get-shit-done/workflows/settings-integrations.md',
            '.claude/gsd/get-shit-done/workflows/settings.md',
            '.claude/gsd/get-shit-done/workflows/ship.md',
            '.claude/gsd/get-shit-done/workflows/sketch-wrap-up.md',
            '.claude/gsd/get-shit-done/workflows/sketch.md',
            '.claude/gsd/get-shit-done/workflows/spec-phase.md',
            '.claude/gsd/get-shit-done/workflows/spike-wrap-up.md',
            '.claude/gsd/get-shit-done/workflows/spike.md',
            '.claude/gsd/get-shit-done/workflows/stats.md',
            '.claude/gsd/get-shit-done/workflows/sync-skills.md',
            '.claude/gsd/get-shit-done/workflows/thread.md',
            '.claude/gsd/get-shit-done/workflows/transition.md',
            '.claude/gsd/get-shit-done/workflows/ui-phase.md',
            '.claude/gsd/get-shit-done/workflows/ui-review.md',
            '.claude/gsd/get-shit-done/workflows/ultraplan-phase.md',
            '.claude/gsd/get-shit-done/workflows/undo.md',
            '.claude/gsd/get-shit-done/workflows/update.md',
            '.claude/gsd/get-shit-done/workflows/validate-phase.md',
            '.claude/gsd/get-shit-done/workflows/verify-phase.md',
            '.claude/gsd/get-shit-done/workflows/verify-work.md',
            '.claude/gsd/hooks/gsd-check-update-worker.js',
            '.claude/gsd/hooks/gsd-check-update.js',
            '.claude/gsd/hooks/gsd-context-monitor.js',
            '.claude/gsd/hooks/gsd-graphify-update.sh',
            '.claude/gsd/hooks/gsd-phase-boundary.sh',
            '.claude/gsd/hooks/gsd-prompt-guard.js',
            '.claude/gsd/hooks/gsd-read-guard.js',
            '.claude/gsd/hooks/gsd-read-injection-scanner.js',
            '.claude/gsd/hooks/gsd-session-state.sh',
            '.claude/gsd/hooks/gsd-statusline.js',
            '.claude/gsd/hooks/gsd-update-banner.js',
            '.claude/gsd/hooks/gsd-validate-commit.sh',
            '.claude/gsd/hooks/gsd-workflow-guard.js',
            '.claude/gsd/hooks/lib/git-cmd.js',
            '.claude/gsd/hooks/lib/gsd-graphify-rebuild.sh',
            '.claude/skills/brainstorming/SKILL.md',
            '.claude/skills/brainstorming/builder-check-prompt.md',
            '.claude/skills/brainstorming/scripts/frame-template.html',
            '.claude/skills/brainstorming/scripts/helper.js',
            '.claude/skills/brainstorming/scripts/server.cjs',
            '.claude/skills/brainstorming/scripts/start-server.sh',
            '.claude/skills/brainstorming/scripts/stop-server.sh',
            '.claude/skills/brainstorming/visual-companion.md',
            '.claude/skills/diagnosing-superpowers/SKILL.md',
            '.claude/skills/diagnosing-superpowers/prompts/analyst-common.md',
            '.claude/skills/diagnosing-superpowers/prompts/cost-and-time.md',
            '.claude/skills/diagnosing-superpowers/prompts/plan-adherence.md',
            '.claude/skills/diagnosing-superpowers/prompts/quality-evidence.md',
            '.claude/skills/diagnosing-superpowers/prompts/repeated-work.md',
            '.claude/skills/diagnosing-superpowers/prompts/request-conflicts.md',
            '.claude/skills/diagnosing-superpowers/prompts/scrub-audit.md',
            '.claude/skills/diagnosing-superpowers/prompts/scrub.md',
            '.claude/skills/diagnosing-superpowers/prompts/similar-session.md',
            '.claude/skills/diagnosing-superpowers/prompts/skill-timeline.md',
            '.claude/skills/diagnosing-superpowers/prompts/stumbles.md',
            '.claude/skills/diagnosing-superpowers/references/context-safety.md',
            '.claude/skills/diagnosing-superpowers/references/github-issues.md',
            '.claude/skills/diagnosing-superpowers/references/redaction-policy.md',
            '.claude/skills/diagnosing-superpowers/references/session-discovery.md',
            '.claude/skills/diagnosing-superpowers/templates/bundle-README.md',
            '.claude/skills/diagnosing-superpowers/templates/case.md',
            '.claude/skills/diagnosing-superpowers/templates/issue.md',
            '.claude/skills/diagnosing-superpowers/templates/report.md',
            '.claude/skills/dispatching-parallel-agents/SKILL.md',
            '.claude/skills/executing-plans/SKILL.md',
            '.claude/skills/executing-plans/scripts/task-done',
            '.claude/skills/executing-plans/scripts/task-start',
            '.claude/skills/finishing-a-development-branch/SKILL.md',
            '.claude/skills/receiving-code-review/SKILL.md',
            '.claude/skills/requesting-code-review/SKILL.md',
            '.claude/skills/requesting-code-review/code-reviewer.md',
            '.claude/skills/subagent-driven-development/SKILL.md',
            '.claude/skills/subagent-driven-development/implementer-prompt.md',
            '.claude/skills/subagent-driven-development/re-review-prompt.md',
            '.claude/skills/subagent-driven-development/references/batching.md',
            '.claude/skills/subagent-driven-development/references/branch-guard.md',
            '.claude/skills/subagent-driven-development/references/cannot-verify.md',
            '.claude/skills/subagent-driven-development/references/final-review.md',
            '.claude/skills/subagent-driven-development/references/fix-loop.md',
            '.claude/skills/subagent-driven-development/references/handling-reports.md',
            '.claude/skills/subagent-driven-development/references/preflight.md',
            '.claude/skills/subagent-driven-development/references/resuming.md',
            '.claude/skills/subagent-driven-development/scripts/review-package',
            '.claude/skills/subagent-driven-development/scripts/sdd-repo',
            '.claude/skills/subagent-driven-development/scripts/sdd-workspace',
            '.claude/skills/subagent-driven-development/scripts/task-brief',
            '.claude/skills/subagent-driven-development/task-reviewer-prompt.md',
            '.claude/skills/superpowers-LICENSE.txt',
            '.claude/skills/systematic-debugging/SKILL.md',
            '.claude/skills/systematic-debugging/condition-based-waiting-example.ts',
            '.claude/skills/systematic-debugging/condition-based-waiting.md',
            '.claude/skills/systematic-debugging/defense-in-depth.md',
            '.claude/skills/systematic-debugging/find-polluter.sh',
            '.claude/skills/systematic-debugging/root-cause-tracing.md',
            '.claude/skills/test-driven-development/SKILL.md',
            '.claude/skills/test-driven-development/writing-good-tests.md',
            '.claude/skills/using-git-worktrees/SKILL.md',
            '.claude/skills/using-superpowers/SKILL.md',
            '.claude/skills/using-superpowers/references/antigravity-tools.md',
            '.claude/skills/using-superpowers/references/claude-code-tools.md',
            '.claude/skills/using-superpowers/references/codex-tools.md',
            '.claude/skills/using-superpowers/references/gemini-tools.md',
            '.claude/skills/using-superpowers/references/hermes-tools.md',
            '.claude/skills/using-superpowers/references/muse-tools.md',
            '.claude/skills/using-superpowers/references/pi-tools.md',
            '.claude/skills/verification-before-completion/SKILL.md',
            '.claude/skills/writing-plans/SKILL.md',
            '.claude/skills/writing-skills/SKILL.md',
            '.claude/skills/writing-skills/references/CLAUDE_MD_TESTING.md',
            '.claude/skills/writing-skills/references/anthropic-best-practices.md',
            '.claude/skills/writing-skills/references/bulletproofing.md',
            '.claude/skills/writing-skills/references/discovery.md',
            '.claude/skills/writing-skills/references/flowcharts.md',
            '.claude/skills/writing-skills/references/graphviz-conventions.dot',
            '.claude/skills/writing-skills/references/persuasion-principles.md',
            '.claude/skills/writing-skills/references/testing-skills-with-subagents.md',
            '.claude/skills/writing-skills/render-graphs.js',
            '.planning/STATE.md',
            'scripts/empire_audit_recount.py',
            'tests/test_empire_audit_recount.py',
            'state/council-record-2026-12-25.json',
            'scripts/agent_registration_audit.py',
            'tests/test_agent_registration_audit.py',
            'state/agent-registration-audit.json',
            '.claude/skills/academy-guide/LICENSE.txt',
            '.claude/skills/academy-guide/SKILL.md',
            '.claude/skills/algorithmic-art/LICENSE.txt',
            '.claude/skills/algorithmic-art/SKILL.md',
            '.claude/skills/algorithmic-art/templates/generator_template.js',
            '.claude/skills/algorithmic-art/templates/viewer.html',
            '.claude/skills/brand-guidelines/LICENSE.txt',
            '.claude/skills/brand-guidelines/SKILL.md',
            '.claude/skills/canvas-design/LICENSE.txt',
            '.claude/skills/canvas-design/SKILL.md',
            '.claude/skills/canvas-design/canvas-fonts/ArsenalSC-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/ArsenalSC-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/BigShoulders-Bold.ttf',
            '.claude/skills/canvas-design/canvas-fonts/BigShoulders-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/BigShoulders-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/Boldonse-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/Boldonse-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/BricolageGrotesque-Bold.ttf',
            '.claude/skills/canvas-design/canvas-fonts/BricolageGrotesque-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/BricolageGrotesque-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/CrimsonPro-Bold.ttf',
            '.claude/skills/canvas-design/canvas-fonts/CrimsonPro-Italic.ttf',
            '.claude/skills/canvas-design/canvas-fonts/CrimsonPro-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/CrimsonPro-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/DMMono-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/DMMono-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/EricaOne-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/EricaOne-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/GeistMono-Bold.ttf',
            '.claude/skills/canvas-design/canvas-fonts/GeistMono-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/GeistMono-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/Gloock-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/Gloock-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/IBMPlexMono-Bold.ttf',
            '.claude/skills/canvas-design/canvas-fonts/IBMPlexMono-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/IBMPlexMono-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/IBMPlexSerif-Bold.ttf',
            '.claude/skills/canvas-design/canvas-fonts/IBMPlexSerif-BoldItalic.ttf',
            '.claude/skills/canvas-design/canvas-fonts/IBMPlexSerif-Italic.ttf',
            '.claude/skills/canvas-design/canvas-fonts/IBMPlexSerif-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/InstrumentSans-Bold.ttf',
            '.claude/skills/canvas-design/canvas-fonts/InstrumentSans-BoldItalic.ttf',
            '.claude/skills/canvas-design/canvas-fonts/InstrumentSans-Italic.ttf',
            '.claude/skills/canvas-design/canvas-fonts/InstrumentSans-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/InstrumentSans-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/InstrumentSerif-Italic.ttf',
            '.claude/skills/canvas-design/canvas-fonts/InstrumentSerif-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/Italiana-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/Italiana-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/JetBrainsMono-Bold.ttf',
            '.claude/skills/canvas-design/canvas-fonts/JetBrainsMono-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/JetBrainsMono-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/Jura-Light.ttf',
            '.claude/skills/canvas-design/canvas-fonts/Jura-Medium.ttf',
            '.claude/skills/canvas-design/canvas-fonts/Jura-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/LibreBaskerville-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/LibreBaskerville-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/Lora-Bold.ttf',
            '.claude/skills/canvas-design/canvas-fonts/Lora-BoldItalic.ttf',
            '.claude/skills/canvas-design/canvas-fonts/Lora-Italic.ttf',
            '.claude/skills/canvas-design/canvas-fonts/Lora-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/Lora-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/NationalPark-Bold.ttf',
            '.claude/skills/canvas-design/canvas-fonts/NationalPark-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/NationalPark-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/NothingYouCouldDo-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/NothingYouCouldDo-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/Outfit-Bold.ttf',
            '.claude/skills/canvas-design/canvas-fonts/Outfit-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/Outfit-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/PixelifySans-Medium.ttf',
            '.claude/skills/canvas-design/canvas-fonts/PixelifySans-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/PoiretOne-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/PoiretOne-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/RedHatMono-Bold.ttf',
            '.claude/skills/canvas-design/canvas-fonts/RedHatMono-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/RedHatMono-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/Silkscreen-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/Silkscreen-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/SmoochSans-Medium.ttf',
            '.claude/skills/canvas-design/canvas-fonts/SmoochSans-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/Tektur-Medium.ttf',
            '.claude/skills/canvas-design/canvas-fonts/Tektur-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/Tektur-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/WorkSans-Bold.ttf',
            '.claude/skills/canvas-design/canvas-fonts/WorkSans-BoldItalic.ttf',
            '.claude/skills/canvas-design/canvas-fonts/WorkSans-Italic.ttf',
            '.claude/skills/canvas-design/canvas-fonts/WorkSans-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/WorkSans-Regular.ttf',
            '.claude/skills/canvas-design/canvas-fonts/YoungSerif-OFL.txt',
            '.claude/skills/canvas-design/canvas-fonts/YoungSerif-Regular.ttf',
            '.claude/skills/claude-api/LICENSE.txt',
            '.claude/skills/claude-api/SKILL.md',
            '.claude/skills/claude-api/csharp/claude-api/README.md',
            '.claude/skills/claude-api/csharp/claude-api/batches.md',
            '.claude/skills/claude-api/csharp/claude-api/content-and-headers.md',
            '.claude/skills/claude-api/csharp/claude-api/files-api.md',
            '.claude/skills/claude-api/csharp/claude-api/opentelemetry.md',
            '.claude/skills/claude-api/csharp/claude-api/streaming.md',
            '.claude/skills/claude-api/csharp/claude-api/tool-use.md',
            '.claude/skills/claude-api/csharp/managed-agents/README.md',
            '.claude/skills/claude-api/curl/examples.md',
            '.claude/skills/claude-api/curl/managed-agents.md',
            '.claude/skills/claude-api/go/claude-api/README.md',
            '.claude/skills/claude-api/go/claude-api/batches.md',
            '.claude/skills/claude-api/go/claude-api/files-api.md',
            '.claude/skills/claude-api/go/claude-api/opentelemetry.md',
            '.claude/skills/claude-api/go/claude-api/streaming.md',
            '.claude/skills/claude-api/go/claude-api/tool-use.md',
            '.claude/skills/claude-api/go/managed-agents/README.md',
            '.claude/skills/claude-api/java/claude-api/README.md',
            '.claude/skills/claude-api/java/claude-api/batches.md',
            '.claude/skills/claude-api/java/claude-api/files-api.md',
            '.claude/skills/claude-api/java/claude-api/opentelemetry.md',
            '.claude/skills/claude-api/java/claude-api/streaming.md',
            '.claude/skills/claude-api/java/claude-api/tool-use.md',
            '.claude/skills/claude-api/java/managed-agents/README.md',
            '.claude/skills/claude-api/php/claude-api/README.md',
            '.claude/skills/claude-api/php/claude-api/batches.md',
            '.claude/skills/claude-api/php/claude-api/client-options.md',
            '.claude/skills/claude-api/php/claude-api/files-api.md',
            '.claude/skills/claude-api/php/claude-api/opentelemetry.md',
            '.claude/skills/claude-api/php/claude-api/streaming.md',
            '.claude/skills/claude-api/php/claude-api/tool-use.md',
            '.claude/skills/claude-api/php/managed-agents/README.md',
            '.claude/skills/claude-api/python/claude-api/README.md',
            '.claude/skills/claude-api/python/claude-api/batches.md',
            '.claude/skills/claude-api/python/claude-api/files-api.md',
            '.claude/skills/claude-api/python/claude-api/opentelemetry.md',
            '.claude/skills/claude-api/python/claude-api/sdk-upgrade.md',
            '.claude/skills/claude-api/python/claude-api/streaming.md',
            '.claude/skills/claude-api/python/claude-api/tool-use.md',
            '.claude/skills/claude-api/python/managed-agents/README.md',
            '.claude/skills/claude-api/ruby/claude-api/README.md',
            '.claude/skills/claude-api/ruby/claude-api/batches.md',
            '.claude/skills/claude-api/ruby/claude-api/files-api.md',
            '.claude/skills/claude-api/ruby/claude-api/opentelemetry.md',
            '.claude/skills/claude-api/ruby/claude-api/streaming.md',
            '.claude/skills/claude-api/ruby/claude-api/tool-use.md',
            '.claude/skills/claude-api/ruby/managed-agents/README.md',
            '.claude/skills/claude-api/rust/claude-api/README.md',
            '.claude/skills/claude-api/rust/claude-api/batches.md',
            '.claude/skills/claude-api/rust/claude-api/files-api.md',
            '.claude/skills/claude-api/rust/claude-api/streaming.md',
            '.claude/skills/claude-api/rust/claude-api/tool-use.md',
            '.claude/skills/claude-api/rust/managed-agents/README.md',
            '.claude/skills/claude-api/shared/admin-api.md',
            '.claude/skills/claude-api/shared/agent-design.md',
            '.claude/skills/claude-api/shared/anthropic-cli.md',
            '.claude/skills/claude-api/shared/api-version-migration.md',
            '.claude/skills/claude-api/shared/async-tools.md',
            '.claude/skills/claude-api/shared/beta-header-migration.md',
            '.claude/skills/claude-api/shared/claude-platform-on-aws.md',
            '.claude/skills/claude-api/shared/cost-optimization.md',
            '.claude/skills/claude-api/shared/error-codes.md',
            '.claude/skills/claude-api/shared/evals/build-eval.md',
            '.claude/skills/claude-api/shared/evals/cost-hillclimb.md',
            '.claude/skills/claude-api/shared/evals/eval-audit.md',
            '.claude/skills/claude-api/shared/evals/eval-hillclimb.md',
            '.claude/skills/claude-api/shared/evals/report/SCHEMA.md',
            '.claude/skills/claude-api/shared/evals/report/build-report-lite.mjs',
            '.claude/skills/claude-api/shared/evals/report/runner-scaffold.mjs',
            '.claude/skills/claude-api/shared/google-cloud-anthropic-managed.md',
            '.claude/skills/claude-api/shared/harness-audit.md',
            '.claude/skills/claude-api/shared/latency-optimization.md',
            '.claude/skills/claude-api/shared/latency-optimization/latency_probe.py',
            '.claude/skills/claude-api/shared/latency-optimization/levers.md',
            '.claude/skills/claude-api/shared/latency-optimization/measuring.md',
            '.claude/skills/claude-api/shared/latency-optimization/search.md',
            '.claude/skills/claude-api/shared/live-sources.md',
            '.claude/skills/claude-api/shared/managed-agents-api-reference.md',
            '.claude/skills/claude-api/shared/managed-agents-async-tools.md',
            '.claude/skills/claude-api/shared/managed-agents-client-patterns.md',
            '.claude/skills/claude-api/shared/managed-agents-core.md',
            '.claude/skills/claude-api/shared/managed-agents-environments.md',
            '.claude/skills/claude-api/shared/managed-agents-events.md',
            '.claude/skills/claude-api/shared/managed-agents-memory.md',
            '.claude/skills/claude-api/shared/managed-agents-multiagent.md',
            '.claude/skills/claude-api/shared/managed-agents-onboarding-from-quickstart.md',
            '.claude/skills/claude-api/shared/managed-agents-onboarding-from-url.md',
            '.claude/skills/claude-api/shared/managed-agents-onboarding.md',
            '.claude/skills/claude-api/shared/managed-agents-outcomes.md',
            '.claude/skills/claude-api/shared/managed-agents-overview.md',
            '.claude/skills/claude-api/shared/managed-agents-quickstarts/bug-hunter.md',
            '.claude/skills/claude-api/shared/managed-agents-quickstarts/contract-tracker.md',
            '.claude/skills/claude-api/shared/managed-agents-quickstarts/data-analyst.md',
            '.claude/skills/claude-api/shared/managed-agents-quickstarts/deep-researcher.md',
            '.claude/skills/claude-api/shared/managed-agents-quickstarts/field-monitor.md',
            '.claude/skills/claude-api/shared/managed-agents-quickstarts/incident-commander.md',
            '.claude/skills/claude-api/shared/managed-agents-quickstarts/sprint-retro-facilitator.md',
            '.claude/skills/claude-api/shared/managed-agents-quickstarts/stock-watchlist-scanner.md',
            '.claude/skills/claude-api/shared/managed-agents-quickstarts/structured-extractor.md',
            '.claude/skills/claude-api/shared/managed-agents-quickstarts/support-agent.md',
            '.claude/skills/claude-api/shared/managed-agents-quickstarts/support-to-eng-escalator.md',
            '.claude/skills/claude-api/shared/managed-agents-quickstarts/video-explainer-maker.md',
            '.claude/skills/claude-api/shared/managed-agents-scheduled-deployments.md',
            '.claude/skills/claude-api/shared/managed-agents-self-hosted-sandboxes.md',
            '.claude/skills/claude-api/shared/managed-agents-tools.md',
            '.claude/skills/claude-api/shared/managed-agents-webhooks.md',
            '.claude/skills/claude-api/shared/message-threads.md',
            '.claude/skills/claude-api/shared/model-migration.md',
            '.claude/skills/claude-api/shared/models.md',
            '.claude/skills/claude-api/shared/opentelemetry.md',
            '.claude/skills/claude-api/shared/platform-availability.md',
            '.claude/skills/claude-api/shared/preserved-thinking-migration.md',
            '.claude/skills/claude-api/shared/preserved-thinking-migration/causes.md',
            '.claude/skills/claude-api/shared/preserved-thinking-migration/drop_block_probe.py',
            '.claude/skills/claude-api/shared/preserved-thinking-migration/prefix_diff.py',
            '.claude/skills/claude-api/shared/prompt-audit.md',
            '.claude/skills/claude-api/shared/prompt-caching.md',
            '.claude/skills/claude-api/shared/terraform.md',
            '.claude/skills/claude-api/shared/token-counting.md',
            '.claude/skills/claude-api/shared/tool-use-concepts.md',
            '.claude/skills/claude-api/shared/user-profiles.md',
            '.claude/skills/claude-api/shared/user-profiles/profile_check.py',
            '.claude/skills/claude-api/shared/vision-coordinates.md',
            '.claude/skills/claude-api/typescript/claude-api/README.md',
            '.claude/skills/claude-api/typescript/claude-api/batches.md',
            '.claude/skills/claude-api/typescript/claude-api/files-api.md',
            '.claude/skills/claude-api/typescript/claude-api/opentelemetry.md',
            '.claude/skills/claude-api/typescript/claude-api/streaming.md',
            '.claude/skills/claude-api/typescript/claude-api/tool-use.md',
            '.claude/skills/claude-api/typescript/managed-agents/README.md',
            '.claude/skills/discernment-nudge/LICENSE.txt',
            '.claude/skills/discernment-nudge/SKILL.md',
            '.claude/skills/docx/LICENSE.txt',
            '.claude/skills/docx/SKILL.md',
            '.claude/skills/docx/scripts/__init__.py',
            '.claude/skills/docx/scripts/accept_changes.py',
            '.claude/skills/docx/scripts/comment.py',
            '.claude/skills/docx/scripts/merge_runs.py',
            '.claude/skills/docx/scripts/office/helpers/__init__.py',
            '.claude/skills/docx/scripts/office/helpers/pptx_chart.py',
            '.claude/skills/docx/scripts/office/helpers/pptx_slide.py',
            '.claude/skills/docx/scripts/office/helpers/pptx_theme.py',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-chart.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-chartDrawing.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-diagram.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-lockedCanvas.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-main.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-picture.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-spreadsheetDrawing.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-wordprocessingDrawing.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/pml.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-additionalCharacteristics.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-bibliography.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-commonSimpleTypes.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-customXmlDataProperties.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-customXmlSchemaProperties.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesCustom.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesExtended.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesVariantTypes.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-math.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-relationshipReference.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/sml.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-main.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-officeDrawing.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-presentationDrawing.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-spreadsheetDrawing.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-wordprocessingDrawing.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/wml.xsd',
            '.claude/skills/docx/scripts/office/schemas/ISO-IEC29500-4_2016/xml.xsd',
            '.claude/skills/docx/scripts/office/schemas/ecma/fouth-edition/opc-contentTypes.xsd',
            '.claude/skills/docx/scripts/office/schemas/ecma/fouth-edition/opc-coreProperties.xsd',
            '.claude/skills/docx/scripts/office/schemas/ecma/fouth-edition/opc-digSig.xsd',
            '.claude/skills/docx/scripts/office/schemas/ecma/fouth-edition/opc-relationships.xsd',
            '.claude/skills/docx/scripts/office/schemas/mce/mc.xsd',
            '.claude/skills/docx/scripts/office/schemas/microsoft/wml-2010.xsd',
            '.claude/skills/docx/scripts/office/schemas/microsoft/wml-2012.xsd',
            '.claude/skills/docx/scripts/office/schemas/microsoft/wml-2018.xsd',
            '.claude/skills/docx/scripts/office/schemas/microsoft/wml-cex-2018.xsd',
            '.claude/skills/docx/scripts/office/schemas/microsoft/wml-cid-2016.xsd',
            '.claude/skills/docx/scripts/office/schemas/microsoft/wml-sdtdatahash-2020.xsd',
            '.claude/skills/docx/scripts/office/schemas/microsoft/wml-symex-2015.xsd',
            '.claude/skills/docx/scripts/office/soffice.py',
            '.claude/skills/docx/scripts/office/validate.py',
            '.claude/skills/docx/scripts/office/validators/__init__.py',
            '.claude/skills/docx/scripts/office/validators/base.py',
            '.claude/skills/docx/scripts/office/validators/docx.py',
            '.claude/skills/docx/scripts/office/validators/pptx.py',
            '.claude/skills/docx/scripts/office/validators/redlining.py',
            '.claude/skills/docx/scripts/templates/comments.xml',
            '.claude/skills/docx/scripts/templates/commentsExtended.xml',
            '.claude/skills/docx/scripts/templates/commentsExtensible.xml',
            '.claude/skills/docx/scripts/templates/commentsIds.xml',
            '.claude/skills/docx/scripts/templates/people.xml',
            '.claude/skills/frontend-design/LICENSE.txt',
            '.claude/skills/frontend-design/SKILL.md',
            '.claude/skills/internal-comms/LICENSE.txt',
            '.claude/skills/internal-comms/SKILL.md',
            '.claude/skills/internal-comms/examples/3p-updates.md',
            '.claude/skills/internal-comms/examples/company-newsletter.md',
            '.claude/skills/internal-comms/examples/faq-answers.md',
            '.claude/skills/internal-comms/examples/general-comms.md',
            '.claude/skills/mcp-builder/LICENSE.txt',
            '.claude/skills/mcp-builder/SKILL.md',
            '.claude/skills/mcp-builder/reference/evaluation.md',
            '.claude/skills/mcp-builder/reference/mcp_best_practices.md',
            '.claude/skills/mcp-builder/reference/node_mcp_server.md',
            '.claude/skills/mcp-builder/reference/node_mcp_server_v2.md',
            '.claude/skills/mcp-builder/reference/python_mcp_server.md',
            '.claude/skills/mcp-builder/scripts/connections.py',
            '.claude/skills/mcp-builder/scripts/evaluation.py',
            '.claude/skills/mcp-builder/scripts/example_evaluation.xml',
            '.claude/skills/mcp-builder/scripts/requirements.txt',
            '.claude/skills/pdf/FORMS.md',
            '.claude/skills/pdf/LICENSE.txt',
            '.claude/skills/pdf/REFERENCE.md',
            '.claude/skills/pdf/SKILL.md',
            '.claude/skills/pdf/scripts/check_bounding_boxes.py',
            '.claude/skills/pdf/scripts/check_fillable_fields.py',
            '.claude/skills/pdf/scripts/convert_pdf_to_images.py',
            '.claude/skills/pdf/scripts/create_validation_image.py',
            '.claude/skills/pdf/scripts/extract_form_field_info.py',
            '.claude/skills/pdf/scripts/extract_form_structure.py',
            '.claude/skills/pdf/scripts/fill_fillable_fields.py',
            '.claude/skills/pdf/scripts/fill_pdf_form_with_annotations.py',
            '.claude/skills/pptx/LICENSE.txt',
            '.claude/skills/pptx/SKILL.md',
            '.claude/skills/pptx/scripts/__init__.py',
            '.claude/skills/pptx/scripts/add_slide.py',
            '.claude/skills/pptx/scripts/apply_theme.js',
            '.claude/skills/pptx/scripts/clean.py',
            '.claude/skills/pptx/scripts/office/helpers/__init__.py',
            '.claude/skills/pptx/scripts/office/helpers/pptx_chart.py',
            '.claude/skills/pptx/scripts/office/helpers/pptx_slide.py',
            '.claude/skills/pptx/scripts/office/helpers/pptx_theme.py',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-chart.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-chartDrawing.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-diagram.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-lockedCanvas.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-main.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-picture.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-spreadsheetDrawing.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-wordprocessingDrawing.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/pml.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-additionalCharacteristics.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-bibliography.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-commonSimpleTypes.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-customXmlDataProperties.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-customXmlSchemaProperties.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesCustom.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesExtended.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesVariantTypes.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-math.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-relationshipReference.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/sml.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-main.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-officeDrawing.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-presentationDrawing.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-spreadsheetDrawing.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-wordprocessingDrawing.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/wml.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/xml.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ecma/fouth-edition/opc-contentTypes.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ecma/fouth-edition/opc-coreProperties.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ecma/fouth-edition/opc-digSig.xsd',
            '.claude/skills/pptx/scripts/office/schemas/ecma/fouth-edition/opc-relationships.xsd',
            '.claude/skills/pptx/scripts/office/schemas/mce/mc.xsd',
            '.claude/skills/pptx/scripts/office/schemas/microsoft/wml-2010.xsd',
            '.claude/skills/pptx/scripts/office/schemas/microsoft/wml-2012.xsd',
            '.claude/skills/pptx/scripts/office/schemas/microsoft/wml-2018.xsd',
            '.claude/skills/pptx/scripts/office/schemas/microsoft/wml-cex-2018.xsd',
            '.claude/skills/pptx/scripts/office/schemas/microsoft/wml-cid-2016.xsd',
            '.claude/skills/pptx/scripts/office/schemas/microsoft/wml-sdtdatahash-2020.xsd',
            '.claude/skills/pptx/scripts/office/schemas/microsoft/wml-symex-2015.xsd',
            '.claude/skills/pptx/scripts/office/soffice.py',
            '.claude/skills/pptx/scripts/office/validate.py',
            '.claude/skills/pptx/scripts/office/validators/__init__.py',
            '.claude/skills/pptx/scripts/office/validators/base.py',
            '.claude/skills/pptx/scripts/office/validators/docx.py',
            '.claude/skills/pptx/scripts/office/validators/pptx.py',
            '.claude/skills/pptx/scripts/office/validators/redlining.py',
            '.claude/skills/pptx/scripts/slide_text.py',
            '.claude/skills/pptx/scripts/thumbnail.py',
            '.claude/skills/skill-creator/LICENSE.txt',
            '.claude/skills/skill-creator/SKILL.md',
            '.claude/skills/skill-creator/agents/analyzer.md',
            '.claude/skills/skill-creator/agents/comparator.md',
            '.claude/skills/skill-creator/agents/grader.md',
            '.claude/skills/skill-creator/assets/eval_review.html',
            '.claude/skills/skill-creator/eval-viewer/generate_review.py',
            '.claude/skills/skill-creator/eval-viewer/viewer.html',
            '.claude/skills/skill-creator/references/schemas.md',
            '.claude/skills/skill-creator/scripts/__init__.py',
            '.claude/skills/skill-creator/scripts/aggregate_benchmark.py',
            '.claude/skills/skill-creator/scripts/generate_report.py',
            '.claude/skills/skill-creator/scripts/improve_description.py',
            '.claude/skills/skill-creator/scripts/package_skill.py',
            '.claude/skills/skill-creator/scripts/quick_validate.py',
            '.claude/skills/skill-creator/scripts/run_eval.py',
            '.claude/skills/skill-creator/scripts/run_loop.py',
            '.claude/skills/skill-creator/scripts/utils.py',
            '.claude/skills/slack-gif-creator/LICENSE.txt',
            '.claude/skills/slack-gif-creator/SKILL.md',
            '.claude/skills/slack-gif-creator/core/easing.py',
            '.claude/skills/slack-gif-creator/core/frame_composer.py',
            '.claude/skills/slack-gif-creator/core/gif_builder.py',
            '.claude/skills/slack-gif-creator/core/validators.py',
            '.claude/skills/slack-gif-creator/requirements.txt',
            '.claude/skills/theme-factory/LICENSE.txt',
            '.claude/skills/theme-factory/SKILL.md',
            '.claude/skills/theme-factory/theme-showcase.pdf',
            '.claude/skills/theme-factory/themes/arctic-frost.md',
            '.claude/skills/theme-factory/themes/botanical-garden.md',
            '.claude/skills/theme-factory/themes/desert-rose.md',
            '.claude/skills/theme-factory/themes/forest-canopy.md',
            '.claude/skills/theme-factory/themes/golden-hour.md',
            '.claude/skills/theme-factory/themes/midnight-galaxy.md',
            '.claude/skills/theme-factory/themes/modern-minimalist.md',
            '.claude/skills/theme-factory/themes/ocean-depths.md',
            '.claude/skills/theme-factory/themes/sunset-boulevard.md',
            '.claude/skills/theme-factory/themes/tech-innovation.md',
            '.claude/skills/web-artifacts-builder/LICENSE.txt',
            '.claude/skills/web-artifacts-builder/SKILL.md',
            '.claude/skills/web-artifacts-builder/scripts/bundle-artifact.sh',
            '.claude/skills/web-artifacts-builder/scripts/init-artifact.sh',
            '.claude/skills/webapp-testing/LICENSE.txt',
            '.claude/skills/webapp-testing/SKILL.md',
            '.claude/skills/webapp-testing/examples/console_logging.py',
            '.claude/skills/webapp-testing/examples/element_discovery.py',
            '.claude/skills/webapp-testing/examples/static_html_automation.py',
            '.claude/skills/webapp-testing/scripts/with_server.py',
            '.claude/skills/xlsx/LICENSE.txt',
            '.claude/skills/xlsx/SKILL.md',
            '.claude/skills/xlsx/scripts/office/helpers/__init__.py',
            '.claude/skills/xlsx/scripts/office/helpers/pptx_chart.py',
            '.claude/skills/xlsx/scripts/office/helpers/pptx_slide.py',
            '.claude/skills/xlsx/scripts/office/helpers/pptx_theme.py',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-chart.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-chartDrawing.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-diagram.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-lockedCanvas.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-main.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-picture.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-spreadsheetDrawing.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/dml-wordprocessingDrawing.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/pml.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-additionalCharacteristics.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-bibliography.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-commonSimpleTypes.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-customXmlDataProperties.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-customXmlSchemaProperties.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesCustom.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesExtended.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-documentPropertiesVariantTypes.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-math.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/shared-relationshipReference.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/sml.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-main.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-officeDrawing.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-presentationDrawing.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-spreadsheetDrawing.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/vml-wordprocessingDrawing.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/wml.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ISO-IEC29500-4_2016/xml.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ecma/fouth-edition/opc-contentTypes.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ecma/fouth-edition/opc-coreProperties.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ecma/fouth-edition/opc-digSig.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/ecma/fouth-edition/opc-relationships.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/mce/mc.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/microsoft/wml-2010.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/microsoft/wml-2012.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/microsoft/wml-2018.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/microsoft/wml-cex-2018.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/microsoft/wml-cid-2016.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/microsoft/wml-sdtdatahash-2020.xsd',
            '.claude/skills/xlsx/scripts/office/schemas/microsoft/wml-symex-2015.xsd',
            '.claude/skills/xlsx/scripts/office/soffice.py',
            '.claude/skills/xlsx/scripts/office/validate.py',
            '.claude/skills/xlsx/scripts/office/validators/__init__.py',
            '.claude/skills/xlsx/scripts/office/validators/base.py',
            '.claude/skills/xlsx/scripts/office/validators/docx.py',
            '.claude/skills/xlsx/scripts/office/validators/pptx.py',
            '.claude/skills/xlsx/scripts/office/validators/redlining.py',
            '.claude/skills/xlsx/scripts/recalc.py',
            '.claude/skills/anthropics-skills-PROVENANCE.txt',
            '.claude/skills/anthropics-THIRD-PARTY-NOTICES.md',
            'tests/test_main_scoped_audit.py',
            'state/unlist-register.json',
        }
        expected_changes |= {
            'toonbaazi/production/episodes/tb-s01e01/voice-casting-lock.json',
            'scripts/drive_media_fetch.py',
            'scripts/fix_ep01_av_gate.py',
            'tests/test_library_media_fetch.py',
            'state/poor-quality-deletion-audit-2026-12-25.json',
            'state/storage-cleaning-duty-2026-12-25.json',
        }
        self.assertEqual(scoped.BOOTSTRAP_ALLOWED_CHANGES, expected_changes)
        self.assertEqual(scoped.BOOTSTRAP_REMOVABLE_PATHS, frozenset({
            'proposed-dps/deeptrace-premium-dp.png',
            'image-search/hardtoonz-animation-character-design-sty-2.jpg',
            'image-search/hardtoonz-animation-character-design-sty-3.jpg',
            'image-search/not-your-type-animation-youtube-channel--2.jpg',
            'image-search/not-your-type-animation-youtube-channel--3.jpg',
            'toonbaazi/colab/agent_secret_setter.ipynb',
            'toonbaazi/colab/meta_iphone_token.ipynb',
            'OVERALL-AUTO-AUDIT-STATUS.md',
            'EXACT-HEAD-CONTROL-REVIEW-ATTESTATION.md',
            'PINNED-PATH-POLICY-REVIEW-VERIFIED-METADATA.md',
            'toonbaazi/colab/ch2_iphone_oauth_token.ipynb',
            'proposed-banners/deeptrace-premium-banner.png',
            'toonbaazi/production/episodes/tb-s01e01/voice-auditions/PROFESSOR-voice08-audition.mp3',
            'toonbaazi/output/tb-s01e01/tb-s01e01-EP01-PREVIEW-RELEASE.mp4',
            'toonbaazi/output/tb-s01e01/tb-s01e01-sample-20s-RELEASE.mp4',
            'facebook/production/rendered/FB-FIRST-POST.mp4',
            'image-search/hardtoonz-animation-character-design-sty-1.jpg',
            'image-search/not-your-type-animation-youtube-channel--1.jpg',
            'samples/owner-voice-theme-side-by-side.png',
            'toonbaazi/production/episodes/tb-s01e01/voice-auditions/PROFESSOR-voice02-audition.mp3',
            'toonbaazi/production/episodes/tb-s01e01/voice-auditions/PROFESSOR-voice03-audition.mp3',
            'toonbaazi/production/episodes/tb-s01e01/voice-auditions/PROFESSOR-voice04-audition.mp3',
            'toonbaazi/production/episodes/tb-s01e01/voice-auditions/PROFESSOR-voice05-audition.mp3',
            'toonbaazi/production/episodes/tb-s01e01/voice-references/GOLU-voice22-locked.mp3',
            'toonbaazi/production/episodes/tb-s01e01/voice-references/KHATTRI-voice25-locked.mp3',
            'toonbaazi/production/episodes/tb-s01e01/voice-references/PROFESSOR-voice08-locked.mp3',
            'toonbaazi/production/episodes/tb-s01e01/voice-references/ROCKY-voice55-locked.mp3',
            'ch3/assets/plates/climate_ocean.jpg',
            'ch3/assets/plates/data_desk.jpg',
            'ch3/assets/plates/earth_orbit.jpg',
            'ch3/assets/plates/galaxy.jpg',
            'ch3/assets/plates/mars.jpg',
            'ch3/assets/plates/mission_control.jpg',
            'ch3/assets/plates/moon_base.jpg',
            'ch3/assets/plates/rocket_launch.jpg',
            'ch3/assets/plates/science_lab.jpg',
            'ch3/assets/plates/server_room.jpg',
        }))
        # GitHub pages changed files at PAGE_SIZE, so a bootstrap over 100 paths must
        # be served in pages here too; a single oversized page is itself refused.
        ordered = sorted(expected_changes)
        f_ok = {}
        cursor = None
        for start in range(0, len(ordered), scoped.PAGE_SIZE):
            chunk = ordered[start:start + scoped.PAGE_SIZE]
            following = start + scoped.PAGE_SIZE
            next_cursor = f'page{start}' if following < len(ordered) else None
            f_ok[cursor] = files_page(
                self.identity,
                [{'path': path, 'changeType': 'MODIFIED'} for path in chunk],
                total=len(ordered), has_next=next_cursor is not None,
                end_cursor=next_cursor,
            )
            cursor = next_cursor
        c_ok = {None: comments_page(self.identity, [owner_comment(self.identity)])}
        h_ok = {None: history_page(self.identity, [self.identity.head, self.identity.base])}
        router = make_router(self.identity, f_ok, c_ok, h_ok, self.head_tree, self.running_tree, self.base_tree)
        scoped.verify_live(self.identity, 'fixture', router)
        # Tampered base control blob on bootstrap fails closed
        bad_base = copy.deepcopy(self.base_tree)
        next(row for row in bad_base['tree'] if row['path'] == scoped.VERIFIER)['sha'] = 'f' * 40
        bad_router = make_router(self.identity, f_ok, c_ok, h_ok, self.head_tree, self.running_tree, bad_base)
        with self.assertRaises(scoped.ScopeError):
            scoped.verify_live(self.identity, 'fixture', bad_router)

    def test_future_pr_control_files_must_match_live_base(self):
        identity = self.standard
        f_ok = {None: files_page(identity, [{'path': 'README.md', 'changeType': 'MODIFIED'}])}
        c_ok = {None: comments_page(identity, [owner_comment(identity)])}
        h_ok = {None: history_page(identity, [identity.head, identity.base])}
        for path in scoped.CONTROL_PATHS:
            bad_base = copy.deepcopy(self.std_base)
            next(row for row in bad_base['tree'] if row['path'] == path)['sha'] = 'e' * 40
            router = make_router(identity, f_ok, c_ok, h_ok, self.std_head, self.std_running, bad_base)
            with self.subTest(path=path), self.assertRaises(scoped.ScopeError):
                scoped.verify_live(identity, 'fixture', router)
        ok_router = make_router(identity, f_ok, c_ok, h_ok, self.std_head, self.std_running, self.std_base)
        scoped.verify_live(identity, 'fixture', ok_router)

    def test_live_check_observes_two_identical_authorization_snapshots(self):
        identity = self.standard
        f_ok = {None: files_page(identity, [{'path': 'README.md', 'changeType': 'MODIFIED'}])}
        c_ok = {None: comments_page(identity, [owner_comment(identity)])}
        h_ok = {None: history_page(identity, [identity.head, identity.base])}
        router = make_router(identity, f_ok, c_ok, h_ok, self.std_head, self.std_running, self.std_base)
        scoped.verify_live(identity, 'fixture', router)
        seen_comment_calls = 0
        def mutating(path, token, payload=None):
            nonlocal seen_comment_calls
            result = router(path, token, payload)
            if path == '/graphql' and 'comments(first:100' in payload['query']:
                seen_comment_calls += 1
                if seen_comment_calls == 2:
                    result['data']['repository']['pullRequest']['comments']['nodes'].append(
                        {'databaseId': 999, 'author': None, 'body': 'added mid-run'}
                    )
                    result['data']['repository']['pullRequest']['comments']['totalCount'] = 2
            return result
        with self.assertRaises(scoped.ScopeError):
            scoped.verify_live(identity, 'fixture', mutating)

    def test_scoped_tests_are_unprivileged_and_fresh_guards_share_trusted_code(self):
        workflow = WORKFLOW.read_text()
        self.assertIn('  pull_request_target:\n', workflow)
        scoped_job = workflow.split('\n  scoped_pr:\n', 1)[1].split('\n  scoped_final:\n', 1)[0]
        final_job = workflow.split('\n  scoped_final:\n', 1)[1].split('\n  target_guard:\n', 1)[0]
        target_job = workflow.split('\n  target_guard:\n', 1)[1].split('\n  scoped_main:\n', 1)[0]
        self.assertIn("github.event_name == 'pull_request'", scoped_job)
        self.assertNotIn("github.event_name == 'pull_request_target'", scoped_job)
        self.assertIn("github.event_name == 'pull_request_target'", target_job)
        self.assertIn('--filter=blob:none --depth=1', scoped_job)
        self.assertIn('unset auth GH_TOKEN', scoped_job)
        self.assertIn('env -i PATH=', scoped_job)
        self.assertNotIn('GH_TOKEN', scoped_job.split('      - name: Run scoped safety regressions', 1)[1])
        self.assertNotRegex(scoped_job + final_job + target_job, r'(?m)^\s*-\s*uses:')
        self.assertIn('needs: [scoped_pr]', final_job)
        self.assertIn('needs.scoped_pr.result', final_job)
        self.assertNotIn('upload-artifact', workflow.lower())
        self.assertIn("SCOPED_TEST_STEP_OUTCOME: ${{ steps.scoped_tests.outcome }}", scoped_job)
        self.assertIn("if os.environ.get('SCOPED_TEST_STEP_OUTCOME') == 'failure':", scoped_job)
        self.assertIn('Sanitized scoped-test summary; full log passed offline secret scan.', scoped_job)
        self.assertIn('::notice title=Scoped test summary::$line', scoped_job)
        self.assertIn(r"re.search(r'\b(test_[A-Za-z0-9_]{1,160})\b', line)", scoped_job)
        self.assertIn(r"re.finditer(r'\bsize=([0-9]{1,6})\b', line)", scoped_job)
        self.assertNotIn('traceback.format_exc', scoped_job)
        embedded = scoped_job.split('          # BEGIN EMBEDDED SCOPED VERIFIER\n', 1)[1]
        embedded = embedded.split('          # This inline copy is validated', 1)[0]
        decoded = '\n'.join(line[10:] for line in embedded.splitlines()).rstrip()
        source = (ROOT / scoped.VERIFIER).read_text().split("\n\nif __name__ == '__main__':", 1)[0].rstrip()
        self.assertEqual(decoded, source)
        def recheck(job):
            return job.split('          # BEGIN CLEAN-RUNNER SCOPED RECHECK\n', 1)[1].split(
                '          # END CLEAN-RUNNER SCOPED RECHECK', 1
            )[0]
        self.assertEqual(recheck(final_job), recheck(target_job))

    def test_precheckout_embedded_code_accepts_only_live_scoped_fixture(self):
        workflow = WORKFLOW.read_text().split('\n  scoped_pr:\n', 1)[1]
        block = workflow.split('      - name: Verify scoped owner authorization before checkout\n', 1)[1].split(
            '\n      - name: Fetch exact scoped checkout', 1
        )[0]
        lines = block.splitlines()
        start = lines.index('        run: |') + 1
        shell = '\n'.join(line[10:] for line in lines[start:])
        identity = self.identity
        f_pages = {
            '': files_page(identity, [{'path': scoped.WORKFLOW, 'changeType': 'MODIFIED'}],
                           total=2, has_next=True, end_cursor='fp1'),
            'fp1': files_page(identity, [{'path': scoped.VERIFIER, 'changeType': 'MODIFIED'}],
                              total=2, has_next=False, end_cursor='fp2'),
        }
        c_pages = {
            '': comments_page(identity, [{'databaseId': 1, 'author': None, 'body': 'first'}],
                              total=2, has_next=True, end_cursor='cp1'),
            'cp1': comments_page(identity, [owner_comment(identity, database_id=2)],
                                 total=2, has_next=False, end_cursor='cp2'),
        }
        h_pages = {
            '': history_page(identity, [identity.head, 'd' * 40], has_next=True, end_cursor='hp1'),
            'hp1': history_page(identity, [identity.base], has_next=False, end_cursor='hp2'),
        }
        with tempfile.TemporaryDirectory(prefix='scoped-precheck-') as tmp:
            root = Path(tmp)
            (root / 'event.json').write_text(json.dumps(event(identity)))
            (root / 'files.json').write_text(json.dumps(f_pages))
            (root / 'comments.json').write_text(json.dumps(c_pages))
            (root / 'history.json').write_text(json.dumps(h_pages))
            (root / 'tree.json').write_text(json.dumps(self.head_tree))
            (root / 'running.json').write_text(json.dumps(self.running_tree))
            (root / 'base.json').write_text(json.dumps(self.base_tree))
            (root / 'output').touch()
            (root / 'sitecustomize.py').write_text(
                'import json, os, urllib.request\nfrom pathlib import Path\n'
                'class Response:\n'
                ' def __init__(self, req): self.req = req; self.status = 200; self.headers = {}\n'
                ' def geturl(self): return self.req.full_url\n'
                ' def read(self, _n):\n'
                '  p = Path(os.environ["FIXTURE_ROOT"]); u = self.req.full_url\n'
                '  if u.endswith("/graphql"):\n'
                '   pl = json.loads(self.req.data.decode()); cur = pl["variables"].get("after") or ""\n'
                '   q = pl["query"]\n'
                '   f = "files.json" if "files(first:100" in q else "comments.json" if "comments(first:100" in q else "history.json"\n'
                '   return json.dumps(json.loads((p / f).read_text())[cur]).encode()\n'
                '  n = "tree.json" if os.environ["PR_HEAD"] in u else "running.json" if os.environ["GITHUB_WORKFLOW_SHA"] in u else "base.json"\n'
                '  return (p / n).read_bytes()\n'
                ' def __enter__(self): return self\n'
                ' def __exit__(self, *args): pass\n'
                'class Opener:\n'
                ' def open(self, req, timeout): return Response(req)\n'
                'urllib.request.build_opener = lambda *args: Opener()\n'
            )
            env = {
                'PATH': '/usr/bin:/bin', 'HOME': tmp, 'PYTHONPATH': tmp, 'FIXTURE_ROOT': tmp,
                'SCOPED_TEST_SUPPORT_CATALOG': str(ROOT / scoped.TEST_SUPPORT_CATALOG),
                'GITHUB_ACTIONS': 'true', 'GITHUB_REPOSITORY': scoped.REPOSITORY,
                'GITHUB_EVENT_NAME': identity.event, 'GITHUB_EVENT_PATH': str(root / 'event.json'),
                'GITHUB_WORKFLOW_SHA': identity.workflow_sha, 'GITHUB_OUTPUT': str(root / 'output'),
                'PR_NUMBER': str(identity.number), 'PR_BASE': identity.base, 'PR_HEAD': identity.head,
                'PR_HEAD_REF': identity.branch, 'PR_HEAD_REPOSITORY': scoped.REPOSITORY,
                'GH_TOKEN': 'fixture', 'CONTROL_PLANE_STOP': '',
            }
            # Run via temp file, not bash -c: the embedded verifier exceeds the
            # single-argument exec limit now that SCOPED_PATHS includes vendored packs.
            script_path = root / 'precheckout.sh'
            script_path.write_text(shell, encoding='utf-8')
            def run(extra=None):
                return subprocess.run(['bash', str(script_path)], cwd=root, env={**env, **(extra or {})},
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
            result = run()
            self.assertEqual(result.returncode, 0, result.stderr.decode())
            output = (root / 'output').read_text()
            self.assertEqual(set(output.splitlines()[1:-1]), {'/' + p for p in scoped.SCOPED_PATHS})
            self.assertNotEqual(run({'CONTROL_PLANE_STOP': ' YeS '}).returncode, 0)
            self.assertNotEqual(run({'PR_NUMBER': '75'}).returncode, 0)
            # Out-of-scope file on page 2 must fail closed
            bad_files = copy.deepcopy(f_pages)
            bad_files['fp1']['data']['repository']['pullRequest']['files']['nodes'][0]['path'] = 'AGENTS.md'
            (root / 'files.json').write_text(json.dumps(bad_files))
            self.assertNotEqual(run().returncode, 0)
            (root / 'files.json').write_text(json.dumps(f_pages))
            # Bad author on page 2 comment must fail closed
            bad_comments = copy.deepcopy(c_pages)
            bad_comments['cp1']['data']['repository']['pullRequest']['comments']['nodes'][0]['author']['login'] = 'other'
            (root / 'comments.json').write_text(json.dumps(bad_comments))
            self.assertNotEqual(run().returncode, 0)
            (root / 'comments.json').write_text(json.dumps(c_pages))
            # Protected blob alias in head tree must fail closed
            bad_tree = copy.deepcopy(self.head_tree)
            protected = next(r['sha'] for r in bad_tree['tree'] if r['path'] in scoped.EXCLUDED_PATHS)
            next(r for r in bad_tree['tree'] if r['path'] == 'README.md')['sha'] = protected
            (root / 'tree.json').write_text(json.dumps(bad_tree))
            self.assertNotEqual(run().returncode, 0)

    def test_clean_runner_recheck_binds_fetched_code_and_owner_metadata(self):
        job = WORKFLOW.read_text().split('\n  scoped_final:\n', 1)[1].split('\n  target_guard:\n', 1)[0]
        inline = job.split('          # BEGIN CLEAN-RUNNER SCOPED RECHECK\n', 1)[1]
        inline = inline.split('          # END CLEAN-RUNNER SCOPED RECHECK', 1)[0]
        code = '\n'.join(line[10:] if line else '' for line in inline.splitlines())
        source = (ROOT / scoped.VERIFIER).read_bytes()
        oid = hashlib.sha1(b'blob ' + str(len(source)).encode() + b'\0' + source).hexdigest()
        metadata = {
            'type': 'file', 'path': scoped.VERIFIER, 'encoding': 'base64',
            'size': len(source), 'sha': oid, 'content': base64.b64encode(source).decode(),
        }
        identity = self.identity
        f_pages = {'': files_page(identity, [{'path': scoped.VERIFIER, 'changeType': 'MODIFIED'}])}
        c_pages = {'': comments_page(identity, [owner_comment(identity)])}
        h_pages = {'': history_page(identity, [identity.head, identity.base])}
        with tempfile.TemporaryDirectory(prefix='fresh-scoped-check-') as tmp:
            root = Path(tmp)
            for name, value in (('event', event(identity)), ('files', f_pages), ('comments', c_pages),
                                ('history', h_pages), ('tree', self.head_tree), ('running', self.running_tree),
                                ('base', self.base_tree), ('source', metadata)):
                (root / (name + '.json')).write_text(json.dumps(value))
            (root / 'sitecustomize.py').write_text(
                'import json, os, urllib.request\nfrom pathlib import Path\n'
                'class Response:\n'
                ' def __init__(self, req): self.req = req; self.status = 200; self.headers = {}\n'
                ' def geturl(self): return self.req.full_url\n'
                ' def read(self, _n):\n'
                '  u = self.req.full_url; p = Path(os.environ["FIXTURE_ROOT"])\n'
                '  if "/contents/" in u: return (p / "source.json").read_bytes()\n'
                '  if u.endswith("/graphql"):\n'
                '   pl = json.loads(self.req.data.decode()); cur = pl["variables"].get("after") or ""\n'
                '   q = pl["query"]\n'
                '   f = "files.json" if "files(first:100" in q else "comments.json" if "comments(first:100" in q else "history.json"\n'
                '   return json.dumps(json.loads((p / f).read_text())[cur]).encode()\n'
                '  n = "tree.json" if os.environ["PR_HEAD"] in u else "running.json" if os.environ["GITHUB_WORKFLOW_SHA"] in u else "base.json"\n'
                '  return (p / n).read_bytes()\n'
                ' def __enter__(self): return self\n'
                ' def __exit__(self, *args): pass\n'
                'class Opener:\n'
                ' def open(self, req, timeout): return Response(req)\n'
                'urllib.request.build_opener = lambda *args: Opener()\n'
            )
            env = {
                'PATH': '/usr/bin:/bin', 'HOME': tmp, 'PYTHONPATH': tmp, 'FIXTURE_ROOT': tmp,
                'SCOPED_TEST_SUPPORT_CATALOG': str(ROOT / scoped.TEST_SUPPORT_CATALOG),
                'GITHUB_ACTIONS': 'true', 'GITHUB_REPOSITORY': scoped.REPOSITORY,
                'GITHUB_EVENT_NAME': identity.event, 'GITHUB_EVENT_PATH': str(root / 'event.json'),
                'GITHUB_WORKFLOW_SHA': identity.workflow_sha, 'PR_NUMBER': str(identity.number),
                'PR_BASE': identity.base, 'PR_HEAD': identity.head,
                'PR_HEAD_REF': identity.branch, 'PR_HEAD_REPOSITORY': scoped.REPOSITORY,
                'GH_TOKEN': 'fixture', 'CONTROL_PLANE_STOP': '',
            }
            def run():
                return subprocess.run([sys.executable, '-c', code], cwd=root, env=env,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
            self.assertEqual(run().returncode, 0)
            tampered = dict(metadata, sha='f' * 40)
            (root / 'source.json').write_text(json.dumps(tampered))
            self.assertNotEqual(run().returncode, 0)
            (root / 'source.json').write_text(json.dumps(metadata))
            invalid = copy.deepcopy(c_pages)
            invalid['']['data']['repository']['pullRequest']['comments']['nodes'][0]['author']['login'] = 'not-owner'
            (root / 'comments.json').write_text(json.dumps(invalid))
            self.assertNotEqual(run().returncode, 0)


class SyntheticSparseCheckoutTests(unittest.TestCase):
    def git(self, root, *args, input=None):
        env = {'PATH': os.environ.get('PATH', '/usr/bin:/bin'), 'HOME': str(root),
               'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull,
               'GIT_TERMINAL_PROMPT': '0'}
        return subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', *args], cwd=root, env=env,
                              input=input, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True).stdout.decode().strip()

    def test_filtered_shallow_sparse_fixture_and_source_tampering(self):
        with tempfile.TemporaryDirectory(prefix='scoped-git-fixture-') as tmp:
            root = Path(tmp)
            source = root / 'source'
            source.mkdir()
            self.git(source, 'init', '-q')
            self.git(source, 'config', 'uploadpack.allowFilter', 'true')
            for i, path in enumerate(sorted(scoped.SCOPED_PATHS | scoped.EXCLUDED_PATHS)):
                file = source / path
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(f'synthetic fixture {i}\n')
            self.git(source, 'add', '.')
            self.git(source, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                     '-c', 'commit.gpgsign=false', 'commit', '-qm', 'fixture')
            head = self.git(source, 'rev-parse', 'HEAD')
            target = root / 'checkout'
            target.mkdir()
            bindir = root / 'bin'
            bindir.mkdir()
            wrapper = bindir / 'git'
            wrapper.write_text(
                '#!/bin/sh\nif [ "$1" = remote ] && [ "$2" = add ] && [ "$3" = origin ]; then\n'
                '  exec /usr/bin/git remote add origin "$FIXTURE_ORIGIN"\nfi\nexec /usr/bin/git "$@"\n'
            )
            wrapper.chmod(0o755)
            block = WORKFLOW.read_text().split(
                '      - name: Fetch exact scoped checkout without persisted credentials\n', 1
            )[1].split('\n      - name: Bind scoped checkout', 1)[0]
            lines = block.splitlines()
            start = lines.index('        run: |') + 1
            shell = '\n'.join(line[10:] for line in lines[start:])
            patterns = '\n' + '\n'.join('/' + p for p in sorted(scoped.SCOPED_PATHS)) + '\n'
            env = {
                'PATH': str(bindir) + ':/usr/bin:/bin', 'HOME': tmp, 'FIXTURE_ORIGIN': source.as_uri(),
                'GITHUB_WORKSPACE': str(target), 'GITHUB_REPOSITORY': scoped.REPOSITORY,
                'GH_TOKEN': 'synthetic-fixture-token', 'PR_HEAD': head, 'SCOPED_PATTERNS': patterns.strip(),
                'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull,
                'GIT_ALLOW_PROTOCOL': 'file', 'GIT_TERMINAL_PROMPT': '0',
            }
            result = subprocess.run(['bash', '-c', shell], cwd=target, env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr.decode())
            self.assertNotIn(b'synthetic-fixture-token', result.stdout + result.stderr)
            self.assertNotIn('synthetic-fixture-token', (target / '.git/config').read_text())
            identity = scoped.Identity(
                scoped.BOOTSTRAP_PR, scoped.BOOTSTRAP_BRANCH, scoped.BOOTSTRAP_BASE,
                head, 'b' * 40, 'pull_request',
            )
            scoped.verify_checkout(target, identity)
            self.assertFalse(any((target / p).exists() for p in scoped.EXCLUDED_PATHS))
            # Persisted extraheader must fail closed
            self.git(target, 'config', '--local', 'http.https://github.com/.extraheader', 'AUTHORIZATION: basic x')
            with self.assertRaises(scoped.ScopeError):
                scoped.verify_checkout(target, identity)
            self.git(target, 'config', '--local', '--unset-all', 'http.https://github.com/.extraheader')
            # Cone mode must fail closed
            self.git(target, 'config', 'core.sparseCheckoutCone', 'true')
            with self.assertRaises(scoped.ScopeError):
                scoped.verify_checkout(target, identity)
            self.git(target, 'config', '--unset', 'core.sparseCheckoutCone')
            # Tampered sparse patterns must fail closed
            sparse = target / '.git/info/sparse-checkout'
            sparse.write_text('\n' + patterns)
            with self.assertRaises(scoped.ScopeError):
                scoped.verify_checkout(target, identity)
            sparse.write_text(patterns)
            # Tampered file bytes must fail closed
            file = target / 'README.md'
            original = file.read_text()
            file.write_text('tampered')
            with self.assertRaises(scoped.ScopeError):
                scoped.verify_checkout(target, identity)
            file.write_text(original)
            # Unexpected untracked file must fail closed
            (target / 'unexpected.txt').write_text('synthetic')
            with self.assertRaises(scoped.ScopeError):
                scoped.verify_checkout(target, identity)


if __name__ == '__main__':
    unittest.main()


class NameFenceExceptionTests(unittest.TestCase):
    """The name fence keeps its teeth: exactly two owner-authorized paths."""

    def test_exceptions_are_exactly_the_owner_authorized_two(self):
        self.assertEqual(
            scoped.OWNER_AUTHORIZED_NAME_FENCE_EXCEPTIONS,
            {'scripts/trading_paper_desk.py', 'tests/test_trading_paper_desk.py'})

    def test_fence_still_blocks_every_other_trading_family_name(self):
        for name in ('scripts/money_bot.py', 'scripts/trading_order_router.py',
                     'scripts/finance_ledger.py', 'scripts/bank_sync.py',
                     'scripts/jarvis_core.py'):
            with self.subTest(path=name):
                self.assertTrue(scoped.FORBIDDEN_NAMES.search(name))
                self.assertNotIn(name, scoped.OWNER_AUTHORIZED_NAME_FENCE_EXCEPTIONS)

    def test_catalog_gate_keeps_the_fence_without_exceptions(self):
        # The test-support catalog path rule stays strict: no fence word ever,
        # not even the two authorized scoped paths (which are PR-changeable
        # sources, never catalog fixtures).
        self.assertTrue(scoped.FORBIDDEN_NAMES.search('scripts/trading_paper_desk.py'))
