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

img, info = S.stitch(tiles(sea={(1, 1)}), ROWS, COLS, 200, 750, 30, color=False)
got = np.asarray(img).astype(int)
ref = world[3:3 + got.shape[0], 9:9 + got.shape[1]].astype(int)
mask = np.ones(got.shape[:2], bool)
m0 = STEP + (OUT - STEP - 4) // 2
mask[m0:m0 + STEP + 4, m0:m0 + STEP + 4] = False   # zeetegel (het middenstuk dat ervan gebruikt wordt)
check(info["measured"] and info["hx"] == STEP and info["vy"] == STEP, "rooster gemeten uit de overlap (ook met een zeetegel)")
check(np.abs(got - ref)[mask].mean() < 0.5, "samengestelde kaart = de wereld (pixel voor pixel)")
check(abs(info["m_per_px"] - 200 / 410) < 1e-6, "meter per pixel uit de stap")

img, info = S.stitch(tiles(drop={(2, 3)}), ROWS, COLS, 200, 750, 30, color=False)
check(info["tiles"] == ROWS * COLS - 1 and np.asarray(img)[2 * STEP + 200, 3 * STEP + 200].sum() == 0,
      "ontbrekend vak blijft zwart, de rest staat goed")

flat = {k: Image.new("RGB", (OUT, OUT), (12, 40, 70)) for k in tiles()}
img, info = S.stitch(flat, ROWS, COLS, 200, 750, 30)
check(not info["measured"] and 0 < info["hx"] <= OUT, "niets herkenbaar: overlap geschat uit FOV en hoogte")

img, info = S.stitch(tiles(), ROWS, COLS, 200, 750, 30, max_side=600)
check(max(img.size) == 600 and info["scale"] < 1, "grote kaart wordt verkleind tot de maximale maat")

# helderheidspatroon van het scherm (midden lichter, zoals water recht onder de camera) wordt weggewerkt
yy, xx = np.mgrid[0:OUT, 0:OUT]
vign = (1.25 - 0.5 * (((xx - OUT / 2) ** 2 + (yy - OUT / 2) ** 2) / (OUT / 2) ** 2)).clip(0.6, 1.25)[..., None]
sea = {(r, c): Image.fromarray(np.clip(np.full((OUT, OUT, 3), (20, 90, 110), np.float32) * vign, 0, 255).astype(np.uint8))
       for r in range(ROWS) for c in range(COLS)}
flat = S.flat_field(sea)
fixed = np.asarray(S.apply_flat(sea[(0, 0)], flat), np.float32)
raw = np.asarray(sea[(0, 0)], np.float32)
check(flat is not None and raw[..., 2].std() > 15 and fixed[..., 2].std() < 3,
      "helderheidspatroon van het scherm weggewerkt (geen ruitjes in de zee)")
hazy = Image.fromarray((np.asarray(Image.fromarray(world[:600, :600])) * 0.4 + np.array([60, 110, 110])).astype(np.uint8))
out = np.asarray(S.auto_color(hazy)).astype(float)
inp = np.asarray(hazy).astype(float)
check(out.std() > inp.std() * 1.2 and abs(out[..., 0].mean() - out[..., 1].mean()) < abs(inp[..., 0].mean() - inp[..., 1].mean()) * 0.7,
      "kleuren automatisch: meer contrast, minder blauwgroene zweem")
img, info = S.stitch(tiles(), ROWS, COLS, 200, 750, 30)
check(info["color"] and info["flat"] and info["measured"], "standaard met kleurcorrectie, rooster nog steeds gemeten")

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

# ------------------------------------------------------------------ opname op een kaart-texture leggen
# kaart = getekende versie van de nep-wereld (randen gelijk, kleuren anders); opname = groter stuk, andere schaal
yy, xx = np.mgrid[0:1600, 0:1600]
road = ((np.abs(np.sin(xx / 37.0) + np.cos(yy / 53.0)) < 0.08) | (((xx - 800) ** 2 + (yy - 700) ** 2) // 900 % 20 == 0))
terrain = world[200:1800, 300:1900].mean(2)
mapimg = np.stack([terrain * 0.4 + 120, terrain * 0.3 + 100, terrain * 0.2 + 60], 2)
mapimg[road] = (240, 230, 200)
carrier = Image.fromarray(mapimg.astype(np.uint8))
sat_full = np.stack([255 - terrain, terrain * 0.8, terrain * 0.5], 2)
sat_full[road] = (60, 60, 60)
big = np.pad(sat_full, ((100, 60), (80, 120), (0, 0)), mode="constant", constant_values=30)   # opname reikt verder
sat = Image.fromarray(big.astype(np.uint8)).resize((1240, 1260))   # andere schaal en een beetje andere verhouding
ref = carrier.resize((1024, 1024))
f = S.align(sat, ref)
k = 1024 / 1600
check(f["ok"] and abs(f["x"] + 80 * k) < 6 and abs(f["y"] + 100 * k) < 6
      and abs(f["w"] - 1800 * k) < 8 and abs(f["h"] - 1760 * k) < 8,
      f"opname gevonden op de kaart ({ {x: round(v, 1) for x, v in f.items() if isinstance(v, float)} })")
check(abs(S.fit_cover(f, ref.size) - 1.0) < 1e-6, "opname dekt de hele texture")
out = S.place(sat, ref, f)
o = np.asarray(out.convert("RGB")).astype(int)
want = np.asarray(Image.fromarray(sat_full.astype(np.uint8)).resize((1024, 1024))).astype(int)
check(out.size == ref.size and np.abs(o[50:-50, 50:-50] - want[50:-50, 50:-50]).mean() < 12,
      f"opname ligt op de juiste plek ({np.abs(o[50:-50, 50:-50] - want[50:-50, 50:-50]).mean():.1f})")
part = {**f, "x": 512.0}
o2 = np.asarray(S.place(sat, ref, part).convert("RGB")).astype(int)
check(np.abs(o2[:, :400] - np.asarray(ref).astype(int)[:, :400]).mean() < 1, "waar de opname niet komt, blijft de drager")
noise = Image.fromarray((rng.random((600, 600, 3)) * 255).astype(np.uint8))
other = Image.fromarray(np.asarray(Image.fromarray((rng.random((700, 700, 3)) * 255).astype(np.uint8))
                                    .filter(ImageFilter.GaussianBlur(3))))
check(not S.align(noise, ref)["ok"] and not S.align(other, ref)["ok"], "ruis of een ander stuk wereld past niet")

print()
print("ALLES OK" if not fails else f"{len(fails)} FOUT(EN)")
sys.exit(1 if fails else 0)
