#!/usr/bin/env bash
# Build a self-contained Linux AppImage. Run from any directory.
set -euo pipefail

PROJECT_ROOT="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_ROOT="$PROJECT_ROOT/build/appimage"
APPDIR="$BUILD_ROOT/RoadScan.AppDir"
DIST_DIR="$PROJECT_ROOT/dist"
PYTHON_BIN="${PYTHON_BIN:-python3}"
APPIMAGETOOL_BIN="${APPIMAGETOOL:-appimagetool}"
ARCHITECTURE="${ARCH:-$(uname -m)}"

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "Python executable not found: $PYTHON_BIN" >&2
  exit 1
fi
if ! command -v "$APPIMAGETOOL_BIN" >/dev/null 2>&1; then
  cat >&2 <<'EOF'
appimagetool is required to produce the final .AppImage file.
Install it from the AppImage project or point APPIMAGETOOL to its executable, then rerun.
The build also downloads Python dependencies into an isolated build virtual environment.
EOF
  exit 1
fi

rm -rf "$BUILD_ROOT"
mkdir -p "$APPDIR/usr/bin" "$DIST_DIR"
"$PYTHON_BIN" -m venv "$BUILD_ROOT/venv"
"$BUILD_ROOT/venv/bin/python" -m pip install --upgrade pip
"$BUILD_ROOT/venv/bin/python" -m pip install "$PROJECT_ROOT" pyinstaller
"$BUILD_ROOT/venv/bin/python" -m PyInstaller \
  --noconfirm --clean --windowed --name RoadScan \
  --collect-all PySide6 \
  --distpath "$BUILD_ROOT/pyinstaller-dist" \
  --workpath "$BUILD_ROOT/pyinstaller-work" \
  --specpath "$BUILD_ROOT" \
  "$PROJECT_ROOT/src/roadscan/cli.py"

cp -a "$BUILD_ROOT/pyinstaller-dist/RoadScan/." "$APPDIR/usr/bin/"
install -Dm755 "$PROJECT_ROOT/packaging/AppRun" "$APPDIR/AppRun"
install -Dm644 "$PROJECT_ROOT/packaging/roadscan.desktop" "$APPDIR/roadscan.desktop"
install -Dm644 "$PROJECT_ROOT/packaging/roadscan.svg" "$APPDIR/roadscan.svg"

OUTPUT="$DIST_DIR/RoadScan-${ARCHITECTURE}.AppImage"
ARCH="$ARCHITECTURE" "$APPIMAGETOOL_BIN" --appimage-extract-and-run "$APPDIR" "$OUTPUT"
chmod +x "$OUTPUT"
echo "Created $OUTPUT"

