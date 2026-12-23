#!/bin/sh
# Builds the ReShade add-on with MinGW-w64 (Linux):  ./build.sh  ->  modlab_gta_light.addon64 (copied to vendor/gta-light)
set -eu
cd "$(dirname "$0")"
x86_64-w64-mingw32-g++-posix -std=c++17 -O2 -shared -s -static -static-libgcc -static-libstdc++ -Wall -Wno-unknown-pragmas -Wno-attributes -Wno-cast-function-type \
  -I../gta-menu/shim -I../gta-menu/third_party/imgui -I../gta-menu/third_party/reshade \
  -o modlab_gta_light.addon64 modlab_gta_light.cpp -luser32
mkdir -p ../../vendor/gta-light
cp modlab_gta_light.addon64 ../../vendor/gta-light/
sha256sum modlab_gta_light.addon64
