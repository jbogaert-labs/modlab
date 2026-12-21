#!/bin/sh
# Bouwt de ReShade-add-on met MinGW-w64 (Linux):  ./build.sh  ->  modlab_gta_menu.addon64
# Vereist: x86_64-w64-mingw32-g++ (Debian/Ubuntu: apt install g++-mingw-w64-x86-64)
set -eu
cd "$(dirname "$0")"
x86_64-w64-mingw32-g++ -std=c++17 -O2 -shared -s \
  -Ishim -Ithird_party/imgui -Ithird_party/reshade \
  -static -static-libgcc -static-libstdc++ \
  -Wall -Wno-unknown-pragmas \
  -o modlab_gta_menu.addon64 modlab_gta_menu.cpp -luser32 -lole32
mkdir -p ../../vendor/gta-menu
cp modlab_gta_menu.addon64 ../../vendor/gta-menu/
sha256sum modlab_gta_menu.addon64
