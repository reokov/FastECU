# Development branches

`master` is a clean, fast-forward-only mirror of
`miikasyvanen/FastECU:master`. `develop` is the protected integration branch
for reviewed contributions. Never merge `develop` back into `master`.

## Current baseline

The five already submitted upstream PRs #170 (J2534 bridge), #171
(definition resolver), #172 (ROM workspace), #173 (checksum profiles), and
#174 (Data Terminal, including the Remote Terminal follow-up) are integrated
with their original commit ancestry. The integration reference is
`integration/pr170-174` (eade0b1fba2a30aa8d168ed4103bd06ab2be9194).

The former R13 combined snapshot remains available without loss at
`archive/r13-integrated` (f650c4d2669f238e7a667d8a17827c53a8fda797). Additional HEX Compare, Table
Inspector, resource/profile and other R13 changes must enter `develop`
through their own reviewed contribution PRs. R14 compatibility work is
separate. Native Qt and real adapter testing are not yet confirmed.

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
