#!/bin/sh
# Tests without a game or Windows:  ./test.sh [folder for pictures of the dial (SVG)]
set -eu
cd "$(dirname "$0")"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
${CXX:-g++} -std=c++17 -O1 -g -Wall -fsanitize=address,undefined -fno-sanitize-recover=all -o "$T/t" test/core_test.cpp
"$T/t" "$@"
node test/script_test.js
