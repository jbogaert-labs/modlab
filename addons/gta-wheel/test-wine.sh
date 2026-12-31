#!/bin/sh
# The real program with a made-up wheel and a made-up game. Needs mingw-w64, wine and xvfb:  ./test-wine.sh
# SHOTS=folder keeps pictures of the window (needs imagemagick).
set -eu
cd "$(dirname "$0")"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
F="-std=c++17 -O1 -static -Wno-cast-function-type"
x86_64-w64-mingw32-g++-posix $F -shared -o "$T/dinput8.dll" test/fake_dinput8.cpp -ldxguid
x86_64-w64-mingw32-g++-posix $F -o "$T/drive.exe" test/drive.cpp -lws2_32 -lwinmm
./build.sh "$T/ship" >/dev/null
./build.sh "$T/full" -DFORCE_FEEDBACK=1 -DWHEEL_TEST >/dev/null
SHOTS=${SHOTS:-}
[ -z "$SHOTS" ] || SHOTS=$(realpath "$SHOTS")
cat > "$T/run.sh" <<'R'
cd "$1"
wineboot -i >/dev/null 2>&1 </dev/null
export WINEDLLOVERRIDES="mscoree,mshtml=;dinput8=n"
# to a file, not through a pipe: wine's own services would keep the pipe open
cp ship/modlab-wheel.exe .
wine drive.exe shipped >ship.txt 2>/dev/null </dev/null
cp full/modlab-wheel.exe .
wine drive.exe ${2:+2} >out.txt 2>/dev/null </dev/null &
shown=0
while kill -0 $! 2>/dev/null; do
  sleep .3
  [ -n "$2" ] || continue
  all=$(grep -c '^PICTURE' out.txt || true)
  [ "$all" -gt "$shown" ] || continue
  shown=$all; sleep .7; import -window root "$2/$(grep '^PICTURE' out.txt | tail -1 | tr -d '\r' | cut -d' ' -f2).png"
done
wineserver -k 2>/dev/null || true
cat ship.txt out.txt | tr -d '\r' | grep -v '^PICTURE'
R
env -i HOME="$T" PATH="$PATH" WINEPREFIX="$T/prefix" WINEDEBUG=-all WINEDLLOVERRIDES="mscoree,mshtml=" xvfb-run -a -s "-screen 0 800x760x24" sh "$T/run.sh" "$T" "$SHOTS" | tee "$T/result.txt"
[ "$(grep -c '^all passed$' "$T/result.txt")" = 2 ]
