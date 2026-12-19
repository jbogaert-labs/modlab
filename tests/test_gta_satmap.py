"""Test voor de GTA-satellietkaart: plugins/gta_satmap.py (aan elkaar zetten) en de 'satmap'-regel van het modmenu.

    python tests/test_gta_satmap.py

De opname zelf (camera, screenshots) wordt getest in addons/gta-menu/test.sh."""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plugins import gta_menu as MN  # noqa: E402
from plugins import gta_satmap as S  # noqa: E402

fails = []


def check(cond, name):
    print(("OK   " if cond else "FOUT ") + name)
    if not cond:
        fails.append(name)


# ------------------------------------------------------------------ nep-wereld en tegels zoals de add-on ze maakt
rng = np.random.default_rng(7)
world = np.asarray(Image.fromarray((rng.random((2200, 2600, 3)) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2)))
STEP, OUT, ROWS, COLS = 410, 512, 4, 5   # 410 px per rasterstap: ~20 % overlap


def tiles(drop=(), sea=()):
    out = {}
    for r in range(ROWS):
        for c in range(COLS):
            if (r, c) in drop:
                continue
            if (r, c) in sea:
                out[(r, c)] = Image.new("RGB", (OUT, OUT), (12, 40, 70))
                continue
            y, x = r * STEP + 3, c * STEP + 9
            out[(r, c)] = Image.fromarray(world[y:y + OUT, x:x + OUT])
    return out


a, b = S._gray(world[0:512, 0:512]), S._gray(world[0:512, 410:922])
st = S.pair_shift(a, b, 1)
check(st and st[0] == 410 and st[1] == 0, "buren naast elkaar: stap van 410 px gemeten")
st = S.pair_shift(a, S._gray(world[410:922, 4:516]), 0)
check(st and st[0] == 410 and st[1] == 4, "buren onder elkaar: stap 410 px en 4 px verschuiving dwars")
check(S.pair_shift(a, np.full((512, 512), 30.0), 1) is None, "vlakke tegel (zee) wordt overgeslagen")

img, info = S.stitch(tiles(sea={(1, 1)}), ROWS, COLS, 200, 750, 30)
got = np.asarray(img).astype(int)
ref = world[3:3 + got.shape[0], 9:9 + got.shape[1]].astype(int)
mask = np.ones(got.shape[:2], bool)
m0 = STEP + (OUT - STEP - 4) // 2
mask[m0:m0 + STEP + 4, m0:m0 + STEP + 4] = False   # zeetegel (het middenstuk dat ervan gebruikt wordt)
check(info["measured"] and info["hx"] == STEP and info["vy"] == STEP, "rooster gemeten uit de overlap (ook met een zeetegel)")
check(np.abs(got - ref)[mask].mean() < 0.5, "samengestelde kaart = de wereld (pixel voor pixel)")
check(abs(info["m_per_px"] - 200 / 410) < 1e-6, "meter per pixel uit de stap")

img, info = S.stitch(tiles(drop={(2, 3)}), ROWS, COLS, 200, 750, 30)
check(info["tiles"] == ROWS * COLS - 1 and np.asarray(img)[2 * STEP + 200, 3 * STEP + 200].sum() == 0,
      "ontbrekend vak blijft zwart, de rest staat goed")

flat = {k: Image.new("RGB", (OUT, OUT), (12, 40, 70)) for k in tiles()}
img, info = S.stitch(flat, ROWS, COLS, 200, 750, 30)
check(not info["measured"] and 0 < info["hx"] <= OUT, "niets herkenbaar: overlap geschat uit FOV en hoogte")

img, info = S.stitch(tiles(), ROWS, COLS, 200, 750, 30, max_side=600)
check(max(img.size) == 600 and info["scale"] < 1, "grote kaart wordt verkleind tot de maximale maat")

idx = S.read_index("# x\nfov\t30\ngame\tGTA San Andreas DE\nx0\t-3000.0\nrows\t31\ncols\t31\nstep\t200.0\nfinished\t1\n")
check(idx["rows"] == 31 and idx["x0"] == -3000.0 and idx["game"] == "GTA San Andreas DE" and idx["finished"] == 1,
      "satmap.txt inlezen")

# ------------------------------------------------------------------ instellingen voor het modmenu
s = MN.satmap_settings("sa")
check(s["step"] == 200 and s["fov"] == 30 and s["quality"] == "normal", "SA: stap 200 m, FOV 30")
h = MN.satmap_settings("sa", "high")
check(h["step"] == 140 and abs(h["above"] - 950 * 140 / 200) < 0.01, "hoge kwaliteit: kleinere stap, camera zakt mee")
line = MN.satmap_line(s).split("\t")
check(line[0] == "satmap" and len(line) == 11 and line[5] == "200" and line[6] == "950" and line[10] == "30", "satmap-regel met 10 waarden")
d = MN.build_data("GTA SA", "nl", 0x70, [], [], satmap=s).decode()
check("\nsatmap\t-3000\t-3000\t3000\t3000\t200\t950" in d, "satmap-regel in modlab-gta-menu.txt")
check("satmap" not in MN.build_data("GTA SA", "nl", 0x70, [], []).decode(), "zonder instellingen geen satmap-regel")

print()
print("ALLES OK" if not fails else f"{len(fails)} FOUT(EN)")
sys.exit(1 if fails else 0)
