#!/usr/bin/env bash
# Exercise only the recorded demo. Do not invoke discovery, even on failure.
set -euo pipefail
image="$(realpath "${1:?provide a native AppImage}")"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
cd "$tmp"
mkdir -m 700 home run
clean=(env -i HOME="$tmp/home" TMPDIR="$tmp" PATH=/usr/bin:/bin LC_ALL=C.UTF-8 XDG_RUNTIME_DIR="$tmp/run")
timeout 30 "${clean[@]}" "$image" --appimage-extract-and-run demo >result.json
python3 -I - <<'PY'
import json
with open("result.json", encoding="utf-8") as stream:
    scan = json.load(stream)
assert scan["adapter_name"] == "Recorded vehicle session"
assert scan["trouble_codes"][0]["code"] == "P0133"
assert scan["warnings"] == []
assert any(item["key"] == "rpm" for item in scan["live_values"])
PY
timeout 30 "${clean[@]}" "$image" --appimage-extract > /dev/null
test -x squashfs-root/AppRun
test -f squashfs-root/usr/plugins/platforms/libqoffscreen.so
test -f squashfs-root/usr/plugins/platforms/libqxcb.so
# Check that the staged executable uses the bundled Qt and SQLite libraries.
"${clean[@]}" LD_LIBRARY_PATH="$tmp/squashfs-root/usr/lib" ldd squashfs-root/usr/bin/RoadScan >libs
if grep 'not found' libs; then exit 1; fi
for lib in libQt6Widgets libQt6Core libsqlite3; do
    grep -F "$lib." libs | grep -Fq "$tmp/squashfs-root/usr/lib/"
done
# Require actual platform plugin loading and a sustained event loop. GUI
# interactions are tested separately in tests/native_ui.sh.
smoke_gui() {
    local platform="$1" status=0
    shift
    "${clean[@]}" "$@" QT_QPA_PLATFORM="$platform" \
        ./squashfs-root/AppRun gui --demo > /dev/null 2>"$platform.log" &
    local pid=$!
    # Some Qt builds omit debug messages. Inspect the actual loaded plugin.
    for attempt in {1..30}; do
        sleep 0.2
        kill -0 "$pid" 2>/dev/null || break
        if grep -Fq "$tmp/squashfs-root/usr/plugins/platforms/libq$platform" "/proc/$pid/maps"; then
            sleep 1
            if kill -0 "$pid" 2>/dev/null; then status=1; fi
            break
        fi
    done
    kill -KILL "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
    if [[ "$status" != 1 ]]; then
        echo "Failed to verify bundled $platform startup" >&2
        tail -20 "$platform.log" >&2
        return 1
    fi
    echo "Demo startup passed on $platform"
}
smoke_gui offscreen QT_SCALE_FACTOR=1.5
if [[ -n "${ROADSCAN_TEST_X11:-}" ]]; then
    smoke_gui xcb "DISPLAY=${DISPLAY:?}" "XAUTHORITY=${XAUTHORITY:-$HOME/.Xauthority}"
fi
if [[ -n "${ROADSCAN_TEST_WAYLAND:-}" ]]; then
    smoke_gui wayland "XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:?}" "WAYLAND_DISPLAY=${WAYLAND_DISPLAY:?}"
fi
test ! -e home/.local/share/roadscan/scans.db
echo "Extracted AppImage demo passed in isolated HOME"
