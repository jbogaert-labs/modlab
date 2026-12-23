"""Subplugin GTA Trilogy: people with real skin and cloth for San Andreas DE.

Almost everybody in the game uses a stripped material: light does not enter the skin, the skin hardly shines and there are no
pores. The game still has one complete skin material, but only uses it for the upper body of CJ. Installing reads the
materials of the user's own game, puts the skin of CJ and of the people in the street on that complete material, makes
clothes less shiny and gives the skin and clothes of CJ pores and a weave. Everything goes into one pak of its own in ~mods:
removing the pak brings the original people back. ModLab contains no files of the game.
"""
from __future__ import annotations

import re
import struct
import threading
from contextlib import closing

import numpy as np
from fastapi import HTTPException
from PIL import Image

from plugins import fh6_gamefiles as G
from plugins import gta_ownmap
from plugins import gta_trilogy as T
from plugins import oodle
from plugins import ue4de
from plugins import ue4pak
from plugins import ue4pkg
from plugins import ue4tex

ID = "gta_people"
NAME = "GTA People"
SCRIPT = ""
OPS = []

PAK_NAME = "965-ModLab-People_P.pak"
TRIAL = "965-ModLab-People-Test_P.pak"          # first version, made by hand: replaced on install
CONTENT = "Gameface/Content/"
PEOPLE = "sanandreas/characters/"
PLAYER = "SanAndreas/Textures/player/"
SKIN_PARENT = "/Game/SanAndreas/Characters/Player/MI_Character_TripleBlend_CJ_Base"
SKIN_MASK = f"/Game/{PLAYER}T_ModLab_Skin_M"    # red = skin everywhere
PORES = "/Game/SanAndreas/Textures/Detail/T_Detail_Skin_R"
MATERIAL = "MaterialInstanceConstant"

SCALAR, VECTOR, TEXTURE = "ScalarParameterValues", "VectorParameterValues", "TextureParameterValues"
SIZES = {SCALAR: 4, VECTOR: 16, TEXTURE: 4}     # bytes of a value
HEAD, TAIL = 13, 16                             # name, association and index before the value; guid after it
ARRAY = 53                                      # bytes between the start of the list and its first element

# values the game uses for the upper body of CJ
BODY = {"Mat1Blend": 1.0, "Mat2Blend": 0.0, "Mat3Blend": 0.0, "FresnelExponent": 3.0, "FresnelRoughness": 1.0,
        "FresnelRoughnessExponent": 4.2, "GlobalRoughness": 0.37, "SkinRoughnessMult": 0.81, "NormalIntensity": 1.0}
CJ_SHINE = {"Specular": 0.45, "Roughness": 1.65, "Red Roughness Detail Power": 0.3}
CJ_EDGE = {"FresnelByChannel": (0.5, 0.03, 0.03, 0.4), "FresnelColor": (0.3, 0.2548, 0.23219, 1.0)}
EDGE = {"FresnelByChannel": (0.16, 0.0, 0.0, 0.2), "FresnelColor": (0.73791, 0.62672, 0.57112, 1.0)}
UNUSED = ("PackedTexture", "NormalDetailRed", "Normal Detail Blue", "Normal Detail Green", "Roughness", "Specular", "Metallic")
FACE_MASKS = ("T_player_face_M", "T_cornrows_cornrows_M")
CJ_SKIN = ("MI_player_feet", "MI_player_legs")

# relief: {material: (kind, pixels per centimetre or per stitch, strength)}
CLOTH = {"MI_vest": ("knit", 4, 0.8), "MI_jeansdenim": ("denim", 6, 0.8)} | {
    name: ("knit", 5, 0.5) for name in ("MI_bbjersey", "MI_boxshort", "MI_chongerblue", "MI_legspantsgrey", "MI_shirtablue",
                                        "MI_shortsgang", "MI_sportjackLong", "MI_suit1blk", "MI_suit1tryellow", "MI_wcoatblue")}


class PeopleError(Exception):
    pass


# ------------------------------------------------------------------ relief and shine
def noise(side, low, high, seed):
    """Noise with waves of `low` to `high` pixels that repeats at the edges; strength 1."""
    spectrum = np.fft.rfft2(np.random.default_rng(seed).standard_normal((side, side), dtype=np.float32))
    f = np.hypot(np.fft.fftfreq(side)[:, None], np.fft.rfftfreq(side)[None])
    out = np.fft.irfft2(spectrum * np.exp(-(f * low * 0.7) ** 4) * (1 - np.exp(-(f * high) ** 4)), (side, side))
    return (out / out.std()).astype(np.float32)


