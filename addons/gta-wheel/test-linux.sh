#!/bin/sh
# The real program for Linux with a made-up wheel and a made-up game, as shipped and with force feedback:  ./test-linux.sh
set -eu
cd "$(dirname "$0")"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
F="-std=c++17 -O1 -g -Wall -Wextra -pthread"
g++ $F -o "$T/drive" test/drive_linux.cpp
for force in 0 1; do
  g++ $F -fsanitize=address,undefined -fno-sanitize-recover=all -DWHEEL_TEST -DFORCE_FEEDBACK=$force -o "$T/wheel$force" modlab_wheel_linux.cpp
  mkdir "$T/$force"; "$T/drive" "$T/wheel$force" $force "$T/$force"
done
