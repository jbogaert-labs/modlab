#!/bin/sh
# Test de zoeker, pointerscan, opslaan/laden en teleport op Linux, zonder Windows of game: de Windows-geheugen-API is
# nagebootst met echte buffers (test/logic_test.cpp, test/winstub). Vereist: clang++ (kent __declspec/__uuidof).
set -eu
cd "$(dirname "$0")"
CXX=${CXX:-clang++}
T=$(mktemp -d)
FLAGS="-std=c++17 -O1 -w -fms-extensions -fdeclspec -Itest/winstub -I../gta-menu/third_party/imgui -I../gta-menu/third_party/reshade"
$CXX $FLAGS -o "$T/logic_test" test/logic_test.cpp
(cd "$T" && ./logic_test)
rm -rf "$T"