def slope(height, strength):
    s = np.stack([np.roll(height, 1, 1) - np.roll(height, -1, 1), np.roll(height, 1, 0) - np.roll(height, -1, 0)], -1)
    return s / np.sqrt((s ** 2).mean() * 2) * strength


def slopes_of(normal, side):
    """Slopes in a normal map of the game (DirectX: green points down)."""
    v = np.asarray(normal.convert("RGB").resize((side, side), Image.BICUBIC), np.float32)[..., :2] / 127.5 - 1
    v[np.abs(v) < 0.01] = 0
    return v / np.sqrt(np.clip(1 - (v ** 2).sum(-1, keepdims=True), 0.05, 1))


def normal_map(slopes):
    v = slopes / np.sqrt(1 + (slopes ** 2).sum(-1, keepdims=True))
    return Image.fromarray(np.dstack([np.clip((v + 1) * 127.5 + 0.5, 0, 255), np.full(slopes.shape[:2], 255.0)]).astype(np.uint8))


def smaller(a, side):
    return np.asarray(Image.fromarray(a).resize((side, side), Image.BOX))


def skin_maps(normal, packed, per_cm):
    """(normal map, packed texture or None) with pores, fine lines and a soft unevenness. per_cm: pixels at a width of 2048."""
    side = max(normal.width, 1024)
    mm = per_cm * side / 20480
    pores = -np.clip(noise(side, max(2.5, 0.55 * mm), max(5, 1.3 * mm), 1), 0.3, 2.2)        # pits, no bumps
    lines = noise(side, max(3, 1.2 * mm), 3.2 * mm, 2)
    waves = noise(side, 4 * mm, 9 * mm, 3)
    out = normal_map(slopes_of(normal, side) * 1.25 + slope(pores, 0.11) + slope(lines, 0.06) + slope(waves, 0.035))
    if packed is None:
        return out, None
    p = np.asarray(packed.convert("RGB"), np.float32) / 255
    shine = 1 + 0.07 * smaller(waves, packed.width) + 0.05 * smaller(lines, packed.width)
    p[..., 1] = np.clip(p[..., 1] * shine, 0.1, 1)
    return out, Image.fromarray((p * 255 + 0.5).astype(np.uint8))


def cloth_map(normal, kind, stitch, strength):
    """Normal map with the folds of the game a little deeper and a weave on top."""
    side = max(normal.width, 1024)
    y, x = np.mgrid[:side, :side].astype(np.float32) * (2 * np.pi * max(8, round(side / stitch)) / side)
    if kind == "denim":
        weave = np.sin(x + y) + 0.35 * np.sin(x)
    else:
        weave = 0.8 * np.sin(x) + 0.8 * np.sin(y + 1.3 * np.sin(x))
    fuzz = noise(side, 2.5, 7, 4)
    return normal_map(slopes_of(normal, side) * 1.3 + (slope(weave, 0.13) + slope(fuzz, 0.07)) * strength)


