#!/bin/sh
# Finding the axes, the forces and who drives, without Windows:  ./test.sh
set -eu
cd "$(dirname "$0")"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
${CXX:-g++} -std=c++17 -O1 -g -Wall -Wextra -fsanitize=address,undefined -fno-sanitize-recover=all -o "$T/t" test/core_test.cpp
"$T/t"
