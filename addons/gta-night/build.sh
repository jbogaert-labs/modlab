#!/bin/sh
# Builds the ReShade add-on with MinGW-w64 (Linux):  ./build.sh  ->  modlab_gta_night.addon64 (copied to vendor/gta-night)
set -eu
cd "$(dirname "$0")"
M=../gta-weather/third_party/minhook/src
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
for f in buffer hook trampoline hde/hde64; do
  x86_64-w64-mingw32-gcc-posix -O2 -c -o "$T/$(basename $f).o" "$M/$f.c"
done
x86_64-w64-mingw32-g++-posix -std=c++17 -O2 -shared -s -static -static-libgcc -static-libstdc++ -Wall -Wno-unknown-pragmas -Wno-attributes -Wno-cast-function-type \
  -I../gta-menu/shim -I../gta-menu/third_party/imgui -I../gta-menu/third_party/reshade \
  -o modlab_gta_night.addon64 modlab_gta_night.cpp "$T"/*.o -luser32
mkdir -p ../../vendor/gta-night
cp modlab_gta_night.addon64 ../../vendor/gta-night/
sha256sum modlab_gta_night.addon64
