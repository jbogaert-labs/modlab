#!/bin/sh
# The flash photo with a made-up ReShade. Needs mingw-w64 and wine:  ./build.sh && ./test-wine.sh
set -eu
cd "$(dirname "$0")"
M=../gta-menu
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
x86_64-w64-mingw32-g++-posix -std=c++17 -O1 -static -w -I$M/shim -I$M/third_party/imgui -I$M/third_party/reshade -o "$T/host.exe" test/flash_host.cpp
cp modlab_gta_flash.addon64 "$T/"
cd "$T"
run() { env -i HOME="$T" PATH="$PATH" WINEPREFIX="$T/prefix" WINEDEBUG=-all WINEDLLOVERRIDES="mscoree,mshtml=" "$@"; }
run wine host.exe modlab_gta_flash.addon64 2>/dev/null | tr -d '\r' | tee out.txt
run wineserver -k 2>/dev/null || true
grep -q '^all passed$' out.txt
