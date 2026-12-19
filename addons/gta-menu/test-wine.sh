#!/bin/sh
# Test de add-on onder Wine met een nagebootste ReShade (test/fake_reshade_host.cpp). Vereist: mingw-w64 en wine.
set -eu
cd "$(dirname "$0")"
T=$(mktemp -d)
x86_64-w64-mingw32-g++ -std=c++17 -O1 -Ishim -Ithird_party/imgui -Ithird_party/reshade -static \
  -o "$T/host.exe" test/fake_reshade_host.cpp
cp modlab_gta_menu.addon64 "$T/"
printf 'version\t1.1.0\ngame\tGTA San Andreas\nlang\tnl\ncheat\tHESOYAM\tgezondheid, bepantsering en geld\thealth, armour and money\ncheat\tAIWPRTON\ttank (Rhino)\ttank (Rhino)\ncar\trhino\tRhino\tTank van het leger\tAIWPRTON\t\ncar\tinfernus\tInfernus\tSnelle sportwagen\t\t800-ModLab-Car-ferrari_P.pak\n' > "$T/modlab-gta-menu.txt"
cd "$T"
WINEDEBUG=-all wine host.exe modlab_gta_menu.addon64 "${1:-gezondheid, bepantsering en geld}" 2>/dev/null | tr -d '\r'
rm -rf "$T"
