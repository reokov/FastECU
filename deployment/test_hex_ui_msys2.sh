#!/usr/bin/env bash
# Run the available offline and native Qt tests; no ECU required.
set -uo pipefail
set +e
DEPLOY="$(cd "$(dirname "$0")" && pwd)" || exit 1
SRC="$(dirname "$DEPLOY")"

# Discover tests before checking toolchains or creating logs/build directories.
shopt -s nullglob
TESTS=()
for test in "$SRC"/tests/*_test.pro "$SRC"/tests/*_test.cpp "$SRC"/tests/test_*.py "$SRC"/tests/test_*.sh; do
    [[ -f "$test" ]] || continue
    if [[ "$test" == *.cpp && -f "${test%.cpp}.pro" ]]; then continue; fi
    TESTS+=("$test")
done
if (( ${#TESTS[@]} == 0 )); then
    echo 'No tests found in tests directory.'
    exit 0
fi

LOG_DIR="$DEPLOY/build/logs"
mkdir -p -- "$LOG_DIR" || exit 1
LOG="$(mktemp "$LOG_DIR/test_$(date +%Y%m%d_%H%M%S)_XXXXXX.log")" || exit 1
printf 'Test log: %s\n' "$LOG"

(
    set -uo pipefail
    SECONDS=0
    trap 'rc=$?; echo "Finished: exit=$rc, elapsed=${SECONDS}s"; exit "$rc"' EXIT
    printf 'Started: %s\n' "$(date '+%Y-%m-%d %H:%M:%S %z')"
    [[ "${MSYSTEM:-}" == UCRT64 && "${MINGW_PREFIX:-}" == /ucrt64 ]] || {
        echo 'Run this script in MSYS2 UCRT64.' >&2; exit 1;
    }
    cd "$SRC" || exit 1
    BUILD="$DEPLOY/build/tests"
    passed=0 failed=0 skipped=0 first_failure=0
    for test in "${TESTS[@]}"; do
        filename="${test##*/}"
        name="${filename%.*}"
        if [[ "$filename" == test_denso_table_finder.py ]]; then
            echo "[SKIP] $filename (requires external ROM and reference JAR; run manually)"
            skipped=$((skipped + 1))
            continue
        fi
        echo "[RUN] $filename"
        # Separate shell preserves errexit while allowing subsequent tests to run.
        (
            set -euo pipefail
            case "$test" in
                *.pro)
                    QMAKE="$(command -v qmake6 || command -v qmake)"
                    [[ "$("$QMAKE" -query QT_VERSION)" == 6.* ]] || { echo 'Qt 6 required.' >&2; exit 1; }
                    echo "Qt version: $("$QMAKE" -query QT_VERSION)"
                    mkdir -p -- "$BUILD/$name"
                    cd "$BUILD/$name"
                    project="$(cygpath -m "$test")"
                    include="$(cygpath -m "$MINGW_PREFIX/include")"
                    lib="$(cygpath -m "$MINGW_PREFIX/lib")"
                    "$QMAKE" "$project" CONFIG+=release CONFIG-=debug_and_release CONFIG+=c++17 \
                        "INCLUDEPATH+=$include" "LIBS+=-L$lib"
                    mingw32-make -j"${JOBS:-6}"
                    mapfile -t EXES < <(find "$PWD" -type f -iname "$name.exe")
                    [[ "${#EXES[@]}" == 1 ]] || { echo "Expected exactly one $name.exe." >&2; exit 1; }
                    "${EXES[0]}"
                    ;;
                *.cpp)
                    mkdir -p -- "$BUILD/$name"
                    EXE="$BUILD/$name/$name.exe"
                    flags=()
                    case "$name" in
                        definition_resolver_test|descriptor_targets_test|r14_catalog_test|table_inspector_export_test)
                            xml_flags="$(pkg-config --cflags --libs libxml-2.0)"
                            read -r -a flags <<< "$xml_flags"
                            ;;
                    esac
                    g++ -std=c++11 -O1 -Wall -Wextra -Werror -I"$SRC" "$test" "${flags[@]}" -o "$EXE"
                    if [[ "$name" == r14_catalog_test ]]; then
                        "$EXE" "$SRC/config/menu.cfg" "$SRC/config/protocols.cfg"
                    else
                        "$EXE"
                    fi
                    ;;
                *.py)
                    PYTHON="$(command -v python3 || command -v python)"
                    PYTHONDONTWRITEBYTECODE=1 "$PYTHON" -u "$test"
                    ;;
                *.sh)
                    bash "$test"
                    ;;
            esac
        )
        rc=$?
        if (( rc == 0 )); then
            echo "[PASS] $filename"
            passed=$((passed + 1))
        else
            echo "[FAIL] $filename (exit=$rc)"
            failed=$((failed + 1))
            if (( first_failure == 0 )); then first_failure=$rc; fi
        fi
    done
    printf 'Summary: total=%s passed=%s failed=%s skipped=%s\n' "${#TESTS[@]}" "$passed" "$failed" "$skipped"
    exit "$first_failure"
) 2>&1 | awk '{ sub(/\r$/, ""); print strftime("[%Y-%m-%d %H:%M:%S]"), $0; fflush() }' | tee "$LOG"
status=("${PIPESTATUS[@]}")
printf 'Test log: %s\n' "$LOG"
if (( status[0] != 0 )); then exit "${status[0]}"; fi
if (( status[1] != 0 )); then exit "${status[1]}"; fi
exit "${status[2]}"
