#!/bin/sh
# Builds ModLab Wheel for Windows (MinGW-w64) and for Linux:  ./build.sh  ->  vendor/gta-wheel/
#   ./build.sh folder [flags]    elsewhere, for the tests
set -eu
cd "$(dirname "$0")"
OUT=${1:-../../vendor/gta-wheel}; [ $# = 0 ] || shift
mkdir -p "$OUT"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
x86_64-w64-mingw32-windres -o "$T/res.o" modlab_wheel.rc
x86_64-w64-mingw32-g++-posix -std=c++17 -O2 -s -static -static-libgcc -static-libstdc++ "$@" -municode -mwindows -Wall -Wextra -Wno-cast-function-type \
  -Wl,--no-insert-timestamp -o "$OUT/modlab-wheel.exe" modlab_wheel.cpp "$T/res.o" -ldinput8 -ldxguid -lcomctl32 -lws2_32 -lole32 -lshell32 -lsetupapi -lgdi32 -luser32
# static, so that it runs on every distribution
${CXX:-g++} -std=c++17 -O2 -s -static -pthread -Wall -Wextra "$@" -o "$OUT/modlab-wheel" modlab_wheel_linux.cpp
(cd "$OUT" && sha256sum modlab-wheel.exe modlab-wheel)
