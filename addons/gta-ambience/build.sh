#!/bin/sh
# Builds the DLL with MinGW-w64 (Linux):  ./build.sh  ->  modlab_gta_ambience.dll (copied to vendor/gta-ambience)
set -eu
cd "$(dirname "$0")"
x86_64-w64-mingw32-g++-posix -std=c++17 -O2 -shared -s -static -static-libgcc -static-libstdc++ -Wall \
  -o modlab_gta_ambience.dll modlab_gta_ambience.cpp -lole32 -luser32
mkdir -p ../../vendor/gta-ambience
cp modlab_gta_ambience.dll ../../vendor/gta-ambience/
sha256sum modlab_gta_ambience.dll
