#!/usr/bin/env python3
"""Prepare one explicit manual release. Never publish or rewrite refs."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import release_assets
from generate_release_notes import HISTORY_FLOOR


def git(root, *args):
    return subprocess.run(['git', '-C', str(root), *args], check=True,
                          text=True, stdout=subprocess.PIPE).stdout.strip()


def ensure_release_absent(repository, version):
    # A failed API request is not evidence that the release is absent.
    response = subprocess.run(
        ['gh', 'api', '--paginate', '--slurp',
         f'repos/{repository}/releases?per_page=100'],
        check=True, text=True, stdout=subprocess.PIPE)
    pages = json.loads(response.stdout)
    if not isinstance(pages, list) or any(not isinstance(page, list) for page in pages):
        raise ValueError('Invalid GitHub releases response')
    if any(item['tag_name'] == version for page in pages for item in page):
        raise ValueError(f'Release {version} already exists; refusing to overwrite')


def prepare(root, branch, expected_sha, requested, repository):
    if not branch.startswith('refs/heads/'):
        raise ValueError('Manual draft requires a branch')
    git(root, 'check-ref-format', branch)
    if git(root, 'rev-parse', 'HEAD') != expected_sha:
        raise ValueError('Checkout does not match the dispatched commit')
    if git(root, 'status', '--porcelain'):
        raise ValueError('Release preparation requires a clean checkout')
    git(root, 'merge-base', '--is-ancestor', HISTORY_FLOOR, 'HEAD')

    current = release_assets.version(root)
    desired = requested or current
    if not release_assets.VERSION_PATTERN.fullmatch(desired):
        raise ValueError('Invalid version; expected the software_version format')
    tag = f'refs/tags/{desired}'
    git(root, 'check-ref-format', tag)
    refs = dict(line.split('\t', 1)[::-1] for line in
                git(root, 'ls-remote', '--refs', 'origin', branch, tag).splitlines())
    if refs.get(branch) != expected_sha:
        raise ValueError('Selected branch moved or disappeared; dispatch again')
    if tag in refs:
        raise ValueError(f'Tag {desired} already exists; refusing to overwrite')
    ensure_release_absent(repository, desired)

    if desired != current:
        # Keep the original file bytes, including CRLF, outside the version string.
        path = root / 'file_actions.h'
        pattern = rb'(\bsoftware_version\s*=\s*")([^"]+)(")'
        updated, count = re.subn(pattern, lambda m: m[1] + desired.encode('ascii') + m[3],
                                 path.read_bytes())
        if count != 1:
            raise ValueError('Expected exactly one software_version assignment')
        path.write_bytes(updated)
        if release_assets.version(root) != desired:
            raise ValueError('Version update failed')
        git(root, 'add', '--', 'file_actions.h')
        git(root, '-c', 'user.name=github-actions[bot]',
            '-c', 'user.email=41898282+github-actions[bot]@users.noreply.github.com',
            'commit', '-m', f'chore: bump version to {desired}', '--', 'file_actions.h')
        # All-or-nothing ref update, no force. Protected or advanced branches fail.
        git(root, 'push', '--atomic', 'origin', f'HEAD:{branch}', f'HEAD:{tag}')
    else:
        git(root, 'push', 'origin', f'HEAD:{tag}')
    sha = git(root, 'rev-parse', 'HEAD')
    print(f'Prepared {desired}: {sha}')
    return sha


def main():
    try:
        if os.environ.get('GITHUB_EVENT_NAME') != 'workflow_dispatch':
            raise ValueError('Manual release preparation requires workflow_dispatch')
        sha = prepare(release_assets.ROOT, os.environ['GITHUB_REF'], os.environ['GITHUB_SHA'],
                      os.environ.get('REQUESTED_VERSION', ''), os.environ['GITHUB_REPOSITORY'])
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as output:
            output.write(f'sha={sha}\n')
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        print(f'Release preparation: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
