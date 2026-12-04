# CI and release builds

The workflows are repository-independent. The application baseline is C++17
for both Qt 5 and Qt 6. The bridge compatibility check intentionally still
compiles the three bridge translation units in strict C++11, independently of
the application and the C++17 helper.

## Build matrix

`CI` runs offline Hitachi, ECU Logger, J2534 and release packaging checks and
builds the application and two native Qt tests against the Ubuntu Qt 5 SDK.
It runs when a PR is opened, updated or reopened, and on manual request,
with a read-only token. Ordinary branch pushes and merges do not trigger
standalone CI. A new PR run cancels the superseded run for that PR. This is
not a full GUI or hardware acceptance test; the existing HEX Editor native
suite needs separate investigation before it can become a required check.

`Release builds` reuses CI and uses existing MXE, AppImage and Flatpak scripts:

| Target | SDK | Published asset suffix |
| --- | --- | --- |
| Windows x86 | Qt 6.12.0, static MXE | win32-qt6.zip |
| Windows x64 + x86 J2534 helper | Qt 6.12.0, static MXE | win64-qt6.zip |
| Linux x86_64 | Qt 6.9.3, Ubuntu 22.04 container | linux-x86_64.AppImage |
| Linux aarch64 | Qt 6.9.3, Ubuntu 24.04 container | linux-aarch64.AppImage |
| Flatpak | KDE SDK 6.10 | linux-flatpak.zip |
| Windows x86 legacy | Qt 5.15.19, static MXE | compile check only |

The Flatpak ZIP contains a manifest, as in previous releases, not a compiled
Flatpak bundle. The workflow also builds the local Flatpak to validate it.
The x64 ZIP includes FastECU.exe, LICENSE and j2534_bridge/j2534_bridge_host.exe.
The release verifier requires exactly the five expected filenames, checks ZIP
CRC and member lists, PE/ELF architecture headers and manifest repository/tag,
and logs SHA-256 digests. These are structural checks, not runtime acceptance.

## One-time MXE provisioning (required for Windows jobs)

Provide a trusted, complete prebuilt static MXE SDK for an Ubuntu 24.04 x86_64
host, with both MinGW targets and the required Qt modules (Core, GUI, Widgets,
XML, Charts, SerialPort, RemoteObjects, WebSockets and their dependencies),
OpenSSL and the x86 C++17 compiler for the bridge. The archive must contain
`usr/` at its root and retain its original absolute installation prefix;
MXE is not assumed to be relocatable. Record the MXE commit, host distribution,
compiler and any additional recipes or patches alongside the SDK.

The maintainer reports Fedora 44, MXE commit
`0c61d76430733c65f7ecc514a0c5aeb814c4b00a`, and 5.9 GiB in
`~/.mxe/usr`. The two Qt base recipes at this exact commit confirm
5.15.19 and 6.12.0. The Qt 6 RemoteObjects recipe is not present in that
checked source tree. The existing Ubuntu 24.04 runner is not assumed to
be ABI-compatible with a Fedora 44-built SDK. Validate a compatible SDK
(or a matching Fedora container) and its host dependencies before enabling
Windows releases. The Fedora container path is not yet implemented.
A source-only MXE clone is not sufficient.

Example, if the SDK has been built and tested at `/opt/fastecu-mxe`:

```sh
tar -C /opt/fastecu-mxe -czf mxe-sdk-ubuntu24.04.tar.gz usr
sha256sum mxe-sdk-ubuntu24.04.tar.gz
```

Host the archive at a trusted HTTPS location (e.g. a separate toolchain
release; do not commit large binaries or proprietary DLLs to FastECU). Set
repository Settings > Secrets and variables > Actions > Variables:

- `MXE_SDK_URL`: HTTPS download URL.
- `MXE_SDK_SHA256`: SHA-256 of exactly that archive.
- `MXE_SDK_PREFIX`: original absolute prefix, defaults to `/opt/fastecu-mxe`.
  A dedicated `/opt/name` or `/home/name/.mxe` is supported.

The SDK archive is verified before extraction on disposable hosted runners.
The jobs reject missing SDK variables or different Qt versions. They do not
use a self-hosted runner or run on untrusted pull_request_target events.
If the host toolchain depends on additional host libraries, the SDK setup
must be validated and those requirements documented before enabling releases.
Also check the extracted SDK size against the runner disk budget; if the full
SDK is too large, split provisioning by target or use a larger isolated runner.

## Run and publish

