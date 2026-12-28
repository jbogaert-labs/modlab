"""Eyes and hair of people in San Andreas (plugins/gta_looks.py): what is drawn, what stays, which files. No game files.

    python tests/test_gta_looks.py"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from plugins import gta_looks as L  # noqa: E402
from plugins import gta_people, ue4pkg, ue4tex  # noqa: E402
from scenery_files import texture  # noqa: E402
from test_gta_people import material  # noqa: E402

PEDS = L.PEOPLE + "Peds/"
EYES = "GTA3/Textures/Characters/T_eye_{}_BC"
BASE = PEDS + "MI_Eyes_SA_Base"
BLUE = (60, 120, 170)


def eye_picture(colour, side=256):
    """An eye as in the game: a small iris on pink."""
    y, x = (np.mgrid[:side, :side] + 0.5) / side - 0.5
    d = np.hypot(x, y)[..., None]
    return Image.fromarray(np.where(d < 0.05, 5, np.where(d < 0.121, colour, (220, 170, 160))).astype(np.uint8))


def strands(side=512):
    """(colour, normal map): brown hair that hangs down on the left, and one flat colour without hair on the right."""
    wave = np.interp(np.arange(side), np.arange(0, side, 4), np.random.default_rng(1).uniform(-1, 1, side // 4))
    wave = np.tile(wave * (np.arange(side) < side / 2), (side, 1))
    colour = np.clip(np.array([110, 80, 60]) * (1 + 0.35 * wave[..., None]), 0, 255)
    normal = np.dstack([128 + 50 * np.gradient(wave, axis=1), np.full((side, side), 128.0), np.full((side, side), 255.0)])
    return Image.fromarray(colour.astype(np.uint8)), Image.fromarray(np.clip(normal, 0, 255).astype(np.uint8))


def game_files():
    """{path: files}: two people with the same eyes, one with special eyes, two with hair, one without."""
    blue, white = EYES.format("blue"), EYES.format("allwhite")
    parts = {EYES.format("blueDam1"): texture(EYES.format("blueDam1"), eye_picture(BLUE)), blue: texture(blue, eye_picture(BLUE)),
             white: texture(white, eye_picture((250, 250, 250)))}
    for name, picture in (("MI_Eyes_blue", blue), ("MI_Eyes_blue_Torino", blue), ("MI_Eyes_blueDam2", EYES.format("blueDam2")), ("MI_Eyes_blind", white)):
        parts[PEDS + name] = (*material(PEDS + name, BASE, {"UV Scale": 1.3, "Specular": 1.0}, {"BaseColor": picture, "Normal": blue}), None)
    colour, normal = strands()
    for name, size in (("wfyst", 512), ("bald", 8)):
        for kind, im, fmt in (("BC", colour, "PF_DXT1"), ("N", normal, "PF_BC5")):
            path = f"{PEDS}Textures/T_{name}_hair_{kind}"
            parts[path] = texture(path, im.resize((size, size)), fmt)
    return parts


class Read:
    def __init__(self, parts):
        self.parts, self.paths = {k.lower(): v for k, v in parts.items()}, {k.lower(): k for k in parts}

    def __call__(self, path, texture=False):
        files = self.parts[path.lower()]
        return files if texture else files[:2]


def test_eye():
    im = np.asarray(L.eye(eye_picture(BLUE), 5.0), float)
    side, middle = L.EYE_SIDE, L.EYE_SIDE // 2
    assert im.shape == (side, side, 3) and im[middle, middle].max() < 30, "pupil"
    ring = im[middle, middle + round(side * L.IRIS_CM * 1.1 / 2 / 5 * 0.65)]
    assert ring[2] > ring[1] > ring[0], f"the iris stays blue: {ring}"
    white = im[middle, middle + round(side * 0.6 / 5 * 1.25)]
    assert 90 < white.min() and np.ptp(white) < 30, f"the white is nearly white: {white}"
    dark = np.asarray(L.eye(eye_picture((12, 11, 11)), 5.0), float)[middle, middle + round(side * 0.076)]
    assert dark[0] > dark[2], f"black becomes dark brown: {dark}"
    small = np.asarray(L.eye(eye_picture(BLUE), 3.0), float)
    assert small[middle, middle + round(side * 0.15)].max() < white.min(), "a smaller eyeball shows a larger iris"
    print("OK   eye: pupil, iris in its own colour, white")


def test_hair():
    colour, normal = strands()
    new, relief = L.hair(colour, normal)
    assert new.size == (L.SIDE, L.SIDE) and relief.size == (L.HALF, L.HALF)
    old, now = (np.asarray(im.resize((L.SIDE, L.SIDE), Image.BICUBIC), float) for im in (colour, new))
    left, right = np.s_[200:-200, 150:800], np.s_[200:-200, 1300:1900]
    assert np.abs(old[left].mean((0, 1)) - now[left].mean((0, 1))).max() < 6, "the colour stays"
    assert np.abs(old[right] - now[right]).max() <= 2, "a part without hair stays"
    across, along = (np.abs(np.diff(now[left].mean(-1), axis=a)).mean() for a in (1, 0))
    assert across > 3 * along, f"hairs in the direction of the picture: {across:.2f} across, {along:.2f} along"
    assert across > 1.3 * np.abs(np.diff(old[left].mean(-1), axis=1)).mean(), "finer than it was"
    print("OK   hair: single hairs in the same direction and colour, the rest stays")


def test_files():
    read = Read(game_files())
    out = L.eye_files(read)
    pictures = sorted(p for p in out if "/T_" in p)
    assert pictures == [f"{L.OWN}T_ModLab_eye_blueDam1_50_BC", f"{L.OWN}T_ModLab_eye_blue_50_BC"], pictures
    assert set(out) - set(pictures) == {PEDS + n for n in ("MI_Eyes_blue", "MI_Eyes_blue_Torino", "MI_Eyes_blueDam2")}, "special eyes stay"
    m = gta_people.Material(*out[PEDS + "MI_Eyes_blue"])
    assert m.texture("BaseColor") == f"/Game/{pictures[1]}" and m.texture("Normal") is None and m.parent_name == "MI_Eyes_SA_Base"
    assert abs(m.scalar("Roughness", 0) - 0.5) < 1e-6 and m.scalar("UV Scale", None) is None
    uasset, uexp, ubulk = out[pictures[1]]
    assert f"/Game/{pictures[1]}" in ue4pkg.Package(uasset, uexp).names and ue4tex.parse(uexp, len(ubulk or b""))["width"] == L.EYE_SIDE
    steps = []
    hair = dict(L.hair_files(read, lambda done, total: steps.append((done, total))))
    assert set(hair) == {f"{PEDS}Textures/T_wfyst_hair_{k}" for k in ("BC", "N")}, sorted(hair)
    assert steps[-1] == (2, 2) and ue4tex.parse(hair[f"{PEDS}Textures/T_wfyst_hair_N"][1], len(hair[f"{PEDS}Textures/T_wfyst_hair_N"][2]))["format"] == "PF_BC5"
    for make in (L.eye_files, lambda r: dict(L.hair_files(r))):
        try:
            make(Read({}))
            raise AssertionError("an empty game was accepted")
        except ue4pkg.PackageError:
            pass
    print("OK   files: shared pictures, special eyes and people without hair stay")


if __name__ == "__main__":
    test_eye()
    test_hair()
    test_files()
    print("all passed")
