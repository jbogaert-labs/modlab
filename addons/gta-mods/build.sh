#!/bin/sh
# Builds the DLLs with MinGW-w64 (Linux):  ./build.sh  ->  vendor/gta-mods/
set -eu
cd "$(dirname "$0")"
mkdir -p ../../vendor/gta-mods
for n in handling impact shelter; do
  L=; [ $n != handling ] || L=-lws2_32            # the steering wheel comes in over the network
  x86_64-w64-mingw32-g++-posix -std=c++17 -O2 -shared -s -static -static-libgcc -static-libstdc++ -Wall -Wno-cast-function-type \
    -o modlab_gta_$n.dll $n/modlab_gta_$n.cpp $L
  cp modlab_gta_$n.dll ../../vendor/gta-mods/
  sha256sum modlab_gta_$n.dll
done
# the photo of the speed cameras and the phone are ReShade add-ons
M=../gta-menu
for n in flash phone; do
  x86_64-w64-mingw32-g++-posix -std=c++17 -O2 -shared -s -static -static-libgcc -static-libstdc++ -Wall -Wno-unknown-pragmas -Wno-attributes -Wno-cast-function-type \
    -Wl,--no-insert-timestamp -I$M/shim -I$M/third_party/imgui -I$M/third_party/reshade -o modlab_gta_$n.addon64 $n/modlab_gta_$n.cpp -luser32 -lwinmm
  cp modlab_gta_$n.addon64 ../../vendor/gta-mods/
  sha256sum modlab_gta_$n.addon64
done
