#!/bin/sh
# Builds the DLL with MinGW-w64 (Linux):  ./build.sh  ->  modlab_gta_engine.dll (copied to vendor/gta-engine)
set -eu
cd "$(dirname "$0")"
x86_64-w64-mingw32-g++-posix -std=c++17 -O2 -shared -s -static -static-libgcc -static-libstdc++ -Wall \
  -o modlab_gta_engine.dll modlab_gta_engine.cpp -lole32 -luser32
mkdir -p ../../vendor/gta-engine
cp modlab_gta_engine.dll ../../vendor/gta-engine/
sha256sum modlab_gta_engine.dll
