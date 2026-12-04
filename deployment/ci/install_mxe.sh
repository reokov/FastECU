#!/usr/bin/env bash
# Install an already-built, trusted MXE SDK on a disposable Linux CI runner.
# The archive must contain usr/ and be built for the same host and prefix.
set -euo pipefail
: "${MXE_SDK_URL:?Configure MXE_SDK_URL in repository Actions variables}"
: "${MXE_SDK_SHA256:?Configure MXE_SDK_SHA256 in repository Actions variables}"
: "${MXE_DIR:?Configure the original absolute MXE installation prefix}"
: "${ARCH:?Expected 32 or 64}"
[[ "$MXE_SDK_URL" == https://* ]] || { echo 'MXE SDK must use HTTPS' >&2; exit 1; }
[[ "$MXE_SDK_SHA256" =~ ^[0-9a-fA-F]{64}$ ]] || { echo 'Invalid MXE SDK SHA-256' >&2; exit 1; }
[[ "$MXE_DIR" =~ ^(/opt/[a-zA-Z0-9_-]+|/home/[a-zA-Z0-9_-]+/\.mxe)$ ]] || {
    echo 'Use a dedicated /opt/name or /home/name/.mxe prefix' >&2; exit 1;
}
[[ "$ARCH" == 32 || "$ARCH" == 64 ]] || exit 1
if [[ -L "$MXE_DIR" ]] || { [[ -d "$MXE_DIR" ]] && [[ -n "$(ls -A "$MXE_DIR")" ]]; }; then
    echo 'MXE destination must be empty and not a symlink' >&2; exit 1
fi
archive=$(mktemp)
trap 'rm -f -- "$archive"' EXIT
curl --proto '=https' --proto-redir '=https' --fail --location --retry 3 --silent --show-error \
    "$MXE_SDK_URL" -o "$archive"
printf '%s  %s\n' "$MXE_SDK_SHA256" "$archive" | sha256sum --check --strict -
sudo mkdir -p "$MXE_DIR"
sudo chown "$(id -u):$(id -g)" "$MXE_DIR"
tar --extract --file "$archive" --directory "$MXE_DIR" --no-same-owner
export PATH="$MXE_DIR/usr/bin:$PATH"
check_qt() {
    local target=$1 suffix=$2 expected=$3
    local qmake="$MXE_DIR/usr/bin/$target-$suffix"
    [[ -x "$qmake" ]] || { echo "Missing $qmake" >&2; exit 1; }
    [[ "$("$qmake" -query QT_VERSION)" == "$expected" ]] || { echo "Expected Qt $expected" >&2; exit 1; }
    "$qmake" -query
    "$target-g++" --version
}
check_qt i686-w64-mingw32.static qmake-qt5 5.15.19
if [[ "$ARCH" == 32 ]]; then
    check_qt i686-w64-mingw32.static qt6-qmake 6.12.0
else
    check_qt x86_64-w64-mingw32.static qt6-qmake 6.12.0
fi
