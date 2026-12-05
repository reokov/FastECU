# Development branches

`master` is a clean, fast-forward-only mirror of
`miikasyvanen/FastECU:master`. `develop` is the protected integration branch
for reviewed contributions. Never merge `develop` back into `master`.

## Current baseline

The `develop` baseline incorporates upstream master `2b7830156de3ada116583f83a5ecee87c9a06c5c`,
including merged PRs #170 (J2534 bridge), #171 (definition resolver), #172
(ROM workspace), #173 (checksum profiles), #174 (Data Terminal),
#177 (unified HEX Editor and document-bound checksum/protocol selection),
#178 (Hitachi CAN read/write, J2534 communication and ECU Logger),
#179 (J2534 bridge C++11 compilation fix), #181 (CI/CD and automated
cross-platform draft releases), and #182 (download and platform compatibility
notes), plus the upstream Melco CVT updates and C++17 baseline.

All upstream source, resource and test files are retained byte-for-byte.
The fork-only development workflow is kept in this document. The original
R13 combined snapshot is retained in the development history at commit
`f650c4d2669f238e7a667d8a17827c53a8fda797`; its archive branch was removed.
Earlier experimental Hitachi branches are not part of this baseline.

This synchronization verifies source-tree identity; it does not constitute
a new native Qt build, adapter acceptance or physical ECU programming test.

## Contribution workflow

1. Keep each independent change in its own branch. For changes intended for
   upstream, use a focused `contrib/*` branch rooted in the appropriate
   upstream revision; do not start an upstream PR from the fork-only
   `develop` history.
2. If a change depends on pending upstream PRs, use their exact integrated
   commits as its base and list those dependencies explicitly. Its upstream
   PR must remain draft until dependencies are merged and the contribution
   diff has been checked against the new upstream master. Rebase or recreate
   the contribution as needed if upstream squash-merges a dependency.
3. For each upstream contribution, open two linked pull requests from the
   focused branch: one to `miikasyvanen/FastECU:master` and one to
   `reokov/FastECU:develop`. If an independent contribution cannot merge
   cleanly into develop, use a separate integration branch with the same
   patch and document the link. Never submit the entire develop branch
   upstream.
4. Review the diff, resolve conflicts and record actual tests and outstanding
   limitations before merging the internal PR. All changes to develop,
   including documentation and upstream integration, go through PRs. Do not
   rewrite shared branch history or bypass branch protection.
5. For fork-only changes, use a separate `fix/*`, `feature/*` or `docs/*`
   branch from current develop and an internal PR. Do not send fork-only
   settings, archive notes or experimental work upstream indiscriminately.
6. Keep source, synthetic fixtures, reproducible tests and documentation in
   Git. Do not commit proprietary ROMs, dumps, private XML definitions, local
   configurations, credentials or build output.

## Upstream synchronization

In a local clone, with `origin` pointing to this fork:

```bash
git remote add upstream https://github.com/miikasyvanen/FastECU.git
# Add upstream only once.
git fetch upstream
git switch master
git pull --ff-only origin master
git merge --ff-only upstream/master
git push origin master
git fetch origin
git switch -c sync/upstream-update origin/develop
git merge origin/master
# Resolve conflicts and run tests.
git push -u origin sync/upstream-update
gh pr create --repo reokov/FastECU --base develop --head sync/upstream-update
```

If master cannot fast-forward, stop and inspect the divergence. Never force
push master or develop.