# ------------------------------------------------------------------ materials
class Material:
    """The parameters of a cooked material instance."""

    def __init__(self, uasset, uexp):
        self.package = p = ue4pkg.Package(uasset, uexp)
        found = [e for e in p.exports if e["class"] < 0 and self.import_name(e["class"]) == MATERIAL]
        if len(found) != 1:
            raise PeopleError("geen materiaal")
        self.export = found[0]
        d = self.export["data"]
        self.tags = ue4de._tags(d, 0, len(d), p.names)[0]
        self.lists = {k: {} for k in SIZES}
        self.parent = 0
        for name, _typ, _extra, _tag, start, end in self.tags:
            if name in SIZES:
                size, count = HEAD + SIZES[name] + TAIL, struct.unpack_from("<i", d, start)[0]
                if end - start - ARRAY != count * size:
                    raise PeopleError(f"onbekende indeling van {name}")
                for i in range(count):
                    at = start + ARRAY + size * i
                    self.lists[name][p.text(struct.unpack_from("<ii", d, at))] = d[at:at + size]
            elif name == "Parent":
                self.parent = struct.unpack_from("<i", d, start)[0]

    def import_name(self, index):
        return self.package.text(self.package.imports[-index - 1][5:7])

    def path(self, index):
        """/Game/... of an import, None for nothing."""
        if index >= 0:
            return None
        outer = self.package.imports[-index - 1][4]
        return self.import_name(outer) if outer < 0 else None

    @property
    def parent_name(self):
        return (self.path(self.parent) or "").rsplit("/", 1)[-1]

    def scalar(self, name, default):
        raw = self.lists[SCALAR].get(name)
        return struct.unpack_from("<f", raw, HEAD)[0] if raw else default

    def texture(self, name):
        raw = self.lists[TEXTURE].get(name)
        return self.path(struct.unpack_from("<i", raw, HEAD)[0]) if raw else None

    def change(self, scalars=None, vectors=None, textures=None, parent=None, drop=()):
        """(uasset, uexp) with other values; `drop` names textures that are left out."""
        p = self.package
        for name in drop:
            self.lists[TEXTURE].pop(name, None)
        refs = {k: p.import_asset(v, "Texture2D") for k, v in (textures or {}).items()}
        for kind, values, fmt in ((SCALAR, scalars, "<f"), (VECTOR, vectors, "<4f"), (TEXTURE, refs, "<i")):
            for name, value in (values or {}).items():
                old = self.lists[kind].get(name)
                data = struct.pack(fmt, *value) if kind == VECTOR else struct.pack(fmt, value)
                head = old[8:HEAD] if old else b"\x02" + struct.pack("<i", -1)
                self.lists[kind][name] = self.name(name) + head + data + (old[-TAIL:] if old else bytes(TAIL))
        if parent:
            if self.parent >= 0 or not self.path(self.parent):
                raise PeopleError("materiaal zonder ouder")
            asset = p.imports[-self.parent - 1]
            asset[5:7] = p.name(parent.rsplit("/", 1)[-1])
            p.imports[-asset[4] - 1][5:7] = p.name(parent)
        self.export["data"] = self.rebuilt(list(refs.values()))
        loads_first = self.export["deps"][1]
        loads_first += [r for r in dict.fromkeys(refs.values()) if r not in loads_first]
        return p.write()

    def name(self, text):
        return struct.pack("<ii", *self.package.name(text))

    def rebuilt(self, added):
        """The properties with the lists of now, in the order that the game uses."""
        d, out, done = self.export["data"], bytearray(), set()

        def flush(until=None):
            for kind in SIZES:
                if kind == until:
                    return
                if kind not in done and self.lists[kind]:
                    out.extend(self.array(kind))
                done.add(kind)

        for name, _typ, _extra, tag, start, end in self.tags:
            if name in SIZES:
                flush(name)
                out += self.array(name)
                done.add(name)
            elif name == "CachedReferencedTextures":
                flush()
                count = struct.unpack_from("<i", d, start)[0]
                have = struct.unpack_from(f"<{count}i", d, start + 4)
                new = [r for r in dict.fromkeys(added) if r not in have]
                value = struct.pack(f"<{1 + count + len(new)}i", count + len(new), *have, *new)
                out += d[tag:tag + 16] + struct.pack("<i", len(value)) + d[tag + 20:start] + value
            else:
                if SCALAR in done:
                    flush()
                out += d[tag:end]
        flush()
        return bytes(out) + d[self.tags[-1][5]:]

    def array(self, kind):
        body = b"".join(self.lists[kind].values())
        struct_name = self.name("StructProperty")
        value = (struct.pack("<i", len(self.lists[kind])) + self.name(kind) + struct_name + struct.pack("<ii", len(body), 0)
                 + self.name(kind[:-1]) + bytes(17) + body)
        return self.name(kind) + self.name("ArrayProperty") + struct.pack("<ii", len(value), 0) + struct_name + b"\0" + value


