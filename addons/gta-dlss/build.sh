#!/bin/sh
# Builds the ReShade add-on with MinGW-w64 (Linux):  ./build.sh  ->  modlab_gta_dlss.addon64 (copied to vendor/gta-dlss)
set -eu
cd "$(dirname "$0")"
x86_64-w64-mingw32-g++-posix -std=c++17 -O2 -shared -s -static -static-libgcc -static-libstdc++ -Wall -Wno-unknown-pragmas -Wno-attributes -Wno-cast-function-type \
  -Wl,--no-insert-timestamp -I../gta-menu/shim -I../gta-menu/third_party/imgui -I../gta-menu/third_party/reshade \
  -o modlab_gta_dlss.addon64 modlab_gta_dlss.cpp -luser32
mkdir -p ../../vendor/gta-dlss
cp modlab_gta_dlss.addon64 ../../vendor/gta-dlss/
sha256sum modlab_gta_dlss.addon64
