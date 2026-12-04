#!/usr/bin/env python3
"""Exercise release preparation with real local Git repositories, never GitHub writes."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'deployment/ci'))
import prepare_release

BRANCH = 'refs/heads/candidate'
VERSION = '1.2.3-beta.1'
NEXT = '1.2.3-beta.2'


class PrepareTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'source'
        self.root.mkdir()
        self.remote = Path(tmp.name) / 'remote.git'
        self.git('init', '-b', 'candidate')
        self.git('config', 'user.name', 'Test')
        self.git('config', 'user.email', 'test@example.invalid')
        self.git('config', 'core.autocrlf', 'false')
        self.original = f'// fixture\r\nQString software_version = "{VERSION}";\r\n'.encode()
        (self.root / 'file_actions.h').write_bytes(self.original)
        self.git('add', 'file_actions.h')
        self.git('commit', '-m', 'base')
        self.base = self.git('rev-parse', 'HEAD')
        subprocess.run(['git', 'init', '--bare', str(self.remote)], check=True,
                       capture_output=True)
        self.git('remote', 'add', 'origin', str(self.remote))
        self.git('push', 'origin', f'HEAD:{BRANCH}')
        self.git('checkout', '--detach', self.base)
        floor = patch.object(prepare_release, 'HISTORY_FLOOR', self.base)
        absent = patch.object(prepare_release, 'ensure_release_absent')
        floor.start()
        self.absent = absent.start()
        self.addCleanup(floor.stop)
        self.addCleanup(absent.stop)

    def git(self, *args):
        return prepare_release.git(self.root, *args)

    def remote_ref(self, ref):
        result = self.git('ls-remote', '--refs', 'origin', ref)
        return result.split('\t')[0] if result else None

    def prepare(self, version='', branch=BRANCH, sha=None):
        return prepare_release.prepare(self.root, branch, sha or self.base,
                                       version, 'fixture/repo')

    def test_version_bump_commits_only_version_and_creates_tag(self):
        sha = self.prepare(NEXT)
        self.assertNotEqual(sha, self.base)
        self.assertEqual(self.git('rev-parse', 'HEAD^'), self.base)
        self.assertEqual(self.git('diff', '--name-only', self.base, sha), 'file_actions.h')
        self.assertEqual((self.root / 'file_actions.h').read_bytes(),
                         self.original.replace(VERSION.encode(), NEXT.encode()))
        self.assertEqual(self.remote_ref(BRANCH), sha)
        self.assertEqual(self.remote_ref('refs/tags/' + NEXT), sha)
        self.absent.assert_called_once_with('fixture/repo', NEXT)

    def test_blank_or_same_version_tags_without_commit(self):
        for requested in ('', VERSION):
            with self.subTest(requested=requested):
                self.assertEqual(self.prepare(requested), self.base)
                self.assertEqual(self.remote_ref(BRANCH), self.base)
                self.assertEqual(self.remote_ref('refs/tags/' + VERSION), self.base)
                self.git('push', 'origin', ':refs/tags/' + VERSION)

    def test_existing_tag_rejected_without_branch_change(self):
        self.git('push', 'origin', f'HEAD:refs/tags/{NEXT}')
        with self.assertRaisesRegex(ValueError, 'Tag .* already exists'):
            self.prepare(NEXT)
        self.assertEqual(self.remote_ref(BRANCH), self.base)
        self.assertEqual(self.remote_ref('refs/tags/' + NEXT), self.base)

    def test_existing_draft_or_api_failure_rejected(self):
        for error in (ValueError('Release already exists'),
                      subprocess.CalledProcessError(1, ['gh'])):
            self.absent.side_effect = error
            with self.assertRaises(type(error)):
                self.prepare(NEXT)
            self.assertEqual(self.remote_ref(BRANCH), self.base)
            self.assertIsNone(self.remote_ref('refs/tags/' + NEXT))

    def test_invalid_versions_and_refs_rejected(self):
        for value in ('v1.2.3', '1.2', '1.2.3\nmode=release', '1.2.3/evil'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.prepare(value)
        with self.assertRaisesRegex(ValueError, 'requires a branch'):
            self.prepare(NEXT, 'refs/tags/1.2.3')
        with self.assertRaisesRegex(ValueError, 'dispatched commit'):
            self.prepare(NEXT, sha='0' * 40)
        self.assertEqual(self.remote_ref(BRANCH), self.base)

    def test_moved_branch_rejected(self):
        self.git('commit', '--allow-empty', '-m', 'advance')
        advanced = self.git('rev-parse', 'HEAD')
        self.git('push', 'origin', f'HEAD:{BRANCH}')
        self.git('checkout', '--detach', self.base)
        with self.assertRaisesRegex(ValueError, 'branch moved'):
            self.prepare(NEXT)
        self.assertEqual(self.remote_ref(BRANCH), advanced)
        self.assertIsNone(self.remote_ref('refs/tags/' + NEXT))

    def test_atomic_push_does_not_create_tag_if_branch_rejected(self):
        # Simulate a protected branch in a local bare remote.
        hook = self.remote / 'hooks' / 'update'
        hook.write_text('#!/bin/sh\ncase "$1" in refs/heads/*) exit 1;; esac\nexit 0\n')
        hook.chmod(0o755)
        with self.assertRaises(subprocess.CalledProcessError):
            self.prepare(NEXT)
        self.assertEqual(self.remote_ref(BRANCH), self.base)
        self.assertIsNone(self.remote_ref('refs/tags/' + NEXT))


class ReleaseLookupTest(unittest.TestCase):
    def test_all_release_pages_including_drafts(self):
        for draft in (True, False):
            response = subprocess.CompletedProcess([], 0, json.dumps([[],
                [{'tag_name': NEXT, 'draft': draft}]]))
            with patch.object(prepare_release.subprocess, 'run', return_value=response):
                with self.assertRaisesRegex(ValueError, 'already exists'):
                    prepare_release.ensure_release_absent('fixture/repo', NEXT)

    def test_absence_and_failed_lookup(self):
        response = subprocess.CompletedProcess([], 0, json.dumps([[]]))
        with patch.object(prepare_release.subprocess, 'run', return_value=response):
            prepare_release.ensure_release_absent('fixture/repo', NEXT)
        with patch.object(prepare_release.subprocess, 'run',
                          side_effect=subprocess.CalledProcessError(1, ['gh'])):
            with self.assertRaises(subprocess.CalledProcessError):
                prepare_release.ensure_release_absent('fixture/repo', NEXT)


if __name__ == '__main__':
    unittest.main(verbosity=2)
