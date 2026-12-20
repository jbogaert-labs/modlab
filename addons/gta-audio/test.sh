#!/bin/sh
# Logic test (Linux): ./test.sh
set -eu
cd "$(dirname "$0")"
c++ -std=c++17 -O1 -Wall -o /tmp/modlab_gta_audio_test test.cpp && /tmp/modlab_gta_audio_test