# ------------------------------------------------------------------ recipe
class Recipe:
    """Reads the base pak and collects the new files in `files`; `count` tells how many of each kind."""

    def __init__(self, pak):
        self.pak, self.files = pak, {}
        self.paths = {k: e.path for k, e in pak.entries.items()}
        self.count = {"skin": 0, "clothes": 0, "cj": 0}
        self.made = set()

    def read(self, path):
        """(uasset, uexp, ubulk or None) of /Game/<path> or <path>."""
        base = (CONTENT + path.removeprefix("/Game/")).lower()
        if base + ".uasset" not in self.paths or base + ".uexp" not in self.paths:
            raise PeopleError(f"{path.rsplit('/', 1)[-1]} ontbreekt")
        return tuple(self.pak.read(self.paths[base + x]) if base + x in self.paths else None
                     for x in (".uasset", ".uexp", ".ubulk"))

    def put(self, path, parts):
        base = CONTENT + path.removeprefix("/Game/")
        real = self.paths.get(base.lower() + ".uasset", base + ".uasset")[:-7]
        self.files.update({f"{real}.{x}": d for x, d in zip(("uasset", "uexp", "ubulk"), parts) if d is not None})

    def image(self, path):
        _uasset, uexp, ubulk = self.read(path)
        return ue4tex.decode(uexp, ue4tex.parse(uexp, len(ubulk) if ubulk else None), ubulk)

    def replace(self, path, image):
        uasset, uexp, ubulk = self.read(path)
        self.put(path, ue4tex.rebuild(uasset, uexp, ue4tex.parse(uexp, len(ubulk) if ubulk else None), image, ubulk))
        self.made.add(path.lower())

    def new_texture(self, path, template, image):
        """A texture the game does not have, with the header of `template`."""
        uasset, uexp, ubulk = self.read(template)
        p = ue4pkg.Package(uasset, uexp)
        own = next((n for n in p.names if n.lower() == template.lower()), None)
        if own is None:
            raise PeopleError(f"onverwachte opslag van {template.rsplit('/', 1)[-1]}")
        gta_ownmap.replace_name(p, own, path)
        gta_ownmap.replace_name(p, own.rsplit("/", 1)[-1], path.rsplit("/", 1)[-1])
        uasset, uexp = p.write()
        info = ue4tex.parse(uexp, len(ubulk) if ubulk else None)
        info["uasset_size"] = len(uasset)
        self.put(path, ue4tex.rebuild(uasset, uexp, info, image, ubulk))

    def packed(self, material, name):
        """Packed texture (shine in green, reflection in blue) for a material of CJ that has them apart."""
        if material.texture("Roughness").endswith("/T_player_face_R"):      # the game has this one packed too
            return f"/Game/{PLAYER}T_player_face_P"
        shine = self.image(material.texture("Roughness")).convert("L")
        gloss = material.texture("Specular")
        gloss = self.image(gloss).convert("L").resize(shine.size) if gloss else Image.new("L", shine.size, 80)
        path = f"/Game/{PLAYER}T_ModLab_{name[3:]}_P"
        self.new_texture(path, f"/Game/{PLAYER}T_player_face_P", Image.merge("RGB", (Image.new("L", shine.size, 255), shine, gloss)))
        return path

    def cj(self, path, m, name):
        """CJ: head, legs and feet on the complete skin material."""
        packed = m.texture("PackedTexture") or self.packed(m, name)
        textures = {"Packed": packed, "Roughness Detail Red": PORES}
        if not m.texture("Detail Mask"):
            textures["Detail Mask"] = SKIN_MASK
        self.put(path, m.change(BODY | CJ_SHINE, CJ_EDGE, textures, SKIN_PARENT, UNUSED))
        self.count["cj"] += 1

    def material(self, path):
        name = path.rsplit("/", 1)[-1]
        uasset, uexp, _ubulk = self.read(path)
        m = Material(uasset, uexp)
        parent = m.parent_name
        mask = (m.texture("Detail Mask") or "").rsplit("/", 1)[-1]
        if parent == "MI_Character_White_SkinOnly_P_Base" and all(map(m.texture, ("BaseColor", "Normal", "PackedTexture"))):
            shine = {"Metallic": 0.0, "Specular": 0.9, "Roughness": min(max(m.scalar("Roughness", 1.35), 1.2), 1.6),
                     "Red Roughness Detail Power": 0.3}
            textures = {"Packed": m.texture("PackedTexture"), "Detail Mask": SKIN_MASK, "Roughness Detail Red": PORES}
            self.put(path, m.change(BODY | shine, EDGE, textures, SKIN_PARENT, UNUSED))
            self.count["skin"] += 1
        elif parent in ("MI_Character_Detail_CJ_P_Base", "MI_Character_Detail_CJ_Base") and (mask in FACE_MASKS or name in CJ_SKIN):
            if m.texture("PackedTexture") or m.texture("Roughness"):
                self.cj(path, m, name)
        elif name == "MI_player_torso":
            self.put(path, m.change(CJ_SHINE))
            self.count["cj"] += 1
        elif parent == "MI_Character_Clothes_P_Base" and "clothes" in name.lower():
            rough = m.scalar("Roughness", 0.9)
            if rough >= 0.6 and m.scalar("Specular", 0.5) >= 0.3:           # not what is meant to shine
                self.put(path, m.change({"Roughness": min(rough * 1.17, 1.5), "Specular": 0.4}))
                self.count["clothes"] += 1
        elif name in CLOTH:
            self.weave(m.texture("Normal"), *CLOTH[name])

    def weave(self, normal, *how):
        if normal and normal.startswith(f"/Game/{PLAYER}") and normal.lower() not in self.made:
            self.replace(normal, cloth_map(self.image(normal), *how))

    def run(self):
        self.read(SKIN_PARENT)
        self.read(PORES)
        self.new_texture(SKIN_MASK, f"/Game/{PLAYER}T_player_torso_torso_M", Image.new("RGB", (256, 256), (255, 0, 0)))
        found = re.compile(re.escape((CONTENT + PEOPLE).lower()) + r".*/mi_[^/]*\.uasset")
        for key in sorted(k for k in self.paths if found.fullmatch(k)):
            self.material(self.paths[key][len(CONTENT):-7])
        for normal, packed, per_cm in (("T_player_face1_N", "T_player_face_P", 100), ("T_player_face_N", None, 100),
                                       ("T_player_torso_N", "T_player_torso_P", 45)):
            maps = skin_maps(self.image(PLAYER + normal), self.image(PLAYER + packed) if packed else None, per_cm)
            for path, image in zip((normal, packed), maps):
                if image:
                    self.replace(PLAYER + path, image)
        if not all(self.count.values()):
            raise PeopleError("materialen van de personages niet gevonden")
        return self


