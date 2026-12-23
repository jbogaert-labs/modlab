#!/bin/sh
# Tests without a game or Windows:  ./test.sh [SanAndreas.exe ViceCity.exe LibertyCity.exe]
set -eu
cd "$(dirname "$0")"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
${CXX:-g++} -std=c++17 -O2 -g -Wall -Wno-missing-field-initializers -Wno-format-security -fsanitize=address,undefined -fno-sanitize=alignment -fno-sanitize-recover=all -o "$T/t" test/cvars_test.cpp
"$T/t" "$@"