1. Enable Actions in the fork and configure the MXE variables above.
2. Open a PR to run the CI checks; updates to an open PR run the checks
   again. To validate the full matrix before merging, push an explicit
   `ci-test-*` tag pointing to the candidate commit, for example:

   ```sh
   git tag ci-test-cxx17-01
   git push origin refs/tags/ci-test-cxx17-01
   ```

   Ordinary branch pushes do not start release builds. The test tag runs
   the full matrix, uploads artifacts using `software_version`, and never
   publishes a release. Without an MXE SDK the Windows jobs fail provisioning;
   the Linux jobs can still be tested if `checks` passes. Configure the
   SDK and rerun failed jobs or push a new test tag. Once the workflow is
   on the default branch, use Actions > Release builds > Run workflow
   for another non-publishing validation run.
3. Once the workflow is validated, merge the approved contribution. Update
   `software_version` in `file_actions.h` to the intended new version, review
   and commit it. Create a new tag exactly equal to that version on the
   reviewed commit and push it. Do not reuse a published release tag.
4. A version-tag push builds and validates every required target. Only after
   all jobs pass, a separate job with contents:write creates a draft GitHub
   Release in the current repository. Review and publish the draft manually.
   Existing releases are never overwritten by the workflow.

Both upstream and forks follow the same procedure. The Flatpak release
manifest references the repository which created the release, rather than a
hard-coded upstream URL. GitHub-hosted runner, SDK installation, full MXE,
AppImage and Flatpak execution need a successful first real Actions run;
local syntax and synthetic checks do not certify those environments.

## Experimental Windows builds with Vcpkg

`Windows Vcpkg validation` is a separate, non-publishing workflow. It does
not replace the proven Linux jobs or the existing MXE release path yet.
It runs for PRs that change its configuration/build script/tests, by an
explicit `vcpkg-test-*` tag, or by manual dispatch after it is on the default
branch. Ordinary branch pushes do not launch the matrix.

| Qt | Target | Compiler | Intended runtime |
| --- | --- | --- | --- |
| 5.15.19 | x86 / x64 | GCC 15.2.0 MSVCRT | Windows 7 SP1 candidate |
| 6.12.0 | x86 / x64 | GCC 15.2.0 MSVCRT | Windows 10/11 candidate |

Vcpkg is pinned to `a7ec8170916d8c01ce1efc151de2b36aec45702b`.
The MinGW archives from niXman/mingw-builds-binaries release
`15.2.0-rt_v13-rev1` are pinned by SHA-256. Dependencies are built in
release-only static overlay triplets with the same host and target triplet.
Qt 5 uses `WINVER` and `_WIN32_WINNT` 0x0601; GCC is MSVCRT rather than
UCRT. These measures do NOT prove Windows 7 compatibility, since the
prebuilt compiler runtimes and every dependency also matter. The community
MinGW triplets are not covered by the Vcpkg curated registry's CI.

The job runs the two existing native Qt tests and checks PE architecture,
DLL imports, `FastECU --help` with a clean PATH, and ZIP contents. Both x64
packages include the x86 J2534 bridge helper. No private SDK, vendor DLL or
release-publishing permission is needed. Cold dependency builds may take
several hours and exhaust the standard runner's disk/time budget; cached
Vcpkg binary packages reduce subsequent rebuilds. No untested configuration
is advertised as a supported release.

To validate the exact candidate before merge:

```sh
git tag vcpkg-test-01
git push origin refs/tags/vcpkg-test-01
```

Download the `vcpkg-qt5-win32`, `vcpkg-qt5-win64`, `vcpkg-qt6-win32`,
and `vcpkg-qt6-win64` artifacts from the run. The nested ZIP layout is the
same as the MXE portable packages. The first real workflow run and all four
builds must pass before changing `release.yml` to use Vcpkg.

Windows 7 acceptance is separate: on a clean Windows 7 SP1 x86 VM run the
Qt 5 x86 package, and on a clean Windows 7 SP1 x64 VM run both Qt 5 packages.
Extract the ZIP, run `FastECU.exe --help` in a command prompt, start the GUI,
open Settings, HEX Editor and ECU Logger (do not connect or write an ECU),
close normally and restart. For x64, run the bundled x86 helper without
arguments (expected usage message and exit code 1). Record Windows build,
installed updates, package SHA-256 and any loader/runtime error. Test J2534
with a known read-only bench separately; no hardware claim is made from
these smoke tests. Windows-hosted GitHub runners are not Windows 7 VMs.