def build(pak):
    """({path: bytes}, {kind: number}) from the base pak of the game."""
    recipe = Recipe(pak).run()
    return recipe.files, recipe.count


# ------------------------------------------------------------------ plugin
def register(app, C):
    lock = threading.Lock()

    def api():
        if not getattr(C, "gta", None):
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        return C.gta

    def wrap(fn):
        try:
            return fn()
        except HTTPException:
            raise
        except (PeopleError, ue4pak.PakError, ue4pkg.PackageError, ue4de.DEError, ue4tex.TexError, struct.error, KeyError,
                IndexError) as e:
            raise HTTPException(409, f"de personages van deze gameversie passen niet bij ModLab: {str(e)[:200]}") from None
        except Exception as e:  # noqa: BLE001 - share or pak out of reach: readable message
            from plugins.fh6_cars import fs_error
            raise fs_error(e) from None

    def installed(f, mods):
        """The paks of this page in ~mods: the pak itself and the first trial."""
        return [p for p in (f.find(G.join(mods, n)) for n in (PAK_NAME, TRIAL)) if p] if mods else []

    @app.get("/api/gta/people/sa")
    def info():
        def go():
            f = api().fs()
            game = api().game("sa", f)
            return {"game": game["name"], "pak": PAK_NAME, "installed": bool(installed(f, game["mods"]))}
        return wrap(go)

    @app.post("/api/gta/people/sa/install")
    def install(body: dict):
        """Make the pak and put it in the game, or take it out with remove. dry_run is on by default. A backup is made
        first."""
        remove = bool(body.get("remove"))

        def go():
            a = api()
            f = a.fs()
            game = a.game("sa", f)
            root = a.root(f)
            mods = game["mods"] or G.join(game["path"], T.MODS)
            old = installed(f, mods)
            if remove and not old:
                raise HTTPException(404, "deze personages staan niet in de game")
            plan = {"game": game["name"], "pak": PAK_NAME, "remove": remove, "running": a.running(f, game)}
            if body.get("dry_run", True):
                return {"dry_run": True, **plan}
            a.refuse_if_running(f, game)
            with lock:
                if not remove:
                    if not game["base_pak"]:
                        raise HTTPException(404, "basis-pak niet gevonden")
                    oodle.available()
                    with closing(f.open(game["base_pak"])) as h:
                        files, plan["count"] = build(ue4pak.Pak(h, f.size(game["base_pak"])))
                    blob = ue4pak.write_pak(files)
                a.refuse_if_running(f, game)
                target = G.join(mods, PAK_NAME)
                paths = dict.fromkeys(p[len(root):].lstrip("/") for p in (target, *old))
                man = a.backup(list(paths), f"{game['name']}: people")
                if not remove:
                    target = f.find(target) or target
                    with G.open_write(f, target) as out:
                        out.write(blob)
                    if f.size(target) != len(blob):
                        raise HTTPException(502, f"controle mislukt na het schrijven (terugzetten: back-up {man['id']})")
                for path in old:
                    if remove or not path.lower().endswith(PAK_NAME.lower()):
                        f.remove(path)
            return {"dry_run": False, **plan, "backup": man["id"]}
        return wrap(go)
