#!/usr/bin/env bash
# Keep test automation out of the distributed executable.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT
cp "$root"/native/{*.blood,*.cpp,*.h,io.c,Makefile} "$work"
cd "$work"
cc -Wall -Wextra -Werror io.c "$root/tests/native_can.c" -o check-can
./check-can
cat "$root/tests/native_ui.cpp" >>qt.cpp
make -j2
HOME="$work" QT_QPA_PLATFORM=offscreen timeout 30 ./roadscan gui --demo
test -s dashboard.png
if [[ -n "${SCREENSHOT:-}" ]]; then cp dashboard.png "$SCREENSHOT"; fi
python3 "$root/tests/native_clear.py"
