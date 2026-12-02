# Development branches

This fork uses `master` as a clean mirror of `miikasyvanen/FastECU:master`.
Our integrated development lives in `develop`. The `contrib/*` branches and
existing upstream pull requests remain independent; do not merge `develop`
into `master` or publish it wholesale as an upstream pull request.

## Initial integration

The initial `develop` snapshot combines the audited R13 source archive
(FastECU_PR04-05_HEX_Compare_UI_Test_R13.zip), based on upstream
`7361fafc6583ed0772b2c8e5b3a10bcbad09d590`, with the Remote Terminal
compatibility follow-up from PR #174 (`ee81e6c8fd5bffa24cb035d8c7918b35381b1b44`).
The terminal follow-up was applied to the combined source, retaining the
other R13 changes. This is a consolidated development snapshot, not a
verified release. The six offline terminal regression suites passed on this
integrated tree; native Qt and real remote hardware remain untested.
Server-side exclusive ownership is not available in the existing remote API.
The R13 release compatibility audit's remaining findings (including 1x1 XML
maps, Find/Replace, WRX02 and configurable external resources) remain pending
for a separate compatibility change; they have not been silently fixed here.

## Workflow

1. Keep `master` a clean upstream mirror; update it only by fast-forward.
2. Start each independent change from the current `develop` head in a separate
   focused branch (`fix/*`, `feature/*`, or `docs/*`). Do not commit or push
   development changes directly to `develop`.
3. Commit the implementation, tests and documentation on that branch. Open a
   pull request with `develop` as its base. Review the diff, resolve conflicts,
   and record test results and outstanding limitations before merging. Merge
   into `develop` only through pull requests, not by direct branch updates.
4. Bring upstream updates into `develop` using a separate `sync/*` branch and
   pull request, with the same review and regression checks.
5. Keep upstream contributions in focused `contrib/*` branches based on the
   appropriate upstream revision. Their upstream pull requests are independent
   of internal development pull requests. Never merge `develop` into `master`.
6. Store source, synthetic fixtures, reproducible tests and documentation in
   Git. Do not commit proprietary ROMs, dumps, private XML definitions, local
   configuration, credentials or build output. Build locally from a recorded
   commit; archives are no longer the development source of truth.

For a new change in an existing local clone (`origin` is this fork):

```bash
git fetch origin
git switch -c fix/example origin/develop
# Implement, test and commit the focused change.
git push -u origin fix/example
# Open a pull request targeting develop (GitHub UI or CLI).
gh pr create --base develop --head fix/example
```

To synchronize upstream and propose its updates to the integration branch:

```bash
git remote add upstream https://github.com/miikasyvanen/FastECU.git
# Add upstream only once.
git fetch upstream
git switch master
git pull --ff-only origin master
git merge --ff-only upstream/master
git push origin master
git fetch origin
# Use a unique branch name for each upstream synchronization.
git switch -c sync/upstream-update origin/develop
git merge origin/master
# Resolve any conflicts, review and test before pushing.
git push -u origin sync/upstream-update
gh pr create --base develop --head sync/upstream-update
```

If `master` cannot fast-forward, stop and inspect the divergence; do not force
push. Pull requests to upstream should not change the default branch of this
fork. See `README_PR04_05_UI_TEST.md` and the R7-R13 verification notes for
historical source-archive details; those notes describe the named versions,
not the status of later Git commits.
