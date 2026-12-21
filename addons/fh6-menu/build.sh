#!/bin/sh
# Bouwt de ReShade-add-on met MinGW-w64 (Linux):  ./build.sh  ->  modlab_fh6_menu.addon64
# Vereist: x86_64-w64-mingw32-g++ (Debian/Ubuntu: apt install g++-mingw-w64-x86-64). In CI: .github/workflows/addons.yml
# Gebruikt dezelfde ReShade- en ImGui-headers als het GTA-menu (../gta-menu/third_party).
set -eu
cd "$(dirname "$0")"
x86_64-w64-mingw32-g++ -std=c++17 -O2 -shared -s \
  -I../gta-menu/shim -I../gta-menu/third_party/imgui -I../gta-menu/third_party/reshade \
  -static -static-libgcc -static-libstdc++ \
  -Wall -Wno-unknown-pragmas \
  -o modlab_fh6_menu.addon64 modlab_fh6_menu.cpp -luser32 -lwinhttp -lws2_32 -lole32
mkdir -p ../../vendor/fh6-menu
cp modlab_fh6_menu.addon64 ../../vendor/fh6-menu/
sha256sum modlab_fh6_menu.addon64
