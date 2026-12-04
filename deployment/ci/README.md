# CI and release builds

FastECU uses C++17 with Qt 5 and Qt 6. The existing strict C++11 bridge
regression remains independent of the application standard.

## Triggers and responsibilities

| Event | CI tests | Windows build | Linux release builds | Draft release |
| --- | --- | --- | --- | --- |
| Ordinary branch push or merge | No | No | No | No |
| PR opened, updated or reopened | Yes | No | No | No |
| Explicit `mxe-test-*` tag or manual Test build - no release | Yes | Yes | Yes | No |
| Manual Build and create Draft release | Yes | Yes | Yes | Yes |
| Version tag matching `software_version` | Yes | Yes | Yes | Yes |

`CI` builds only the standalone regression and native Qt test programs,
not FastECU. It has a read-only token and cancels superseded PR checks.
`Release builds` reuses CI. Explicit full validation never publishes a
release; a version tag or explicit manual draft run creates a draft only after all checks pass.
Full application compilation errors can therefore be detected later than
PR checks. CI is not a full GUI or ECU hardware acceptance test.

## Windows: reuse the maintainer's SDK

Source: https://github.com/miikasyvanen/FastECU-SDK/releases/tag/1.0.0

The published archive is `mxe-sdk.tar.gz`, with `SHA256SUMS`. Its SHA-256 is
pinned in `deployment/ci/install_mxe.sh`:

```
a5a1e13df939b6e645a2bcf7b7abb9415d2cec6d64595a4f3e6dde41711de7a9
```

The maintainer reports Fedora 44 and MXE revision
`0c61d76430733c65f7ecc514a0c5aeb814c4b00a`. The installation prefix is
**`/home/miika/.mxe`**, not relocatable. Four independent Fedora 44 x86_64
container jobs (Qt 5/6 x86/x64) each download the archive directly from the
SDK release, verify both checksums, extract it at this prefix, and check
compiler architecture and all four QMake versions. Each invokes
`deployment/build_windows.sh` once with all available runner cores.
Both x64 builds include the x86 bridge helper. Qt and MXE are not compiled.
The SDK and build steps report elapsed time. Direct downloads avoid a
serial preparation job and an additional Actions artifact transfer; they
consume about 7.19 GB of SDK download traffic per full run, instead of
1.80 GB for the former sequential job. No SDK cache is needed.

The previous sequential hosted build confirmed all four SDK targets.
If an SDK component or shared host library is missing, the
job fails; it does not silently omit a package or rebuild Qt. Verify SDK
updates and replace the pinned digest deliberately. Fedora's versioned
container tag is not a pinned image digest. The Vcpkg experiment remains
in Git history; it is no longer an active release dependency.

## Run from the GitHub website

Once the workflow is on the default branch, open **Actions → Release builds → Run workflow** and select the branch containing the approved source and workflow.

- **Test build - no release** (default): leave version blank. All seven packages and release notes are built and checked without creating any commits, tags or releases.
- **Build and create Draft release**: enter the desired version (for example `0.1.0-beta.10`), or leave blank to use `software_version` in the selected commit. This mode requires a branch, not a tag. If the version changes, a bot commit updates only `file_actions.h` on the selected branch and creates the matching tag in one atomic, non-forced push. If unchanged, only the tag is created. All jobs check out the resulting immutable commit SHA. No public release is created automatically.

Select the release branch deliberately: entering a new version authorizes a version commit to that branch. Branch protection and repository write restrictions are respected; if they reject the update, prepare the version through the normal PR process and run with the version already set. Existing tags and releases (including drafts) are rejected. If preparation succeeds but a later job fails, re-run failed jobs; the new commit/tag remain and a fresh manual preparation refuses the existing tag. Do not move or reuse published tags. No PAT or additional token is required when the repository permits the built-in GITHUB_TOKEN writes. Pushes made with that token do not start a second push-triggered release workflow.

## Validate the full release before merge

From the reviewed candidate commit, create and push a unique test tag:

```sh
git tag mxe-test-01
git push origin refs/tags/mxe-test-01
```

The workflow produces four portable ZIPs (one artifact per matrix target,
`release-windows-qt<major>-x<bits>`). The Windows smoke job downloads and
merges these artifacts and runs `FastECU.exe --help` from each extracted ZIP
with a system-only PATH. Both x64 packages exercise the x86 bridge's
usage/exit-code path. The AppImage and Flatpak builds run in parallel with
the Windows matrix. The exact seven-package verification and release notes
generation run after all builds and smoke checks succeed. The notes are
retained separately as the `release_notes` artifact. This explicit validation
never creates a GitHub Release. After the workflow is on the default branch,
manual Test build mode has the same behavior. Ordinary PRs do not use the SDK.

## Release

After review, update `software_version` in `file_actions.h` and push a new
version tag pointing to the approved commit. Do not reuse published tags.
Release builds require successful CI, all seven target packages, Windows
portable startup checks and exact structural verification. The read-only
verification job generates `RELEASE_NOTES.md` from complete Git history.
Only a version-tag run or explicit manual draft run can reach the separate contents:write job, which
rechecks the package set and tag and creates a draft release using those
notes. The first release is bounded by the excluded
commit `c9c07e02e82b20578f3172d13ff75197400eebaf`; subsequent releases start
after the previous published ancestor, never below that floor. Review and
publish the draft manually. Existing releases are never overwritten.

| Target | SDK | Asset suffix |
| --- | --- | --- |
| Windows x86 | Qt 5.15.19 MXE | win32-qt5.zip |
| Windows x64 | Qt 5.15.19 MXE | win64-qt5.zip |
| Windows x86 | Qt 6.12.0 MXE | win32-qt6.zip |
| Windows x64 | Qt 6.12.0 MXE | win64-qt6.zip |
| Linux x86_64 | Qt 6.9.3, Ubuntu 22.04 | linux-x86_64.AppImage |
| Linux aarch64 | Qt 6.9.3, Ubuntu 24.04 | linux-aarch64.AppImage |
| Flatpak | KDE SDK 6.10 | linux-flatpak.zip |

The Flatpak ZIP contains the manifest, not the compiled Flatpak bundle.
The local Flatpak build validates it. The manifest references the current
repository and version tag. Both x64 ZIPs include an x86 J2534 bridge helper.
The verifier checks exact names, ZIP CRC, member lists, PE/ELF architecture,
manifest repository/tag and SHA-256. No hardware acceptance is implied.

## Windows 7 acceptance

A successful build and portable startup on a modern Windows runner do not
prove Windows 7 support. On Windows 7 SP1 x86 test the Qt 5 x86 ZIP; on
Windows 7 SP1 x64 test both Qt 5 packages. Extract, run `FastECU.exe --help`,
open the GUI, Settings, HEX Editor and ECU Logger without an attached ECU,
close and restart. Run the x64 package's x86 helper without arguments
(usage, exit code 1). Record OS updates, archive SHA-256 and errors. Test
real J2534 hardware separately. Do not claim Win7 compatibility without
VM acceptance of the actual packages.
