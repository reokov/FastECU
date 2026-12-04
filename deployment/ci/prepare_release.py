#!/usr/bin/env python3
"""Prepare immutable release sources; only the final publish job may create a tag."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import release_assets

FIELD = re.compile(rb'(\bsoftware_version\s*=\s*")([^"]+)(")')


def git_bytes(root, *args, data=None, env=None):
    return subprocess.run(['git', '-C', str(root), *args], input=data, env=env,
                          check=True, stdout=subprocess.PIPE).stdout


def git(root, *args, env=None):
    return git_bytes(root, *args, env=env).decode('utf-8').strip()


def prepare_source(root, requested='', expected=''):
    parent = git(root, 'rev-parse', 'HEAD')
    if git(root, 'status', '--porcelain', '--untracked-files=no'):
        raise ValueError('Version preparation requires a clean tracked checkout')

    # Use committed bytes rather than a platform-specific working tree.
    original = git_bytes(root, 'show', 'HEAD:file_actions.h')
    matches = list(FIELD.finditer(original))
    if len(matches) != 1:
        raise ValueError('Expected exactly one software_version assignment')
    current = matches[0][2].decode('ascii')
    version = requested or current
    if not all(release_assets.VERSION_PATTERN.fullmatch(v) for v in (current, version)):
        raise ValueError('Invalid version; expected the software_version format')

    commit = parent
    if version != current:
        changed = FIELD.sub(lambda m: m[1] + version.encode('ascii') + m[3], original)
        blob = git_bytes(root, 'hash-object', '-w', '--stdin', data=changed).decode().strip()
        mode = git(root, 'ls-tree', 'HEAD', '--', 'file_actions.h').split()[0]
        # An isolated index avoids staging changes in the normal checkout.
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / 'index'))
            git(root, 'read-tree', parent, env=env)
            git(root, 'update-index', '--cacheinfo', mode, blob, 'file_actions.h', env=env)
            tree = git(root, 'write-tree', env=env)
        # Stable metadata gives every independent job the exact same commit SHA.
        date = '@' + git(root, 'show', '-s', '--format=%ct', parent) + ' +0000'
        env = dict(os.environ, GIT_AUTHOR_NAME='github-actions[bot]',
                   GIT_AUTHOR_EMAIL='41898282+github-actions[bot]@users.noreply.github.com',
                   GIT_COMMITTER_NAME='github-actions[bot]',
                   GIT_COMMITTER_EMAIL='41898282+github-actions[bot]@users.noreply.github.com',
                   GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
        commit = git(root, '-c', 'commit.gpgsign=false', '-c', 'i18n.commitEncoding=UTF-8',
                     'commit-tree', tree, '-p', parent, '-m',
                     'chore: set release version to ' + version, env=env)
    if expected and commit != expected:
        raise ValueError('Prepared source commit differs from metadata')
    if commit != parent:
        git(root, 'checkout', '--detach', commit)
    if release_assets.version(root) != version:
        raise ValueError('Prepared worktree version differs from metadata')
    return version, commit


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


def tag_sha(root, version):
    tag = f'refs/tags/{version}'
    lines = git(root, 'ls-remote', 'origin', tag, tag + '^{}').splitlines()
    refs = dict(line.split('\t', 1)[::-1] for line in lines)
    return refs.get(tag + '^{}', refs.get(tag))


def check_new_release(root, repository, version):
    if tag_sha(root, version):
        raise ValueError(f'Tag {version} already exists; refusing to overwrite')
    ensure_release_absent(repository, version)


def prepare_publication(root, repository, expected, new_tag=False):
    version = release_assets.version(root)
    if git(root, 'rev-parse', 'HEAD') != expected:
        raise ValueError('Publication checkout differs from the verified source')
    ensure_release_absent(repository, version)
    existing = tag_sha(root, version)
    if new_tag and existing is None:
        # Never push a branch or force a tag. All builds have already passed.
        git(root, 'push', 'origin', f'HEAD:refs/tags/{version}')
    # A failed publish job can be retried if the exact tag was already created.
    # A fresh dispatch rejects any existing tag during preflight.
    if tag_sha(root, version) != expected:
        raise ValueError('Remote tag moved during build or does not match verified source')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    source = commands.add_parser('source')
    source.add_argument('--version', default='')
    source.add_argument('--expected', default='')
    source.add_argument('--github-output', type=Path)
    preflight = commands.add_parser('preflight')
    preflight.add_argument('--repository', required=True)
    publish = commands.add_parser('publish-ready')
    publish.add_argument('--repository', required=True)
    publish.add_argument('--expected', required=True)
    publish.add_argument('--new-tag', action='store_true')
    args = parser.parse_args()
    root = release_assets.ROOT
    try:
        if args.command == 'source':
            version, commit = prepare_source(root, args.version, args.expected)
            print(f'Prepared {version}: {commit}')
            if args.github_output:
                with args.github_output.open('a', encoding='utf-8') as out:
                    out.write(f'value={version}\nsha={commit}\n')
        elif args.command == 'preflight':
            check_new_release(root, args.repository, release_assets.version(root))
        else:
            prepare_publication(root, args.repository, args.expected, args.new_tag)
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        print(f'Release preparation: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
