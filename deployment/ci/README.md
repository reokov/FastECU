# CI and release builds

FastECU uses C++17 with Qt 5 and Qt 6. The existing strict C++11 bridge
regression remains independent of the application standard.

## Triggers and responsibilities

| Event | CI tests | SDK preparation | FastECU build | Draft release |
| --- | --- | --- | --- | --- |
| Ordinary branch push or merge | No | No | No | No |
| PR opened, updated or reopened | Yes | No | No | No |
| Manual Release builds dispatch on the default branch | Yes | Yes | No | No |
| Explicit `sdk-prepare-*` tag | Yes | Yes | No | No |
| Version tag matching `software_version` | Yes | No (restore only) | Yes | Yes |

`CI` builds only the standalone regression and native Qt test programs,
not FastECU. It has a read-only token and cancels superseded PR checks.
`Release builds` reuses CI. It has separate SDK-preparation and release
modes; no release is published automatically. Full compilation errors can
therefore be detected later than PR checks. A successful CI is not a full
GUI, Windows, or ECU hardware acceptance test.

## Windows SDK preparation

The four Windows jobs use Vcpkg `a7ec8170916d8c01ce1efc151de2b36aec45702b`
and SHA-256-pinned MinGW GCC 15.2.0 MSVCRT archives
(`niXman/mingw-builds-binaries`, `15.2.0-rt_v13-rev1`). They build static,
release-only SDKs. Qt 5 targets WinAPI 0x0601. The Qt 5 port is patched
before Vcpkg installation to fix only the selected build configuration's
Makefile: the pinned recipe otherwise tries to read a nonexistent Debug
Makefile in release-only mode. Qt 6 uses the unmodified Vcpkg recipe.
Both Qt versions use the port's explicit release `qt.conf` template, with
resolved library/header/prefix checks; no Qt installation on PATH is used.

1. From the reviewed candidate commit, create and push a preparation tag:

   ```sh
   git tag sdk-prepare-01
   git push origin refs/tags/sdk-prepare-01
   ```

   Or after the workflow is on the default branch, run `Release builds`
   manually there. Preparation builds SDK dependencies only (plus CI test
   programs); it never compiles FastECU or creates a GitHub Release.
2. All four Windows jobs must succeed. Their artifacts are named
   `sdk-qt5-win32`, `sdk-qt5-win64`, `sdk-qt6-win32`, `sdk-qt6-win64`.
   Each contains a Vcpkg binary package cache and `sdk-manifest.json`, which
   records Qt version, architecture, toolchain revision, compiler hash,
   triplet settings, requested ports, recipe patches and package SHA-256.
3. Set repository Settings > Secrets and variables > Actions > Variables
   `WINDOWS_SDK_RUN_ID` to that successful `Release builds` run ID. The
   preparation run must come from this repository and an ancestor of the
   release commit. A successful explicit preparation tag on a candidate
   branch is accepted after that candidate becomes part of release history.
4. Release jobs download the matching artifacts across runs and validate
   their manifests. Vcpkg uses `--only-binarycaching` with a read-only cache.
   Missing or incompatible packages fail the release, rather than silently
   compiling Qt again. Changing application sources or packaging logic does
   not invalidate the SDK. Changes to toolchain, ports, ABI or recipe patches
   require fresh preparation. Artifacts expire after 90 days (or earlier
   if repository policy deletes them); prepare new SDKs when needed.

The first cold preparation takes substantially longer than compiling the
application. The compiler and Vcpkg bootstrap tools may still be downloaded
on each hosted runner. Ordinary GitHub Actions caches scoped to a PR or tag
are not used as the release SDK source. Failed Windows jobs upload their
available diagnostics from a single workspace directory.

The original manual MXE and MSYS2 scripts remain available, but are not
invoked by these workflows. Vcpkg community MinGW triplets are experimental:
SDK restoration, all four application builds and Win7 VM acceptance must
be verified before advertising compatibility.

## Release

After review, update `software_version` in `file_actions.h` and push a new
version tag pointing to the approved commit. Do not reuse published tags.
Release builds require successful CI, all seven target packages and exact
structural verification. A separate job with contents:write generates
`RELEASE_NOTES.md` from complete Git history and creates a draft release.
The first release is bounded by the excluded commit
`c9c07e02e82b20578f3172d13ff75197400eebaf`; subsequent releases start after
the previous published ancestor, never below that floor. Review and publish
the draft manually. Existing releases are never overwritten.

| Target | SDK | Asset suffix |
| --- | --- | --- |
| Windows x86 | Qt 5.15.19 | win32-qt5.zip |
| Windows x64 | Qt 5.15.19 | win64-qt5.zip |
| Windows x86 | Qt 6.12.0 | win32-qt6.zip |
| Windows x64 | Qt 6.12.0 | win64-qt6.zip |
| Linux x86_64 | Qt 6.9.3, Ubuntu 22.04 | linux-x86_64.AppImage |
| Linux aarch64 | Qt 6.9.3, Ubuntu 24.04 | linux-aarch64.AppImage |
| Flatpak | KDE SDK 6.10 | linux-flatpak.zip |

The Flatpak ZIP contains the manifest, not the compiled Flatpak bundle.
The local Flatpak build validates it. The manifest references the current
repository and version tag. Both x64 ZIPs include an x86 J2534 bridge helper.
The verifier checks exact names, ZIP CRC, member lists, PE/ELF architecture,
manifest repository/tag and SHA-256. No hardware acceptance is implied.

## Windows 7 acceptance

Qt 5 WinAPI settings, MSVCRT selection, PE import checks and clean-PATH
startup on modern Windows are necessary checks, not proof of Win7 support.
On Windows 7 SP1 x86 test the Qt 5 x86 ZIP; on Windows 7 SP1 x64 test both
Qt 5 packages. Extract, run `FastECU.exe --help`, open the GUI, Settings,
HEX Editor and ECU Logger without an attached ECU, close and restart.
Run the x64 package's x86 helper without arguments (usage, exit code 1).
Record OS updates, archive SHA-256 and errors. Test real J2534 hardware
separately. Do not publish a Windows 7 compatibility claim without evidence.
