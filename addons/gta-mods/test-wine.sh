#!/bin/sh
# The flash photo and the phone with a made-up ReShade. Needs mingw-w64, wine and python3 with Pillow:  ./build.sh && ./test-wine.sh
# SHOTS=folder keeps pictures of the screen of the phone.
set -eu
cd "$(dirname "$0")"
M=../gta-menu
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
for n in flash phone; do
  x86_64-w64-mingw32-g++-posix -std=c++17 -O1 -static -w -I$M/shim -I$M/third_party/imgui -I$M/third_party/reshade -o "$T/$n.exe" test/${n}_host.cpp
  cp modlab_gta_$n.addon64 "$T/"
done
mkdir "$T/CLEO" "$T/shots"
python3 -c 'import sys; from PIL import Image; im = Image.open(sys.argv[1]).convert("RGBA"); open(sys.argv[2], "wb").write(b"".join(v.to_bytes(4, "little") for v in im.size) + im.tobytes())' ../../assets/gta-mods/phone.png "$T/CLEO/modlab-gta-phone.rgba"
KEEP=${SHOTS:-}
[ -z "$KEEP" ] || KEEP=$(realpath "$KEEP")
cd "$T"
run() { env -i HOME="$T" PATH="$PATH" WINEPREFIX="$T/prefix" WINEDEBUG=-all WINEDLLOVERRIDES="mscoree,mshtml=" "$@"; }
for n in flash phone; do
  run wine $n.exe modlab_gta_$n.addon64 shots 2>/dev/null | tr -d '\r' | tee out.txt
  grep -q '^all passed$' out.txt
done
run wineserver -k 2>/dev/null || true
[ -z "$KEEP" ] || cp shots/*.bin "$KEEP/"
