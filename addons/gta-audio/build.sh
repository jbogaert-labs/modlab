#!/bin/sh
# Builds the DLL with MinGW-w64 (Linux):  ./build.sh  ->  modlab_gta_audio.dll (copied to vendor/gta-audio)
set -eu
cd "$(dirname "$0")"
x86_64-w64-mingw32-g++ -std=c++17 -O2 -shared -s -static -static-libgcc -static-libstdc++ -Wall \
  -o modlab_gta_audio.dll modlab_gta_audio.cpp
mkdir -p ../../vendor/gta-audio
cp modlab_gta_audio.dll ../../vendor/gta-audio/
sha256sum modlab_gta_audio.dll
