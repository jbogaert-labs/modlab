"""Eyes and hair of the people in San Andreas DE, drawn again from the pictures in the user's own game.

Eyes: off-white instead of grey, an iris with the size of a real one, a dark ring around it, the shadow of the eyelids and
hardly any shine. The colour of the iris stays. Hair: single hairs along the direction that the picture of the game already
has, in the same colours. Curly hair, bands and skin in the same picture stay as they are, because they have no clear direction.
Used by gta_mods.py; ModLab contains no files of the game.
"""
from __future__ import annotations

import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, map_coordinates

from plugins import gta_people, ue4fx, ue4pkg, ue4tex

PEOPLE = "SanAndreas/Characters/"
OWN = "ModLab/People/"
LUMA = np.array([0.25, 0.6, 0.15])


def smooth(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def picture_of(files):
    uexp, ubulk = files[1], files[2]
    return ue4tex.decode(uexp, ue4tex.parse(uexp, len(ubulk or b"")), ubulk).convert("RGB")


def repainted(files, image):
    """(uasset, uexp, ubulk) of a texture with another picture, in the size of that picture."""
    info = ue4tex.parse(files[1], len(files[2] or b""))
    info["uasset_size"] = len(files[0])
    return ue4tex.rebuild(files[0], files[1], info, image, files[2])


# ------------------------------------------------------------------ eyes
EYE_SIDE = 1024
IRIS_CM = 1.06                  # a real iris is 11 to 12 mm wide; a little more, because the eyes in the game are large
EYE_PARENTS = ("MI_Eyes_SA_Base", "MI_Character_Eyes_Base")
EYE_FOLDERS = (PEOPLE + "Peds/", PEOPLE + "Player/")
EYE_PICTURE = re.compile(r"T_eye_(?!allwhite)\w+_BC|T_BmostEye_BC", re.IGNORECASE)
EYE_LOOK = {"FakeReflMult": 0.05, "Roughness": 0.5, "Specular": 0.5, "Clear Coat": 0.2, "Clear Coat Roughness": 0.1, "RefractionDepthBias": 0.0}
# centimetres on the eyeball for the whole width of the picture, measured on the models that use the material
EYE_CM = {"MI_eyes": 5.5, "MI_Eyes_Denise": 6.0, "MI_Eyes_brownDam2": 6.0, "MI_Eyes_brownDark": 5.5, "MI_Eyes_greenBright": 5.5,
          "MI_Eyes_brownDam1": 4.5, "MI_Eyes_blueBright_Cat": 4.0, "MI_Eyes_brownBright": 4.0, "MI_Eyes_cesar": 4.0,
          "MI_Eyes_kendl": 4.0, "MI_Eyes_dark_madddogg": 3.0}
SOURCE_IRIS = 0.121             # radius of the iris in the pictures of the game, as a part of the width


def linear(s):
    return np.where(s <= 0.04045, s / 12.92, ((s + 0.055) / 1.055) ** 2.4)


def screen(v):
    v = np.clip(v, 0, 1)
    return np.where(v <= 0.0031308, v * 12.92, 1.055 * v ** (1 / 2.4) - 0.055)


def eyelids(x, y):
    """Shadow of an average eyelid, x and y in centimetres from the middle of the eye."""
    curve = 0.16 * np.clip(x / 1.4, 0, 1.4) ** 2
    above, below = np.clip(0.40 - curve - y, 0, 9), np.clip(0.42 - curve + y, 0, 9)
    return (1 - 0.50 * np.exp(-above / 0.09) - 0.30 * np.exp(-above / 0.26)) * (1 - 0.28 * np.exp(-below / 0.07))


def iris(old, d, u, v, radius):
    """The iris of the picture in its new size, with its own colour in a calm brightness, a dark edge and a pupil."""
    at = [((a - 0.5) / radius * SOURCE_IRIS + 0.5) * EYE_SIDE - 0.5 for a in (v, u)]
    out = np.stack([map_coordinates(old[..., k], at, order=1, mode="nearest") for k in range(3)], -1).clip(0, 1)
    ring = (d > 0.45) & (d < 0.85)
    dark = (out @ LUMA)[ring].mean() < 0.045
    soft = np.stack([gaussian_filter(out[..., k], 5) for k in range(3)], -1)
    out = 0.45 * out + 0.55 * soft
    if dark:                    # nearly black in the game: a warm dark brown
        out = 0.5 * out + 0.5 * (out @ LUMA)[..., None] * np.array([1.35, 0.93, 0.70])
    out = out * np.clip((0.017 if dark else 0.048) / max(np.median((out @ LUMA)[ring]), 1e-3), 0.5, 6)
    out = 0.75 * out + 0.25 * (out @ LUMA)[..., None]
    if dark:                    # no light threads around the pupil
        out = out / (1 + (out @ LUMA) / 0.045)[..., None] * np.array([1.25, 0.95, 0.72])
    out = out * (1 + 0.55 * (v - 0.5) / radius * (d < 1))[..., None] * (1 - 0.80 * smooth((d - 0.80) / 0.20))[..., None]
    pupil = (1 - smooth((d - 0.34) / 0.07))[..., None]
    return out * (1 - pupil) + 0.004 * pupil


def eye(image, cm, size=1.10):
    """New picture of an eye. cm: width of the picture on the eyeball."""
    old = linear(np.asarray(image.resize((EYE_SIDE, EYE_SIDE), Image.BICUBIC), float) / 255)
    v, u = (np.mgrid[:EYE_SIDE, :EYE_SIDE] + 0.5) / EYE_SIDE
    radius = IRIS_CM * size / 2 / cm
    d = np.hypot(u - 0.5, v - 0.5) / radius
    x = np.abs(u - 0.5) * cm
    # the white: warm, redder and darker towards the corners, with the veins of the picture very lightly
    grey, side = old @ LUMA, np.clip(x / 1.45, 0, 1.3)
    veins = (np.clip(grey / np.maximum(gaussian_filter(grey, 14), 1e-3) - 1, -0.35, 0.1) * (d * radius > 0.16))[..., None]
    corner = smooth((side - 0.45) / 0.6)[..., None]
    white = np.array([0.40, 0.365, 0.33]) * (1 - 0.75 * corner) + np.array([0.30, 0.175, 0.145]) * 0.75 * corner
    white = white * (1 - 0.10 * smooth((side - 0.2) / 0.8))[..., None] * (1 + veins * np.array([0.15, 0.45, 0.45]))
    white = white * (1 - 0.35 * np.exp(-np.clip(d - 1, 0, 9) / 0.10))[..., None]
    inside = smooth((1.02 - d) / 0.09)[..., None]
    out = (white * (1 - inside) + iris(old, d, u, v, radius) * inside) * eyelids(x, (0.5 - v) * cm)[..., None]
    return Image.fromarray((screen(out) * 255).round().astype(np.uint8))


def eye_files(read) -> dict:
    """{path: files} of the eye materials that people share, and a new picture for each colour and size."""
    out, made = {}, {}
    names = [p for k, p in read.paths.items() if k.startswith(tuple(f.lower() for f in EYE_FOLDERS)) and "/mi_eyes" in k]
    for path in sorted(names):
        try:
            m = gta_people.Material(*read(path))
        except gta_people.PeopleError:
            continue
        old = (m.texture("BaseColor") or "").removeprefix("/Game/")
        name = old.rsplit("/", 1)[-1]
        if m.parent_name not in EYE_PARENTS or not EYE_PICTURE.fullmatch(name):
            continue                            # the base itself, or somebody with special eyes
        cm = EYE_CM.get(path.rsplit("/", 1)[-1], 5.0)
        key = old.replace("Dam2_BC", "Dam1_BC"), cm         # Dam1 and Dam2 only differ in the red of the white
        if key not in made:
            made[key] = new = f"{OWN}T_ModLab_{name[2:-3].replace('Dam2', 'Dam1')}_{round(cm * 10)}_BC"
            files = read(key[0], True)
            package = ue4pkg.Package(*files[:2])
            ue4fx.rename_package(package, next(n for n in package.names if n.lower() == f"/game/{key[0]}".lower()), "/Game/" + new)
            out[new] = repainted((*package.write(), files[2]), eye(picture_of(files), cm, 1.20 if "Bmost" in name else 1.10))
        m.lists[gta_people.SCALAR].clear()      # what was set for the old picture, such as its scale
        out[path] = m.change(EYE_LOOK, {"ColorMult": (1.0, 1.0, 1.0, 1.0)}, {"BaseColor": f"/Game/{made[key]}"}, drop=("Normal",))
    if not out:
        raise ue4pkg.PackageError("ogen niet gevonden")
    return out


# ------------------------------------------------------------------ hair
HAIR = re.compile(r"sanandreas/(characters/|textures/cutscene/).*/?t_[^/]*hair_bc")
SIDE, HALF = 2048, 1024         # the hairs are drawn at SIDE, their direction is worked out at HALF
LEAST = 256                     # smaller pictures are stand-ins for people without hair
STEPS, STEP = 44, 0.55          # half the length of a hair, in pixels of HALF


def direction(light, normal):
    """(x, y, certainty): the direction of the hair in each pixel of HALF, and how clear that direction is, from 0 to 1."""
    tensor = 0
    for g in (light, normal[..., 0], normal[..., 1]):
        y, x = np.gradient(gaussian_filter(g - gaussian_filter(g, 14), 1.2))
        tensor = tensor + np.stack([x * x - y * y, 2 * x * y, x * x + y * y]) / ((x * x + y * y).mean() + 1e-9)
    tensor = np.minimum(tensor, 24)
    total = 0
    for size, weight in ((5, 1.0), (14, 0.6), (40, 0.12)):
        a = np.stack([gaussian_filter(t, size) for t in tensor])
        total = total + weight * a[:2] / (a[2].mean() + 0.3 * a[2] + 1e-9)
    a = np.stack([gaussian_filter(t, 9) for t in tensor])
    clear = smooth((np.hypot(a[0], a[1]) / (a[2] + 1e-9) - 0.25) / 0.25) * smooth((a[2] - 0.05) / 0.2)
    angle = 0.5 * np.arctan2(total[1], total[0]) + np.pi / 2
    return np.cos(angle).astype(np.float32), np.sin(angle).astype(np.float32), gaussian_filter(clear, 6).astype(np.float32)


def comb(vx, vy, coarse, fine):
    """Averages along the hair: of the maps in coarse (HALF, HALF, n) and of fine (SIDE, SIDE)."""
    vx, vy = vx.ravel(), vy.ravel()
    y0, x0 = (a.ravel().astype(np.float32) for a in np.mgrid[:HALF, :HALF])
    rows, columns = np.ogrid[:SIDE, :SIDE]
    flat, one = coarse.reshape(HALF * HALF, -1), fine.ravel()
    out, hairs, total = flat.copy(), fine.copy(), 1.0
    last = HALF - 1
    for sign in (1, -1):
        x, y, px, py = x0.copy(), y0.copy(), vx * sign, vy * sign
        for s in range(STEPS):
            x += px * STEP
            y += py * STEP
            np.clip(x, 0, last, x)
            np.clip(y, 0, last, y)
            at = (y + 0.5).astype(np.int32) * HALF + (x + 0.5).astype(np.int32)
            weight = np.float32(1 - (s + 1) / (STEPS + 1))
            out += weight * flat[at]
            total += weight
            dx, dy = (np.rint(2 * (a - b)).astype(np.int32).reshape(HALF, HALF).repeat(2, 0).repeat(2, 1) for a, b in ((x, x0), (y, y0)))
            hairs += weight * one[((rows + dy) & (SIDE - 1)) * SIDE + ((columns + dx) & (SIDE - 1))]
            nx, ny = vx[at], vy[at]
            turn = np.where(nx * px + ny * py < 0, np.float32(-1), np.float32(1))
            px, py = nx * turn, ny * turn
    return (out / total).reshape(coarse.shape), hairs / np.float32(total)


def larger(a):
    return np.asarray(Image.fromarray(a.astype(np.float32)).resize((SIDE, SIDE), Image.BICUBIC))


def even(a):
    return np.clip((a - a.mean()) / (a.std() + 1e-9), -2.5, 2.5)


def hair(colour, normal, seed=7):
    """(colour, normal map) with single hairs. The colours, the light parts and the folds of the picture stay."""
    random = np.random.default_rng(seed)
    big = np.asarray(colour.convert("RGB").resize((SIDE, SIDE), Image.BICUBIC), np.float32) / 255
    small = big.reshape(HALF, 2, HALF, 2, 3).mean((1, 3))
    n = np.asarray(normal.convert("RGB").resize((HALF, HALF), Image.BICUBIC), np.float32)[..., :2] / 127.5 - 1
    vx, vy, clear = direction(np.log(small.mean(-1) + 0.025), n)
    locks = gaussian_filter(random.standard_normal((HALF, HALF), dtype=np.float32), 1.5)
    single = gaussian_filter(random.standard_normal((SIDE, SIDE), dtype=np.float32), 0.5)
    combed, single = comb(vx, vy, np.dstack([np.log(small + 0.01), locks]).astype(np.float32), single)
    single, locks = even(single), larger(even(combed[..., 3]))
    shade = 0.11 * single + 0.05 * locks - 0.01
    much = larger(clear).clip(0, 1)
    out = np.empty((SIDE, SIDE, 3), np.uint8)
    for k in range(3):
        drawn = np.exp(larger(combed[..., k]) + shade) - 0.01
        out[..., k] = ((big[..., k] * (1 - much) + drawn * much).clip(0, 1) * 255 + 0.5).astype(np.uint8)
    height = gaussian_filter(single, 0.7) * 0.22 + gaussian_filter(locks, 1.0) * 0.28
    drawn = np.stack([np.roll(height, 1, a) - np.roll(height, -1, a) for a in (1, 0)], -1).reshape(HALF, 2, HALF, 2, 2).mean((1, 3)) / 2
    slopes = n / np.sqrt(np.clip(1 - (n ** 2).sum(-1, keepdims=True), 0.05, 1))
    folds = np.stack([0.85 * gaussian_filter(slopes[..., k], 7) + 0.15 * gaussian_filter(slopes[..., k], 1.5) for k in (0, 1)], -1)
    slopes = slopes + (folds + np.clip(drawn, -0.6, 0.6) - slopes) * clear[..., None]
    return Image.fromarray(out), gta_people.normal_map(slopes)


def hair_names(read) -> list:
    """[(colour, normal map)] of everybody with hair of their own."""
    return [(p, read.paths[k[:-2] + "n"]) for k, p in sorted(read.paths.items()) if HAIR.fullmatch(k) and k[:-2] + "n" in read.paths]


def hair_files(read, progress=lambda done, total: None):
    """Yields (path, files) of the hair, person by person: together they are hundreds of megabytes."""
    names, lock = hair_names(read), threading.Lock()

    def one(pair):
        with lock:                      # the pak is one open file
            files = [read(p, True) for p in pair]
        pictures = [picture_of(f) for f in files]
        if pictures[0].width < LEAST:
            return []
        return [(p, repainted(f, im)) for p, f, im in zip(pair, files, hair(*pictures))]

    count = 0
    progress(0, len(names))
    workers = max(1, min(4, (os.cpu_count() or 2) - 1))
    with ThreadPoolExecutor(workers) as pool:
        for start in range(0, len(names), workers):
            batch = names[start:start + workers]
            for found in pool.map(one, batch):
                count += len(found)
                yield from found
            progress(start + len(batch), len(names))
    if not count:
        raise ue4pkg.PackageError("haar niet gevonden")
