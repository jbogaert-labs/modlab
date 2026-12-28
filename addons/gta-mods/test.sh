#!/bin/sh
# Tests without a game or Windows:  ./test.sh
set -eu
cd "$(dirname "$0")"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
${CXX:-g++} -std=c++17 -O2 -g -Wall -fsanitize=address,undefined -fno-sanitize-recover=all -o "$T/t" test/impact_test.cpp
"$T/t"
${CXX:-g++} -std=c++17 -O2 -Wall -Itest/fake -o "$T/handling" test/handling_test.cpp
"$T/handling" "$T"
"$T/handling" "$T" epic
for t in handling impact shelter fight police wanted cameras prison officer hunters business phone build epic; do node test/${t}_test.js; done
