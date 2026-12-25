"""Rain, thunder and surroundings for the GTA Trilogy (addons/gta-ambience): signals per place and hour, mixer, script and DLL. No game needed.

    python tests/test_gta_ambience.py"""
import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADDON = ROOT / "addons" / "gta-ambience"


def test_core():
    cxx = shutil.which("g++") or shutil.which("clang++")
    if not cxx:
        print("SKIP mixer: no C++ compiler")
        return
    with tempfile.TemporaryDirectory() as t:
        exe, sky, classic, ogg = (Path(t) / n for n in ("core_test", "sky_test", "classic_test", "noise.ogg"))
        for out in (exe, sky, classic):
            subprocess.run([cxx, "-std=c++17", "-O1", "-Wall", "-Wextra", "-fsanitize=address,undefined", "-fno-sanitize=alignment",
                            "-fno-sanitize-recover=all", "-o", out, ADDON / "test" / f"{out.name}.cpp"], check=True)
        subprocess.run([sky], check=True)
        subprocess.run([classic], check=True)
        args = []
        if shutil.which("ffmpeg"):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anoisesrc=d=3:r=48000:a=.2:seed=1", "-ac", "2",
                            "-c:a", "libvorbis", ogg], check=True)
            args = [ogg]
        else:
            print("SKIP Ogg reader: no ffmpeg")
        subprocess.run([exe, *args], check=True)


def test_script():
    node = shutil.which("node")
    if not node:
        print("SKIP script: no node")
        return
    subprocess.run([node, ADDON / "test" / "script_test.js"], check=True)


def test_dll():
    dll = ROOT / "vendor" / "gta-ambience" / "modlab_gta_ambience.dll"
    want = {ln.split()[-1].lstrip("*./"): ln.split()[0] for ln in (ROOT / "vendor" / "SHA256SUMS").read_text().splitlines() if ln.strip()}
    assert want.get("gta-ambience/modlab_gta_ambience.dll") == hashlib.sha256(dll.read_bytes()).hexdigest(), "vendor/SHA256SUMS does not hold this DLL"
    print("OK   DLL matches vendor/SHA256SUMS")


if __name__ == "__main__":
    test_core()
    test_script()
    test_dll()
