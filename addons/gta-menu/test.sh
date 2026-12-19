#!/bin/sh
# Test het F2-modmenu (C++, zonder Windows: test/logic_test.cpp met test/winstub) en het CLEO Redux-brugscript
# (test/bridge_test.js met node). Vereist: clang++ en node.
set -eu
cd "$(dirname "$0")"
T=$(mktemp -d)
${CXX:-clang++} -std=c++17 -O1 -w -fms-extensions -fdeclspec -Itest/winstub -Ithird_party/imgui -Ithird_party/reshade \
  -o "$T/logic_test" test/logic_test.cpp
(cd "$T" && ./logic_test)
rm -rf "$T"
node test/bridge_test.js | tail -1
