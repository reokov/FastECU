# MSYS2 offline and native test runner

From the repository root in MSYS2 UCRT64:

```bash
bash deployment/test_hex_ui_msys2.sh
```

This command is independent of the application build. It discovers top-level
`tests/*_test.pro`, `tests/*_test.cpp`, `tests/test_*.py` and
`tests/test_*.sh`. A C++ source with a matching qmake project is built only
through that project. The scripts run from the source root; compiled test
artifacts go under `deployment/build/tests/<test-name>/`. If no matching
regular files exist (including an absent tests directory), print
`No tests found in tests directory.` and exit 0 without creating directories
or requiring a test toolchain.

With tests present, a fresh log is automatically created at
`deployment/build/logs/test_YYYYMMDD_HHMMSS_XXXXXX.log`. Timestamped output,
including stdout and stderr, is also streamed to the console. The log shows
each test's PASS/FAIL/SKIP, the first failure status and aggregate counts.
The runner continues after an individual test fails; its exit code preserves
the first failure or, if tests pass, a logging pipeline failure.

The test toolchains must be installed as needed: Qt 6/qmake, mingw32-make,
GCC, Python 3, pkg-config/libxml2, and Java/JDK for the descriptor-cluster
comparison. Existing Python tests keep their original compiler flags,
including UBSan where configured; standalone C++ tests use C++11,
`-O1 -Wall -Wextra -Werror`. Missing or incompatible dependencies are
reported as failures, not silently skipped. The Denso reference test alone
is explicitly skipped in the automatic run because it requires a supplied
ROM and external reference JAR; use its documented manual invocation.
No hardware operations are performed by the existing offline/native suites.

Runner regression (synthetic tools and temporary fixtures; also runnable in
a Linux Bash environment):

```bash
bash tests/test_msys2_runner.sh
```

The regression checks missing/empty tests, discovery and duplicate avoidance,
test arguments, skip reporting, failure continuation, unique timestamped logs
and exit status propagation through awk/tee. Passing this regression does
not establish native Qt or full MSYS2 test-suite compatibility.
