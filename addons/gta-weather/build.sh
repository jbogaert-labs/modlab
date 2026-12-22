#!/bin/sh
# Builds the ReShade add-on with MinGW-w64 (Linux):  ./build.sh  ->  modlab_gta_weather.addon64 (copied to vendor/gta-weather)
set -eu
cd "$(dirname "$0")"
M=third_party/minhook/src
T=$(mktemp -d)
for f in buffer hook trampoline hde/hde64; do
  x86_64-w64-mingw32-gcc-posix -O2 -c -o "$T/$(basename $f).o" "$M/$f.c"
done
x86_64-w64-mingw32-g++-posix -std=c++17 -O2 -shared -s -static -static-libgcc -static-libstdc++ -Wall -Wno-unknown-pragmas \
  -I../gta-menu/shim -I../gta-menu/third_party/imgui -I../gta-menu/third_party/reshade \
  -o modlab_gta_weather.addon64 modlab_gta_weather.cpp "$T"/*.o -luser32
rm -rf "$T"
mkdir -p ../../vendor/gta-weather
cp modlab_gta_weather.addon64 ../../vendor/gta-weather/
sha256sum modlab_gta_weather.addon64
