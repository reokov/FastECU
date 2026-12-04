# CI and release builds

FastECU uses C++17 with Qt 5 and Qt 6. The existing strict C++11 bridge
regression remains independent of the application standard.

## Triggers and responsibilities

| Event | CI tests | Windows build | Linux release builds | Draft release |
| --- | --- | --- | --- | --- |
| Ordinary branch push or merge | No | No | No | No |
| PR opened, updated or reopened | Yes | No | No | No |
| Explicit `mxe-test-*` tag or manual Release builds dispatch | Yes | Yes | No | No |
| Version tag matching `software_version` | Yes | Yes | Yes | Yes |

`CI` builds only the standalone regression and native Qt test programs,
not FastECU. It has a read-only token and cancels superseded PR checks.
`Release builds` reuses CI. Explicit Windows validation never publishes a
release; a version-tag release creates a draft only after all checks pass.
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
**`/home/miika/.mxe`**, not relocatable. A single Fedora 44 x86_64 container
job downloads the archive once, verifies both the pinned checksum and the
published checksum record, extracts it at this prefix, and checks compiler
architecture and all four QMake versions. It then invokes the existing
`deployment/build_windows.sh` for each target with the available runner
cores. Qt 5/6 and their dependencies are not compiled in CI. Separate build
steps print elapsed time; a new release reuses the same pinned SDK asset.
No Actions SDK cache, private credentials, or SDK preparation run is needed.

The SDK and Fedora host dependencies still need a successful hosted run.
In particular, Qt 5 x64 must actually be present, not inferred from Qt 6
x64 support. If an SDK component or shared host library is missing, the
job fails; it does not silently omit a package or rebuild Qt. Verify SDK
updates and replace the pinned digest deliberately. Fedora's versioned
container tag is not a pinned image digest. The Vcpkg experiment remains
in Git history; it is no longer an active release dependency.

## Validate Windows before merge

From the reviewed candidate commit, create and push a unique test tag:

```sh
git tag mxe-test-01
git push origin refs/tags/mxe-test-01
```

The workflow produces four portable ZIPs (artifact `release-windows`), then
runs `FastECU.exe --help` from each extracted ZIP on a modern Windows runner
with a system-only PATH. Both x64 packages also exercise the x86 bridge's
usage/exit-code path. Failure blocks release acceptance. This explicit
validation does not run Linux packaging or publish a GitHub Release.
After the workflow is on the default branch, manual dispatch has the same
non-publishing behavior. Ordinary PRs do not download or use the SDK.

## Release

After review, update `software_version` in `file_actions.h` and push a new
version tag pointing to the approved commit. Do not reuse published tags.
Release builds require successful CI, all seven target packages, Windows
portable startup checks and exact structural verification. A separate job
with contents:write generates `RELEASE_NOTES.md` from complete Git history
and creates a draft release. The first release is bounded by the excluded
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
