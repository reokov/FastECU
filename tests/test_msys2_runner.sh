#!/usr/bin/env bash
# Test the runner against synthetic tools/files, without native Qt or an ECU.
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf -- "$WORK"' EXIT
FIXTURE="$WORK/FastECU test fixture"
mkdir -p "$FIXTURE/deployment"
cp "$SRC/deployment/test_hex_ui_msys2.sh" "$FIXTURE/deployment/"
RUNNER="$FIXTURE/deployment/test_hex_ui_msys2.sh"
LOG_DIR="$FIXTURE/deployment/build/logs"

for phase in absent empty; do
    if [[ "$phase" == empty ]]; then
        mkdir -p "$FIXTURE/tests/test_directory.py"
        touch "$FIXTURE/tests/README.md" "$FIXTURE/tests/audit.py"
    fi
    out="$(MSYSTEM= MINGW_PREFIX= bash "$RUNNER" 2>&1)"
    [[ "$out" == 'No tests found in tests directory.' ]]
    [[ ! -e "$FIXTURE/deployment/build" ]]
done

export MSYSTEM=UCRT64 MINGW_PREFIX=/ucrt64
# Export mocks only into the fixture's child Bash processes.
write_exe() {
    cat > "$1" <<'STUB'
#!/usr/bin/env bash
printf 'executable: %s\n' "${0##*/}"
printf 'arg: %s\n' "$@"
STUB
    chmod +x "$1"
}
qmake6() {
    if [[ "$1" == -query ]]; then echo 6.12.0; return; fi
    echo "qmake: ${1##*/}"
    if [[ "$1" == */bad_qt_test.pro ]]; then return 29; fi
}
cygpath() { printf '%s\n' "$2"; }
mingw32-make() { echo "make: ${PWD##*/}"; write_exe "$PWD/${PWD##*/}.exe"; }
pkg-config() { echo '-I/mock/libxml2 -lxml2'; }
g++() {
    local arg output= next=0
    printf 'compile: %s\n' "$*"
    for arg in "$@"; do
        if [[ "$arg" == */broken_test.cpp ]]; then return 31; fi
        if (( next )); then output="$arg"; next=0; fi
        if [[ "$arg" == -o ]]; then next=1; fi
    done
    [[ -n "$output" ]] || return 32
    write_exe "$output"
}
python3() {
    [[ "$1" == -u && "${PYTHONDONTWRITEBYTECODE:-}" == 1 ]] || return 33
    echo "python: ${2##*/}"
    if [[ "$2" == */test_fail.py ]]; then return 23; fi
}
export -f write_exe qmake6 cygpath mingw32-make pkg-config g++ python3
mkdir -p "$FIXTURE/config"
touch "$FIXTURE/config/menu.cfg" "$FIXTURE/config/protocols.cfg"
touch "$FIXTURE/tests/"{native_test.pro,native_test.cpp,definition_resolver_test.cpp,r14_catalog_test.cpp,test_denso_table_finder.py,test_ok.py,test_z_last.py}
printf 'echo shell-fixture\n' > "$FIXTURE/tests/test_shell.sh"

run() {
    local expected="$1" rc=0
    out="$(bash "$RUNNER" 2>&1)" || rc=$?
    if (( rc != expected )); then printf '%s\n' "$out"; return 1; fi
}
contains() { if ! grep -Fq -- "$1" <<< "$out"; then printf '%s\n' "$out"; return 1; fi; }
absent() { if grep -Fq -- "$1" <<< "$out"; then printf '%s\n' "$out"; return 1; fi; }
log_count() { local files; shopt -s nullglob; files=("$LOG_DIR"/test_*.log); [[ "${#files[@]}" == "$1" ]]; }

run 0
contains 'Summary: total=7 passed=6 failed=0 skipped=1'
contains '[PASS] native_test.pro'
contains '[SKIP] test_denso_table_finder.py'
contains 'shell-fixture'
contains '-lxml2'
contains "arg: $FIXTURE/config/menu.cfg"
contains "arg: $FIXTURE/config/protocols.cfg"
absent '[RUN] native_test.cpp'
absent 'python: test_denso_table_finder.py'
log_count 1
grep -Eq '^\[[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}\] Started:' "$LOG_DIR"/test_*.log
grep -Fq 'Finished: exit=0' "$LOG_DIR"/test_*.log

touch "$FIXTURE/tests/"{bad_qt_test.pro,broken_test.cpp,test_fail.py}
run 29
contains '[FAIL] bad_qt_test.pro (exit=29)'
absent '] make: bad_qt_test'
contains '[FAIL] broken_test.cpp (exit=31)'
absent 'executable: broken_test.exe'
contains '[FAIL] test_fail.py (exit=23)'
contains '[PASS] test_z_last.py'
contains 'Summary: total=10 passed=6 failed=3 skipped=1'
contains 'Finished: exit=29'
log_count 2
rm "$FIXTURE/tests/"{bad_qt_test.pro,broken_test.cpp,test_fail.py}

rc=0
out="$(MSYSTEM= MINGW_PREFIX= bash "$RUNNER" 2>&1)" || rc=$?
[[ "$rc" == 1 ]]
contains 'Run this script in MSYS2 UCRT64.'
contains 'Finished: exit=1'
absent '[RUN]'
log_count 3

# Logging pipeline failures must not be reported as a successful test run.
awk() { command awk "$@"; return 17; }
export -f awk
run 17
contains 'Summary: total=7 passed=6 failed=0 skipped=1'
log_count 4
unset -f awk
tee() { command tee "$@"; return 18; }
export -f tee
run 18
contains 'Finished: exit=0'
log_count 5
touch "$FIXTURE/tests/test_fail.py"
run 23
contains '[FAIL] test_fail.py (exit=23)'
contains '[PASS] test_z_last.py'
log_count 6

echo 'PASS: MSYS2 runner discovery, empty directory, all test types, skipped fixtures, continuation, logs and exit status'
