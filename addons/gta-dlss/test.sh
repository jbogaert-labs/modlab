#!/bin/sh
# Tests without the game:  ./test.sh [SanAndreas.exe]
# With the game file it also checks the code of the game, and runs the built add-on under Wine if that is there.
set -eu
cd "$(dirname "$0")"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
${CXX:-g++} -std=c++17 -O2 -g -Wall -fsanitize=address,undefined -fno-sanitize-recover=all -o "$T/t" test/core_test.cpp
"$T/t" "$@"
[ $# -gt 0 ] && command -v wine >/dev/null && [ -f modlab_gta_dlss.addon64 ] || exit 0

x86_64-w64-mingw32-g++-posix -std=c++17 -O1 -static -Wall -Wno-unknown-pragmas -Wno-attributes -Wno-cast-function-type \
  -I../gta-menu/shim -I../gta-menu/third_party/imgui -I../gta-menu/third_party/reshade -o "$T/host.exe" test/host.cpp
export WINEPREFIX="$T/prefix" WINEDEBUG=-all WINEDLLOVERRIDES="mscoree,mshtml="
cp modlab_gta_dlss.addon64 "$T/"
cp "$1" "$T/SanAndreas.exe"
cd "$T"
run() { wine host.exe modlab_gta_dlss.addon64 SanAndreas.exe "$@" 2>/dev/null | tr -d '\r' > out; cat out; grep -qx OK out; }
printf '[dlss]\r\ndutch=1\r\n' > modlab-dlss.ini
run
cat modlab-dlss.log
grep -q 'mode=1' modlab-dlss.ini
[ ! -e modlab-dlss.busy ]
echo '-- the next start keeps the log and the mode'
printf '[dlss]\r\ndutch=0\r\nmode=0\r\n' > modlab-dlss.ini
run
[ -s modlab-dlss.log.1 ]
echo '-- after a crash'
: > modlab-dlss.busy
run skipped
[ ! -e modlab-dlss.busy ]
echo '-- other code in the game'
run other
cat modlab-dlss.log
wineserver -k 2>/dev/null || true
