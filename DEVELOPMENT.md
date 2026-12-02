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

1. Fetch upstream and update `master` only by a fast-forward from upstream.
2. Merge updated `master` into `develop`, resolving any overlaps with our
   changes and running regression tests. Do not rewrite shared branch history.
3. Put new work on `develop` or a short-lived feature branch based on it.
   Commit focused changes with tests. Keep upstream contributions in focused
   `contrib/*` branches based on the appropriate upstream revision.
4. Store source, synthetic fixtures, reproducible tests and documentation in
   Git. Do not commit proprietary ROMs, dumps, private XML definitions, local
   configuration, credentials or build output. Build locally from a recorded
   commit; archives are no longer the development source of truth.

For an existing local clone (assuming `origin` points to this fork):

```bash
git remote add upstream https://github.com/miikasyvanen/FastECU.git
# Add upstream only once.
git fetch upstream
git switch master
git pull --ff-only origin master
git merge --ff-only upstream/master
git push origin master
git fetch origin
git switch develop
git pull --ff-only origin develop
git merge master
# Resolve any conflicts, review and test before pushing.
git push origin develop
```

If `master` cannot fast-forward, stop and inspect the divergence; do not force
push. Pull requests to upstream should not change the default branch of this
fork. See `README_PR04_05_UI_TEST.md` and the R7-R13 verification notes for
historical source-archive details; those notes describe the named versions,
not the status of later Git commits.
