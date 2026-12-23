#!/bin/sh
# Tests without a game or Windows (needs clang++):  ./test.sh [LibertyCity.exe ViceCity.exe SanAndreas.exe]  (also look for every address in those files)
set -eu
cd "$(dirname "$0")"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
CXX=${CXX:-clang++}
$CXX -std=c++17 -O1 -Wall -o "$T/core" test/core_test.cpp && "$T/core"
$CXX -std=c++17 -O1 -g -fsanitize=address,undefined -fno-sanitize=vptr,function -fno-sanitize-recover=all -w -fms-extensions -fdeclspec -Itest/winstub -I../gta-menu/third_party/imgui -I../gta-menu/third_party/reshade \
  -o "$T/host" test/host.cpp
"$T/host" "$@"
