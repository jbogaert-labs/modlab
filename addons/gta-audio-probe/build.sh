#!/bin/sh
# Builds the read-only audio probe with MinGW-w64 (Linux):  ./build.sh  ->  modlab_audio_probe.dll
set -eu
cd "$(dirname "$0")"
x86_64-w64-mingw32-g++ -std=c++17 -O2 -shared -s -static -static-libgcc -static-libstdc++ -Wall \
  -o modlab_audio_probe.dll modlab_audio_probe.cpp
sha256sum modlab_audio_probe.dll
