#!/usr/bin/env bash
# Package the Blood executable without modifying the Python AppImage build.
set -euo pipefail

ROOT="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
TOOL="${APPIMAGETOOL:-appimagetool}"
ARCH="${ARCH:-$(uname -m)}"
OUTPUT="$ROOT/dist/RoadScan-native-$ARCH.AppImage"

if ! command -v "$TOOL" >/dev/null; then
  echo "Set APPIMAGETOOL to an appimagetool executable." >&2
  exit 1
fi

PLUGINS="${QT_PLUGIN_ROOT:-$(qmake6 -query QT_INSTALL_PLUGINS)}"
make -C "$ROOT/native"
mkdir -p "$ROOT/build" "$ROOT/dist"
STAGE="$(mktemp -d "$ROOT/build/native-appimage.XXXXXXXX")"
trap 'rm -rf -- "$STAGE"' EXIT
APPDIR="$STAGE/RoadScan.AppDir"
install -Dm755 "$ROOT/native/roadscan" "$APPDIR/usr/bin/RoadScan"
install -m644 "$ROOT"/packaging/roadscan.{desktop,svg} "$APPDIR/"

cat > "$APPDIR/AppRun" <<'RUN'
#!/bin/sh
set -eu
root="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
export LD_LIBRARY_PATH="$root/usr/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export QT_PLUGIN_PATH="$root/usr/plugins"
export QT_QPA_PLATFORM_PLUGIN_PATH="$QT_PLUGIN_PATH/platforms"
case "${1-}" in
  ""|--demo|--serial-port|--can-channel) set -- gui "$@" ;;
esac
exec "$root/usr/bin/RoadScan" "$@"
RUN
chmod +x "$APPDIR/AppRun"
printf '[Paths]\nPrefix=..\nPlugins=plugins\n' > "$APPDIR/usr/bin/qt.conf"

# X11 and offscreen are required. Include Wayland and SVG when installed.
shopt -s nullglob
plugins=("$PLUGINS/platforms/libqxcb.so" "$PLUGINS/platforms/libqoffscreen.so"
         "$PLUGINS"/xcbglintegrations/*.so "$PLUGINS"/platforms/libqwayland*.so
         "$PLUGINS"/wayland-{decoration-client,graphics-integration-client,shell-integration}/*.so
         "$PLUGINS"/{imageformats,iconengines}/libqsvg*.so)
for file in "${plugins[@]}"; do
  install -Dm755 "$file" "$APPDIR/usr/plugins/${file#"$PLUGINS"/}"
done

# Follow plugin dependencies too (e.g. Qt6XcbQpa). Keep libc, graphics drivers
# and the host window system outside the image.
ldd "$APPDIR/usr/bin/RoadScan" "${plugins[@]}" > "$STAGE/dependencies"
if grep '=> not found' "$STAGE/dependencies" >&2; then exit 1; fi
awk '$2 == "=>" && $1 ~ /^(libQt6|libsqlite3[.]|libicu|libdouble-conversion|libb2[.]|libmd4c)/ {
  print $1, $3
}' "$STAGE/dependencies" | sort -u | while read -r soname path; do
  install -Dm755 "$path" "$APPDIR/usr/lib/$soname"
done
for package in qt6-base qt6-wayland qt6-svg; do
  if [[ -d /usr/share/licenses/$package ]]; then
    mkdir -p "$APPDIR/usr/share/licenses"
    cp -RL "/usr/share/licenses/$package" "$APPDIR/usr/share/licenses/"
  fi
done

"$APPDIR/AppRun" demo >/dev/null
args=()
if [[ -n "${APPIMAGE_RUNTIME:-}" ]]; then args+=(--runtime-file "$APPIMAGE_RUNTIME"); fi
ARCH="$ARCH" "$TOOL" --appimage-extract-and-run "${args[@]}" "$APPDIR" "$STAGE/RoadScan.AppImage"
chmod +x "$STAGE/RoadScan.AppImage"
mv -- "$STAGE/RoadScan.AppImage" "$OUTPUT"
echo "Created $OUTPUT"
