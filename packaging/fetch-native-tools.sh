#!/usr/bin/env bash
# Pin release asset IDs as well as their SHA-256. Never follow the moving
# "continuous" tag to an unreviewed executable if the asset has expired.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
dir="${1:?provide a new tools directory}"
mkdir -m 700 -- "$dir"
cd "$dir"
fetch_asset() {
    curl --proto '=https' --proto-redir '=https' --max-time 120 -fsSL --retry 2 \
        -H 'Accept: application/octet-stream' \
        "https://api.github.com/repos/AppImage/$1/releases/assets/$2" -o "$3"
}
fetch_asset appimagetool 715388534 appimagetool
fetch_asset type2-runtime 657374641 runtime
sha256sum -c "$here/appimage-inputs.sha256"
chmod 700 appimagetool
