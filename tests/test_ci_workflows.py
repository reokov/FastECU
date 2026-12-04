#!/usr/bin/env python3
"""Validate the CI/release event contract and execute the release metadata gate."""
import json
import os
from pathlib import Path
import subprocess
import shutil
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / '.github/workflows'
CI = yaml.load((WORKFLOWS / 'ci.yml').read_text(), Loader=yaml.BaseLoader)
RELEASE = yaml.load((WORKFLOWS / 'release.yml').read_text(), Loader=yaml.BaseLoader)


class WorkflowTest(unittest.TestCase):
    def test_only_two_workflows_and_pr_triggers(self):
        self.assertEqual({p.name for p in WORKFLOWS.glob('*.yml')}, {'ci.yml', 'release.yml'})
        self.assertEqual(set(CI['on']), {'pull_request', 'workflow_call'})
        self.assertEqual(set(CI['on']['pull_request']['types']), {'opened', 'synchronize', 'reopened'})
        self.assertEqual(set(RELEASE['on']), {'push', 'workflow_dispatch'})
        self.assertEqual(RELEASE['on']['push'], {'tags': ['[0-9]*', 'sdk-prepare-*']})

    def test_pr_tests_not_application_build(self):
        text = '\n'.join(s.get('run', '') for job in CI['jobs'].values() for s in job['steps'])
        self.assertNotIn('FastECU.pro', text)
        self.assertNotIn('./FastECU', text)
        self.assertNotIn('build_windows', text)
        self.assertIn('tests/user_paths_test.pro', text)
        self.assertIn('tests/ecu_logger/xml_test.pro', text)
        for test in ('test_windows_vcpkg.py', 'test_release_assets.py',
                     'test_generate_release_notes.py', 'test_ci_workflows.py'):
            self.assertIn(test, text)
        self.assertEqual(CI['permissions'], {'contents': 'read'})

    def test_sdk_and_application_steps_are_separate(self):
        win = RELEASE['jobs']['windows']
        self.assertEqual(win['strategy']['matrix'], {'qt': ['5', '6'], 'arch': ['32', '64']})
        self.assertEqual(set(win['needs']), {'metadata', 'checks'})
        self.assertEqual(win['permissions'], {'contents': 'read', 'actions': 'read'})
        prepare = next(s for s in win['steps'] if '--prepare-sdk' in s.get('run', ''))
        build = next(s for s in win['steps'] if '--require-cache' in s.get('run', ''))
        self.assertEqual(prepare['if'], "needs.metadata.outputs.mode == 'prepare'")
        self.assertEqual(build['if'], "needs.metadata.outputs.mode == 'release'")
        save = next(s for s in win['steps'] if s.get('with', {}).get('name', '').startswith('sdk-')
                    and s.get('uses', '').startswith('actions/upload-artifact@'))
        restore = next(s for s in win['steps'] if s.get('uses', '').startswith('actions/download-artifact@'))
        self.assertEqual(save['if'], prepare['if'])
        self.assertEqual(restore['if'], build['if'])
        self.assertEqual(save['with']['name'], restore['with']['name'])
        self.assertEqual(save['with']['path'], restore['with']['path'])
        self.assertEqual(restore['with']['run-id'], '${{ needs.metadata.outputs.sdk_run_id }}')
        self.assertEqual(restore['with']['github-token'], '${{ github.token }}')
        self.assertFalse(any(s.get('uses', '').startswith('actions/cache') for s in win['steps']))
        for step in win['steps']:
            if step.get('with', {}).get('name', '').startswith('release-'):
                self.assertEqual(step['if'], build['if'])

    def test_diagnostics_upload_single_workspace_root(self):
        steps = RELEASE['jobs']['windows']['steps']
        collect = next(s for s in steps if s.get('name') == 'Collect Windows diagnostics')
        upload = next(s for s in steps if s.get('with', {}).get('name', '').startswith('windows-diagnostics-'))
        self.assertIn('$env:GITHUB_WORKSPACE', collect['run'])
        self.assertIn('GetRelativePath', collect['run'])
        self.assertIn('Copy-Item -LiteralPath', collect['run'])
        self.assertEqual(upload['with']['path'], 'windows-diagnostics/')
        self.assertEqual(collect['if'], upload['if'])

    def test_release_only_linux_and_publish(self):
        jobs = RELEASE['jobs']
        for name in ('appimage', 'flatpak', 'verify'):
            self.assertEqual(jobs[name]['if'], "needs.metadata.outputs.mode == 'release'")
        self.assertEqual(set(jobs['verify']['needs']), {'metadata', 'windows', 'appimage', 'flatpak'})
        self.assertEqual(set(jobs['publish']['needs']), {'metadata', 'verify'})
        self.assertEqual(jobs['publish']['if'], "needs.metadata.outputs.mode == 'release' && github.event_name == 'push' && github.ref_type == 'tag'")
        self.assertEqual(jobs['publish']['permissions'], {'contents': 'write'})
        self.assertEqual(jobs['publish']['steps'][0]['with']['fetch-depth'], '0')
        script = jobs['publish']['steps'][-1]['run']
        self.assertIn('--notes-file RELEASE_NOTES.md', script)
        self.assertIn('--auto-previous-release', script)
        self.assertIn('--verify-tag --draft', script)
        self.assertNotIn('--generate-notes', script)

    def gate(self, event='push', ref=None, sdk_id='12345', run=None, api_status=0):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gh = root / 'gh'
            gh.write_text('#!/bin/sh\ncat "$FAKE_RUN"\nexit "$FAKE_STATUS"\n')
            gh.chmod(0o755)
            # Exercise the actual ancestry gate in a real disposable repository.
            (root / 'deployment').mkdir()
            shutil.copyfile(ROOT / 'deployment/release_assets.py', root / 'deployment/release_assets.py')
            shutil.copyfile(ROOT / 'file_actions.h', root / 'file_actions.h')
            subprocess.run(['git', 'init', '-q', str(root)], check=True)
            subprocess.run(['git', '-C', str(root), 'add', 'file_actions.h', 'deployment'], check=True)
            subprocess.run(['git', '-C', str(root), '-c', 'user.name=Fixture', '-c',
                            'user.email=fixture@example.invalid', 'commit', '-qm', 'SDK source'], check=True)
            sha = subprocess.check_output(['git', '-C', str(root), 'rev-parse', 'HEAD'], text=True).strip()
            expected = {'head_sha': sha, 'status': 'completed', 'conclusion': 'success',
                        'event': 'workflow_dispatch', 'head_repository': {'full_name': 'owner/FastECU'},
                        'head_branch': 'develop', 'path': '.github/workflows/release.yml'}
            if run:
                expected.update(run)
            (root / 'run.json').write_text(json.dumps(expected))
            version = subprocess.check_output(['python3', 'deployment/release_assets.py', 'version'],
                                              cwd=ROOT, text=True).strip()
            ref = ref or (f'refs/tags/{version}' if event == 'push' else 'refs/heads/develop')
            out = root / 'output'
            env = dict(os.environ, PATH=str(root) + os.pathsep + os.environ['PATH'],
                       DEFAULT_BRANCH='develop', SDK_RUN_ID=sdk_id,
                       GITHUB_EVENT_NAME=event, GITHUB_REF=ref,
                       GITHUB_REF_TYPE=ref.split('/')[1].removesuffix('s'),
                       GITHUB_REF_NAME=ref.split('/', 2)[2], GITHUB_REPOSITORY='owner/FastECU',
                       GITHUB_OUTPUT=str(out), FAKE_RUN=str(root / 'run.json'),
                       FAKE_STATUS=str(api_status))
            script = RELEASE['jobs']['metadata']['steps'][-1]['run']
            proc = subprocess.run(['bash', '-e', '-o', 'pipefail', '-c', script],
                                  cwd=root, env=env, text=True, capture_output=True)
            return proc, out.read_text() if out.exists() else ''

    def test_sdk_dispatch_default_branch_only(self):
        p, out = self.gate('workflow_dispatch', sdk_id='')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn('sdk_run_id=', out)
        self.assertIn('mode=prepare\n', out)
        self.assertNotEqual(self.gate('workflow_dispatch', ref='refs/heads/unreviewed')[0].returncode, 0)

    def test_release_gate_success(self):
        p, out = self.gate()
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn('sdk_run_id=12345\n', out)
        self.assertIn('mode=release\n', out)

    def test_prepare_tag_has_no_release_mode(self):
        p, out = self.gate(ref='refs/tags/sdk-prepare-01', sdk_id='')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn('mode=prepare\n', out)
        self.assertNotIn('sdk_run_id=', out)

    def test_release_can_use_reviewed_preparation_tag(self):
        p, out = self.gate(run={'event': 'push', 'head_branch': 'sdk-prepare-01'})
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn('mode=release\n', out)
        self.assertNotEqual(self.gate(run={'event': 'push', 'head_branch': '0.1.0'})[0].returncode, 0)
        self.assertNotEqual(self.gate(run={'head_sha': '0' * 40})[0].returncode, 0)

    def test_release_gate_missing_or_bad_run(self):
        for sdk_id in ('', 'bad', '../1', '0'):
            self.assertNotEqual(self.gate(sdk_id=sdk_id)[0].returncode, 0)
        for override in ({'conclusion': 'failure'}, {'status': 'in_progress'},
                         {'event': 'pull_request'}, {'head_branch': 'unreviewed'},
                         {'head_repository': {'full_name': 'other/FastECU'}},
                         {'path': '.github/workflows/ci.yml'}):
            self.assertNotEqual(self.gate(run=override)[0].returncode, 0, override)
        self.assertNotEqual(self.gate(api_status=1)[0].returncode, 0)

    def test_nonrelease_ref_rejected(self):
        for ref in ('refs/tags/0.0.0', 'refs/tags/ci-test-1', 'refs/heads/develop'):
            self.assertNotEqual(self.gate(ref=ref)[0].returncode, 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
