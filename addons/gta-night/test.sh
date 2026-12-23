#!/bin/sh
# Tests without a game or Windows:  ./test.sh [LibertyCity.exe ViceCity.exe SanAndreas.exe]
set -eu
cd "$(dirname "$0")"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
${CXX:-g++} -std=c++17 -O2 -g -Wall -fsanitize=address,undefined -fno-sanitize=alignment -fno-sanitize-recover=all -o "$T/t" test/core_test.cpp
"$T/t" "$@"
