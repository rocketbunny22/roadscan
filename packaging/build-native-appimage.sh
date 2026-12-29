#!/usr/bin/env bash
# Package the Blood executable without modifying the Python AppImage build.
set -euo pipefail

ROOT="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
TOOL="${APPIMAGETOOL:-$ROOT/build/native-tools/appimagetool}"
RUNTIME="${APPIMAGE_RUNTIME:-$ROOT/build/native-tools/runtime}"
ARCH="${ARCH:-$(uname -m)}"
OUTPUT="$ROOT/dist/RoadScan-native-$ARCH.AppImage"

if [[ "$ARCH" != x86_64 || "$(uname -m)" != x86_64 ]]; then
  echo "Verified packaging inputs are for Linux x86-64 only." >&2
  exit 1
fi
if [[ ! -x "$TOOL" || ! -f "$RUNTIME" ]]; then
  echo "Run ./packaging/fetch-native-tools.sh build/native-tools first." >&2
  exit 1
fi
verify_input() {
  local expected
  expected="$(awk -v key="$1" '$2 == key {print $1}' "$ROOT/packaging/appimage-inputs.sha256")"
  [[ -n "$expected" && "$(sha256sum < "$2" | cut -d' ' -f1)" == "$expected" ]] ||
    { echo "Unexpected $1 checksum. Refusing to package." >&2; exit 1; }
}
verify_input appimagetool "$TOOL"
verify_input runtime "$RUNTIME"

PLUGINS="${QT_PLUGIN_ROOT:-$(qmake6 -query QT_INSTALL_PLUGINS)}"
make -C "$ROOT/native"
mkdir -p "$ROOT/build" "$ROOT/dist"
STAGE="$(mktemp -d "$ROOT/build/native-appimage.XXXXXXXX")"
trap 'rm -rf -- "$STAGE"' EXIT
APPDIR="$STAGE/RoadScan.AppDir"
install -Dm755 "$ROOT/native/roadscan" "$APPDIR/usr/bin/RoadScan"
install -m644 "$ROOT"/packaging/roadscan.{desktop,svg} "$APPDIR/"
rsvg-convert "$APPDIR/roadscan.svg" -o "$APPDIR/roadscan.png"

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
# Include installed notices and inventory. This is not redistribution approval.
mkdir -p "$APPDIR/usr/share/doc/roadscan"
(cd "$APPDIR" && find usr/lib usr/plugins -type f -print0 | sort -z | xargs -0 sha256sum) > "$APPDIR/usr/share/doc/roadscan/bundled.sha256"
toolchain="$(dirname "$(realpath "$(command -v blood)")")"
for notice in LICENSE THIRD-PARTY-NOTICES.md UNICODE-LICENSE.txt; do
  install -Dm644 "$toolchain/$notice" "$APPDIR/usr/share/licenses/blood/$notice"
done
for package in qt6-base qt6-wayland qt6-svg sqlite icu double-conversion libb2 md4c; do
  if [[ -d /usr/share/licenses/$package ]]; then
    mkdir -p "$APPDIR/usr/share/licenses"
    cp -RL "/usr/share/licenses/$package" "$APPDIR/usr/share/licenses/"
  fi
done

if command -v dpkg-query >/dev/null; then
  awk '$2 == "=>" && $3 ~ /^\// {print $3}' "$STAGE/dependencies" | sort -u |
    while read -r path; do
      pkg="$(dpkg-query -S "$(realpath "$path")" 2>/dev/null | head -1 | cut -d: -f1 || true)"
      if [[ -n "$pkg" && -f "/usr/share/doc/$pkg/copyright" ]]; then
        install -Dm644 "/usr/share/doc/$pkg/copyright" "$APPDIR/usr/share/doc/$pkg/copyright"
      fi
    done
fi
ARCH="$ARCH" "$TOOL" --appimage-extract-and-run --runtime-file "$RUNTIME" \
    "$APPDIR" "$STAGE/RoadScan.AppImage"
chmod +x "$STAGE/RoadScan.AppImage"
"$ROOT/packaging/smoke-native.sh" "$STAGE/RoadScan.AppImage"
mv -- "$STAGE/RoadScan.AppImage" "$OUTPUT"
(cd "$ROOT/dist" && sha256sum "RoadScan-native-$ARCH.AppImage" > "RoadScan-native-$ARCH.AppImage.sha256")
echo "Created local experimental artifact $OUTPUT (release blocked)"
