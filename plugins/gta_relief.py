"""GTA Trilogy sub-plugin: relief and shine for the roads and walls of the three games (page ui/gta-relief.html).

Many surfaces of the game have no normal map, or one that is almost flat, so light slides over them. ModLab reads the colour
textures of the streets and buildings from the game's own paks, makes a normal map (_N) and a roughness map (_P) for each
(plugins/gta_relief_maps.py, no AI) and puts them in one pak of its own in ~mods. Relief that the game already has is kept,
and a map is never written smaller than the one of the game. Materials without a slot for these maps get it (Normal and
PackedTexture in the material instance). The rules that choose the textures are here; the repository holds no pictures.

  make     look through the materials (plan.json), then make the maps, one texture at a time (work/). It can be stopped and
           goes on where it was. Another strength makes the maps again.
  install  build the pak, make a backup, copy the pak to ~mods. Refused while the game runs.

Each game has its own work files, pak and settings (GAMES); one job runs at a time. Colour textures are never changed, so this works next to the HD packs. Signs, windows, doors, plants, water, vehicles and
people are left out.
"""
from __future__ import annotations

import collections
import io
import json
import math
import re
import shutil
import struct
import threading
import time
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import Response

from plugins import fh6_gamefiles as G
from plugins import gta_ownmap as O
from plugins import gta_relief_maps as M
from plugins import gta_trilogy as T
from plugins import ue4de, ue4pak, ue4pkg
from plugins import ue4tex as X
from plugins.gta_hdtex import HD_PAK_RE, _LocalFile
from plugins.inputs import number

ID = "gta_relief"
NAME = "GTA Reliëf en glans"
SCRIPT = ""
OPS = []

PAK = "964-ModLab-Relief_P.pak"
OLD_PAKS = ("964-ModLab-Relief-Test_P.pak",)      # an earlier trial with the same textures; installing takes it away
RECIPE = 1                                        # another number makes every map again
MAX_FILE = 256 << 20
MAX_SIDE = 2048                                   # the game shows textures of the world at 2048 at most
SAVE_EVERY = 20
NEED_PER_TEXTURE = 5 << 20                        # server disk per texture still to make: work files and pak
PARAM = {"N": "Normal", "P": "PackedTexture"}

SKIP = re.compile(r"grass|lawn|sign|win(?!e)|window|door|dr\d*$|husdr|decal|fence|railing|vent|knob|mailbox|light|glass|water"
                  r"|poster|graf|logo|menu|neon|bill|flag|curtain|leaf|leaves|tree|bush|plant|palm|hedge|_CT$|Colou?rCheck"
                  r"|keyboard|white|^black|wire|rope|net\d*$|mesh", re.I)
FOLDER = re.compile(r"/Textures/(gta3|gta_int)/(Tilables|Tileables|Buildings|Misc|StoreFront)/|/Environment/"
                    r"|/Textures/(Tilables|Buildings)/|/(ViceCity|GTA3)/Textures/(Tileables|Misc)/")
NAMES = [(k, re.compile(r)) for k, r in (
    ("concrete", r"^woodwarewall1$"),
    ("marking", r"crossing|stopline|parking\d|markings"),
    ("pavement", r"pave|sidewalk|kerb|curb|paving"),
    ("road", r"road|asphalt|tarmac|hiway|freew|junction|carpark|(^|_)tar_"),
    ("brick", r"brick|block|newall|rockwall|stone|cobble|cinder"),
    ("plaster", r"wall|hus|stucco|plaster|gable|peeling|adobe"),
    ("concrete", r"conc|cement|stormdrain|macbrij|bridge|dam"),
    ("wood", r"wood|shingle|roof|plank|board|tile"),
    ("metal", r"metal|alum|corr|steel|iron|rust|sheet"),
    ("ground", r"dirt|mud|gravel|sand|rock|cliff|des_|desert"))]
# Vice City and GTA III name some surfaces in another way; tried after NAMES
MORE_NAMES = [(k, re.compile(r)) for k, r in (
    ("pavement", r"slab|patio|walkway|^path_|gr(ou)?nd\d"),
    ("road", r"runway|helipad"),
    ("brick", r"brck|rubble"),
    ("wood", r"jettyfloor|timber|^deck\d"),
    ("metal", r"corigat|clad(ding)?$|copperox|bumpplat|diamond"))]
MORE_SKIP = re.compile(r"^(CJ|n|gun|cl|lw|mob|prop)_|record|concert|gunboard|cardb|carton|surfboard|LOD|locker|bedsheet|dirtyframe"
                       r"|stonetwn|blood|^tarmac_128H$", re.I)      # tarmac_128H is a picture of water
OTHER_PARENT = re.compile("Window|Masked|Glass|Emissive|Vehicle|Foliage|Grass|Character|Decal|Particle|Water|Radar|UI|MapProxy"
                          "|Impostor|2sided")
OTHER_FOLDER = re.compile(r"/(characters|vehicles|weapons|cutscene|ui|radar|foliage|int|interiors)/")

SA, VC, III = ("/Game/SanAndreas/Textures/gta3/Tilables/T_", "/Game/ViceCity/Textures/Tilables/T_",
               "/Game/GTA3/Textures/Tileables/T_")
# materials: folder of the game's own materials; preview: road and wall, metres per repeat; work: folder in the data folder;
# donor: example for the layout of a new _N or _P (without one, a texture of the game that has both)
GAMES = {
    "sa": {"materials": "sanandreas", "work": "relief", "donor": SA + "brickred2",
           "preview": ((SA + "craproad6_LAe", 5.0), (SA + "newall10_seamless", 3.0))},
    "vc": {"materials": "vicecity", "work": "relief_vc", "donor": None,
           "preview": ((VC + "new_road", 5.0), (VC + "newall10_seamless128", 3.0))},
    "gta3": {"materials": "gta3", "work": "relief_gta3", "donor": None,
             "preview": ((III + "Road_1line256HV", 5.0), (III + "newall10_seamless128", 3.0))}}


class ReliefError(Exception):
    pass


BAD_FILE = (ReliefError, X.TexError, ue4pak.PakError, ue4pkg.PackageError, O.OwnMapError, struct.error, IndexError, KeyError,
            ValueError)


def kind_of(path: str):
    """What a colour texture shows (a key of gta_relief_maps.KINDS), by its name; None = leave it alone."""
    name = path.rsplit("/", 1)[-1].removeprefix("T_").removesuffix("_BC")
    other = path.startswith(("/Game/ViceCity/", "/Game/GTA3/"))
    if not FOLDER.search(path) or name.lower() != "woodwarewall1" and SKIP.search(name) or other and MORE_SKIP.search(name):
        return None
    return next((k for k, r in (*NAMES, *(MORE_NAMES if other else ())) if r.search(name.lower())),
                "facade" if "/Buildings/" in path and not re.search("/Buildings/(Doors|Windows)/", path) else None)


# ---------------------------------------------------------------------------------------------- packages
def imported(p, index: int):
    """/Game path of an import (index as in the package, below 0), or None."""
    outer = p.imports[-index - 1][4] if index < 0 else 0
    return p.text(p.imports[-outer - 1][5:7]) if outer < 0 else None


def imports_of(p, cls: str) -> list:
    return [x for i, m in enumerate(p.imports) if p.text(m[2:4]) == cls and (x := imported(p, -i - 1))]


def class_of(p, export) -> str:
    return p.text(p.imports[-export["class"] - 1][5:7]) if export["class"] < 0 else ""


def texture_params(p, export):
    """({parameter: package index}, property tags) of a material instance."""
    d, out = export["data"], {}
    tags, _ = ue4de._tags(d, 0, len(d), p.names)
    for name, _t, _x, _tag, s, end in tags:
        if name == "TextureParameterValues":
            count = struct.unpack_from("<i", d, s)[0]
            if end - (s + 53) != count * 33:
                raise ReliefError("unknown layout of TextureParameterValues")
            for i in range(count):
                at = s + 53 + 33 * i
                out[ue4de._name(d, at, p.names)] = struct.unpack_from("<i", d, at + 13)[0]
    return out, tags


def add_textures(uasset: bytes, uexp: bytes, which: int, new: dict):
    """Give the material instance in export `which` extra texture parameters: {parameter: /Game path}."""
    p = ue4pkg.Package(uasset, uexp)
    e = p.exports[which]
    d = e["data"]
    have, tags = texture_params(p, e)
    if set(new) & set(have):
        raise ReliefError("the material has this parameter already")
    refs = {k: p.import_asset(v, "Texture2D") for k, v in new.items()}

    def name(s):
        return struct.pack("<ii", *p.name(s))

    added = b"".join(name(k) + b"\x02" + struct.pack("<ii", -1, r) + bytes(16) for k, r in refs.items())
    out, seen = bytearray(), False
    for prop, _t, inner, tag, s, end in tags:
        body = d[tag:end]
        if prop == "TextureParameterValues":
            values = d[s + 53:end] + added
            array = (struct.pack("<i", len(have) + len(new)) + name("TextureParameterValues") + name("StructProperty")
                     + struct.pack("<ii", len(values), 0) + name("TextureParameterValue") + bytes(16) + b"\0" + values)
            body = (name("TextureParameterValues") + name("ArrayProperty") + struct.pack("<ii", len(array), 0)
                    + name("StructProperty") + b"\0" + array)
            seen = True
        elif prop == "CachedReferencedTextures":
            if inner != "ObjectProperty":
                raise ReliefError("unknown layout of CachedReferencedTextures")
            count = struct.unpack_from("<i", d, s)[0]
            value = struct.pack("<i", count + len(refs)) + d[s + 4:end] + struct.pack(f"<{len(refs)}i", *refs.values())
            body = d[tag:tag + 16] + struct.pack("<i", len(value)) + d[tag + 20:s] + value
        out += body
    if not seen:
        raise ReliefError("material without texture parameters")
    e["data"] = bytes(out) + d[tags[-1][5]:]
    for r in refs.values():
        if r not in e["deps"][1]:
            e["deps"][1].append(r)
    result = p.write()
    q = ue4pkg.Package(*result)
    got, _ = texture_params(q, q.exports[which])
    if {k: imported(q, v) for k, v in got.items() if k in new} != new or len(got) != len(have) + len(new):
        raise ReliefError("the new material does not read back correctly")
    return result


def new_texture(donor: dict, donor_path: str, path: str, img):
    """A texture that the game does not have, as a renamed copy of the donor with another picture."""
    p = ue4pkg.Package(donor["uasset"], donor["uexp"])
    O.replace_name(p, donor_path, path)
    O.replace_name(p, donor_path.rsplit("/", 1)[-1], path.rsplit("/", 1)[-1])
    ua, ux = p.write()
    if path not in p.names:
        raise ReliefError("the example texture has another layout")
    info = X.parse(ux, len(donor["ubulk"]) if donor["ubulk"] else None)
    info["uasset_size"] = len(ua)
    return X.rebuild(ua, ux, info, img, donor["ubulk"])


def donors(paks, names) -> dict:
    """{"N": (files, path), "P": ...}: the first of these textures (paths without _BC) with a usable map of that kind."""
    out = {}
    for s, formats in (("N", {"PF_BC5"}), ("P", {"PF_DXT1", "PF_BC7"})):
        for name in names:
            path = f"{name}_{s}"
            fl = paks.files(path)
            try:
                if fl and info_of(fl)["format"] in formats and path in ue4pkg.Package(fl["uasset"], fl["uexp"]).names:
                    out[s] = fl, path
                    break
            except BAD_FILE:
                continue
    return out


def info_of(fl: dict):
    return X.parse(fl["uexp"], len(fl["ubulk"]) if fl["ubulk"] else None)


def picture(fl: dict):
    return X.decode(fl["uexp"], info_of(fl), fl["ubulk"])


def power2(n: float) -> int:
    return min(MAX_SIDE, 1 << max(2, round(math.log2(max(1, n)))))


def map_sizes(colour, normal, packed) -> dict:
    """{"N": (width, height), "P": ...}: 1024 wide for a texture of 512 or more and else 512, half of that for P, and in no
    direction smaller than the map that the game has. Narrow strips stay narrow."""
    w, h = colour.size
    wide = min(1024 if max(w, h) >= 512 else 512, MAX_SIDE * w / h)
    out = {}
    for s, old, part in (("N", normal, 1), ("P", packed, 2)):
        was = old.size if old else (1, 1)
        out[s] = max(power2(wide / part), power2(was[0])), max(power2(wide * h / w / part), power2(was[1]))
    return out


def resized(img, size, normal=False):
    """The picture at another size; a normal map gets its length back."""
    import numpy as np
    from PIL import Image
    if img.size == size:
        return img
    smaller = size[0] <= img.size[0] and size[1] <= img.size[1]
    img = img.resize(size, Image.BOX if smaller else Image.BICUBIC)
    if normal:
        v = np.asarray(img, np.float32) / 127.5 - 1
        v /= np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-3)
        img = Image.fromarray(np.clip((v + 1) * 127.5 + .5, 0, 255).astype(np.uint8))
    return img


def maps_for(colour, normal, packed, kind, relief, shine):
    """{"N": picture, "P": picture} at the sizes to write; without N when the relief of the game is good already."""
    from PIL import Image
    if normal is not None and normal.size[0] <= 16:      # an empty placeholder
        normal = None
    sizes = map_sizes(colour, normal, packed)
    w, h = colour.size
    work = max(max(x, y * w / h) for x, y in sizes.values())     # both maps fit in it, in the shape of the colour texture
    work = max(4, round(work * min(1, MAX_SIDE / max(work, work * h / w))))
    n, p = M.make(colour, normal, packed, kind, work, relief, shine)
    out = {"P": resized(Image.fromarray(p), sizes["P"])}
    if normal is None or not M.has_good_relief(normal):
        out["N"] = resized(Image.fromarray(n), sizes["N"], normal=True)
    return out


class Paks:
    """The base paks of the game, or the other mods in ~mods; a later pak wins."""

    def __init__(self, f, folder, skip=lambda name: False):
        self.handles, self.paks = [], []
        ents = sorted((e for e in (f.listdir(folder) if folder else []) if not e.is_dir and e.name.lower().endswith(".pak")
                       and not skip(e.name)), key=lambda e: e.name.lower())
        self.signature = [[e.name, e.size] for e in ents]
        try:
            for e in ents:
                h = f.open(G.join(folder, e.name))
                self.handles.append(h)
                try:
                    self.paks.append(ue4pak.Pak(h, e.size))
                except ue4pak.PakError:
                    continue
        except BaseException:
            self.close()
            raise
        self.entries = {k: (p, e) for p in self.paks for k, e in p.entries.items()}

    def files(self, path: str):
        """{"uasset", "uexp", "ubulk" (None when absent), "path": in the pak, without extension} of a /Game path, or None."""
        base, out = "gameface/content/" + path[6:].lower(), {"path": None}
        for ext in ("uasset", "uexp", "ubulk"):
            hit = self.entries.get(f"{base}.{ext}")
            out[ext] = hit[0].read(hit[1].path, limit=MAX_FILE) if hit else None
            if hit:
                out["path"] = hit[1].path.rsplit(".", 1)[0]
        return out if out["uasset"] and out["uexp"] else None

    def close(self):
        for h in self.handles:
            h.close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def material_plan(paks: Paks, path: str):
    """([colour textures to work on], None or [export, colour texture, [parameters to add]]) of one material."""
    x = paks.files(path)
    p = ue4pkg.Package(x["uasset"], x["uexp"])
    colours = [t for t in imports_of(p, "Texture2D") if t.endswith("_BC")]
    parents = [q.rsplit("/", 1)[-1] for q in imports_of(p, "MaterialInstanceConstant")]
    if not colours or any(OTHER_PARENT.search(q) for q in parents):
        return [], None
    ours = [t for t in colours if kind_of(t)]
    which = [i for i, e in enumerate(p.exports) if class_of(p, e) == "MaterialInstanceConstant"]
    if len(which) != 1 or len(set(colours)) != 1 or not ours:
        return ours, None
    have, _ = texture_params(p, p.exports[which[0]])
    add = []
    if have.get("BaseColor"):
        if "Normal" not in have:
            add.append("Normal")
        if ("PackedTexture" not in have and any("_P_" in q for q in parents)
                and not {"Roughness", "Metallic", "Specular"} & set(have)):
            add.append("PackedTexture")
    return ours, ([which[0], ours[0], add] if add else None)


# ---------------------------------------------------------------------------------------------- app
def register(app, C):
    job, lock = {"running": False}, threading.Lock()        # shared: one game at a time
    for key in GAMES:
        register_game(app, C, key, job, lock)


def register_game(app, C, game_key, job, lock):
    cfg, api = GAMES[game_key], f"/api/gta/relief/{game_key}"
    root = C.DATA / "gta" / cfg["work"]
    material = re.compile(rf"gameface/content/({cfg['materials']}|common)/.*/mi_[^/]*\.uasset")
    memory = {}         # "made": index of what is ready; "sources": the game's textures for the preview

    def trilogy():
        a = getattr(C, "gta", None)
        if not a:
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        return a

    def load(name, default):
        try:
            return json.loads((root / name).read_text())
        except (OSError, ValueError):
            return default

    def save(name, obj):
        root.mkdir(parents=True, exist_ok=True)
        tmp = root / (name + ".part")
        tmp.write_text(json.dumps(obj))
        tmp.replace(root / name)

    def made() -> dict:
        """{colour texture: {"with": [recipe, relief, shine], "files": [["N", path in the pak], ...]}}"""
        if "made" not in memory:
            memory["made"] = load("made.json", {})
        return memory["made"]

    def key(bc: str) -> str:
        return bc[6:-3].replace("/", "__")

    def base_paks(f, g):
        folder = f.find(G.join(g["path"], T.PAKS))
        paks = Paks(f, folder)
        if not paks.paks:
            paks.close()
            raise HTTPException(404, "basis-pak niet gevonden")
        return paks

    def settings(body: dict) -> list:
        out = []
        for k in ("relief", "shine"):
            v = round(number(body.get(k, 1), k), 2)
            if not 0 <= v <= 2:
                raise HTTPException(400, f"ongeldige waarde voor {k}: tussen 0 en 2")
            out.append(v)
        return out

    def start(kind, fn):
        with lock:
            if job["running"]:
                raise HTTPException(409, "er loopt al een taak voor reliëf en glans")
            job.clear()
            job.update(running=True, game=game_key, kind=kind, step=kind, done=0, total=0, errors=0, error=None, stopped=False,
                       started=time.time())

        def run():
            try:
                fn()
            except HTTPException as e:
                job["error"] = str(e.detail)
            except Exception as e:      # noqa: BLE001 - shown on the page, the server goes on
                job["error"] = f"{type(e).__name__}: {str(e)[:200]}"
            finally:
                job["finished"] = time.time()
                job["running"] = False
        threading.Thread(target=run, daemon=True).start()
        return dict(job)

    def wrong(path, e):
        job["errors"] += 1
        job["last_error"] = f"{path.rsplit('/', 1)[-1]}: {str(e)[:120]}"

    # ------------------------------------------------------------------ make
    def plan(paks):
        """Which textures and materials; kept until the paks of the game change."""
        have = load("plan.json", {})
        if have.get("recipe") == RECIPE and have.get("paks") == paks.signature:
            return have
        job["step"] = "plan"
        todo = sorted((k for k in paks.entries if material.fullmatch(k) and not OTHER_FOLDER.search(k)),
                      key=lambda k: paks.entries[k][1].offset)
        job["total"], colours, materials = len(todo), {}, {}
        for k in todo:
            if job["stopped"]:
                return None
            path = "/Game/" + paks.entries[k][1].path[len("Gameface/Content/"):-len(".uasset")]
            try:
                ours, extra = material_plan(paks, path)
                colours.update((t, kind_of(t)) for t in ours)
                if extra:
                    materials[path] = extra
            except BAD_FILE as e:
                wrong(path, e)
            job["done"] += 1
        out = {"recipe": RECIPE, "paks": paks.signature, "textures": colours, "materials": materials}
        save("plan.json", out)
        return out

    def make_one(paks, donor, bc, kind, wanted, how):
        """Write the maps of one colour texture to work/; -> [["N" or "P", path in the pak], ...]"""
        x = paks.files(bc)
        if not x:
            raise ReliefError("not in the paks of the game")
        old = {s: paks.files(f"{bc[:-3]}_{s}") for s in PARAM}
        new = maps_for(picture(x), *(picture(old[s]) if old[s] else None for s in "NP"), kind, *how)
        out = []
        for s, img in new.items():
            q, path = old[s], f"{bc[:-3]}_{s}"
            if q:
                files = X.rebuild(q["uasset"], q["uexp"], info_of(q), img, q["ubulk"])
            elif PARAM[s] in wanted:
                files = new_texture(*donor[s], path, img)
            else:
                continue            # no material would use it
            for ext, data in zip(("uasset", "uexp", "ubulk"), files):
                p = root / "work" / f"{key(bc)}_{s}.{ext}"
                if data is None:
                    p.unlink(missing_ok=True)
                else:
                    p.write_bytes(data)
            out.append([s, q["path"] if q else "Gameface/Content/" + path[6:]])
        return out

    def make_run(how):
        a = trilogy()
        f = a.fs()
        with base_paks(f, a.game(game_key, f)) as paks:
            pl = plan(paks)
            if not pl:
                return
            mark, have = [RECIPE, *how], made()
            if load("state.json", {}).get("paks") != paks.signature:        # a game update: other originals
                have.clear()
                save("made.json", have)
            save("state.json", {**load("state.json", {}), "relief": how[0], "shine": how[1], "paks": paks.signature})
            todo = [bc for bc in sorted(pl["textures"]) if have.get(bc, {}).get("with") != mark]
            job.update(step="make", total=len(pl["textures"]), done=len(pl["textures"]) - len(todo))
            need, free = len(todo) * NEED_PER_TEXTURE, shutil.disk_usage(root).free
            if todo and free < need:
                raise HTTPException(507, f"te weinig schijfruimte op de server: {free / 1e9:.1f} GB vrij, {need / 1e9:.1f} GB nodig")
            (root / "work").mkdir(exist_ok=True)
            donor = donors(paks, [cfg["donor"]] if cfg["donor"] else [t[:-3] for t in sorted(pl["textures"])])
            if len(donor) < len(PARAM):
                raise HTTPException(409, "deze versie van de game kent ModLab nog niet")
            wanted = collections.defaultdict(set)
            for _which, bc, add in pl["materials"].values():
                wanted[bc].update(add)
            try:
                for n, bc in enumerate(todo, 1):
                    if job["stopped"]:
                        break
                    have.pop(bc, None)
                    try:
                        have[bc] = {"with": mark, "files": make_one(paks, donor, bc, pl["textures"][bc], wanted[bc], how)}
                    except BAD_FILE as e:
                        wrong(bc, e)
                    job["done"] += 1
                    if n % SAVE_EVERY == 0:
                        save("made.json", have)
            finally:
                save("made.json", have)

    # ------------------------------------------------------------------ ~mods
    def mod_state(f, g):
        names = {e.name.lower(): e.name for e in f.listdir(g["mods"]) if not e.is_dir} if g.get("mods") else {}
        on, off = names.get(PAK.lower()), names.get(PAK.lower() + ".off")
        return {"installed": bool(on or off), "enabled": bool(on), "file": on or off,
                "old": [names[o.lower()] for o in OLD_PAKS if o.lower() in names]}

    def mod_rel(a, f, g, name):
        mods = g.get("mods") or G.join(g["path"], T.MODS)
        return G.join(mods[len(a.root(f)):].lstrip("/"), name)

    def build(paks, f, g, out):
        """Write the pak to the file `out`. Textures and materials that another mod replaces are left to that mod."""
        pl, have, files = load("plan.json", {}), made(), {}
        ours = {PAK.lower(), *(o.lower() for o in OLD_PAKS)}
        with Paks(f, g.get("mods"), skip=lambda n: n.lower() in ours or HD_PAK_RE.fullmatch(n)) as mods:
            other = {k[:-5] for k in mods.entries if k.endswith(".uexp")}
        ready, textures = set(), 0
        for bc in pl["textures"]:
            for s, path in have.get(bc, {}).get("files", []):
                if path.lower() in other:
                    job["by_mod"] = job.get("by_mod", 0) + 1
                    continue
                for ext in ("uasset", "uexp", "ubulk"):
                    p = root / "work" / f"{key(bc)}_{s}.{ext}"
                    if p.is_file():
                        files[f"{path}.{ext}"] = p.read_bytes
                ready.add(f"{bc[:-3]}_{s}")
                textures += 1
        job["total"], materials = len(pl["materials"]), 0
        for path, (which, bc, add) in pl["materials"].items():
            job["done"] += 1
            low = "gameface/content/" + path[6:].lower()
            new = {k: f"{bc[:-3]}_{s}" for s, k in PARAM.items() if k in add}
            new = {k: v for k, v in new.items() if v in ready or f"gameface/content/{v[6:].lower()}.uexp" in paks.entries}
            if not new or low in other:
                continue
            try:
                x = paks.files(path)
                files[x["path"] + ".uasset"], files[x["path"] + ".uexp"] = add_textures(x["uasset"], x["uexp"], which, new)
                materials += 1
            except BAD_FILE as e:
                wrong(path, e)
        if not textures:
            raise HTTPException(409, "nog niets gemaakt: maak eerst reliëf en glans")
        job["step"] = "pak"
        with open(out, "wb") as h:
            size = ue4pak.write_pak(files, h)
        return {"textures": textures, "materials": materials, "bytes": size}

    def install_run():
        a = trilogy()
        f = a.fs()
        g = a.game(game_key, f)
        a.refuse_if_running(f, g)
        tmp = root / "build.pak"
        try:
            with base_paks(f, g) as paks:
                if load("plan.json", {}).get("paks") != paks.signature:
                    raise HTTPException(409, "de game is bijgewerkt: maak reliëf en glans opnieuw")
                result = build(paks, f, g, tmp)
            free = G.free_space(f, g["path"])
            if free is not None and free < 2 * result["bytes"]:
                raise HTTPException(507, "te weinig schijfruimte op de game-pc")
            a.refuse_if_running(f, g)
            job.update(step="backup")
            ms = mod_state(f, g)
            gone = [*ms["old"], *([ms["file"]] if ms["file"] and not ms["enabled"] else [])]
            bid = a.backup([mod_rel(a, f, g, n) for n in dict.fromkeys([PAK, PAK + ".off", *ms["old"]])],
                           f"{g['name']}: reliëf en glans installeren")["id"]
            a.refuse_if_running(f, g)
            job.update(step="copy", done=0, total=result["bytes"])
            mods = g.get("mods") or G.join(g["path"], T.MODS)
            G.copy(_LocalFile(tmp), "", f, G.join(mods, PAK), progress=lambda n: job.update(done=job["done"] + n))
            for name in gone:
                f.remove(G.join(mods, name))
        finally:
            tmp.unlink(missing_ok=True)
        st = load("state.json", {})
        save("state.json", {**st, "installed": {**result, "backup": bid, "at": time.time(), "relief": st.get("relief", 1),
                                                "shine": st.get("shine", 1)}})
        job["backup"] = bid

    def checked(fn):
        try:
            return fn()
        except HTTPException:
            raise
        except Exception as e:      # noqa: BLE001
            from plugins.fh6_cars import fs_error
            raise fs_error(e)

    # ------------------------------------------------------------------ API
    @app.get(api)
    def status():
        """What is made, with which settings, and what is in the game."""
        def go():
            a = trilogy()
            f = a.fs()
            g = a.game(game_key, f)
            return {**work(), **mod_state(f, g), "running": bool(a.running(f, g))}
        return checked(go)

    def work():
        pl, st = load("plan.json", {}), load("state.json", {})
        mark = [RECIPE, st.get("relief", 1), st.get("shine", 1)]
        have = made()
        return {"total": len(pl.get("textures", {})), "ready": sum(x["with"] == mark for x in list(have.values())),
                "materials": len(pl.get("materials", {})), "relief": mark[1], "shine": mark[2],
                "in_game": st.get("installed"), "job": dict(job)}

    @app.get(api + "/job")
    def job_status():
        return dict(job)

    @app.get(api + "/preview.jpg")
    def preview(relief: float = 1, shine: float = 1, after: bool = True):
        """A street with a road and a wall of the game in low sun, as it is now or with these settings."""
        how = settings({"relief": relief, "shine": shine})

        def go():
            if "sources" not in memory:
                a = trilogy()
                f = a.fs()
                with base_paks(f, a.game(game_key, f)) as paks:
                    found = []
                    for path, metres in cfg["preview"]:
                        x = {s: paks.files(f"{path}_{s}") for s in ("BC", "N", "P")}
                        if not x["BC"]:
                            raise HTTPException(404, "texture niet gevonden in de game")
                        found.append(({s: picture(q) if q else None for s, q in x.items()}, kind_of(path + "_BC"), metres))
                    memory["sources"] = found
            parts = []
            for x, kind, metres in memory["sources"]:
                new = maps_for(x["BC"], x["N"], x["P"], kind, *how) if after else {}
                parts.append((x["BC"], new.get("N", x["N"]), new.get("P", x["P"]), metres))
            buf = io.BytesIO()
            M.scene(*parts).save(buf, "JPEG", quality=88)
            return Response(buf.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "no-store"})
        try:
            return checked(go)
        except BAD_FILE as e:
            raise HTTPException(422, f"texture niet leesbaar: {e}")

    @app.post(api + "/make")
    def make(body: dict):
        """relief and shine: 0 to 2, 1 = as designed. Goes on with what is ready for these settings."""
        how = settings(body)
        return start("make", lambda: make_run(how))

    @app.post(api + "/stop")
    def stop():
        if job["running"] and job["kind"] == "make" and job["game"] == game_key:
            job["stopped"] = True
        return dict(job)

    @app.post(api + "/install")
    def install(body: dict):
        """dry_run (default true) = only the plan."""
        def go():
            a = trilogy()
            f = a.fs()
            g = a.game(game_key, f)
            out = {"dry_run": bool(body.get("dry_run", True)), "pak": PAK, **work(), **mod_state(f, g)}
            if out["dry_run"]:
                return out
            if not out["ready"]:
                raise HTTPException(409, "nog niets gemaakt: maak eerst reliëf en glans")
            a.refuse_if_running(f, g)
            return {**out, "job": start("install", install_run)}
        return checked(go)

    def idle():
        if job["running"]:
            raise HTTPException(409, "er loopt al een taak voor reliëf en glans")

    @app.post(api + "/toggle")
    def toggle(body: dict):
        want = body.get("enabled")
        if not isinstance(want, bool):
            raise HTTPException(400, "enabled moet true of false zijn")

        def go():
            idle()
            a = trilogy()
            f = a.fs()
            g = a.game(game_key, f)
            with lock:
                ms = mod_state(f, g)
                if not ms["installed"]:
                    raise HTTPException(404, "reliëf en glans staat niet in de game")
                if want != ms["enabled"]:
                    a.refuse_if_running(f, g)
                    f.rename(G.join(g["mods"], ms["file"]), G.join(g["mods"], PAK if want else PAK + ".off"))
            return mod_state(f, g)
        return checked(go)

    @app.post(api + "/restore")
    def restore():
        """Take the pak out of the game, after a backup. What was made stays on the server."""
        def go():
            idle()
            a = trilogy()
            f = a.fs()
            g = a.game(game_key, f)
            with lock:
                ms = mod_state(f, g)
                names = [*ms["old"], *([ms["file"]] if ms["file"] else [])]
                if not names:
                    raise HTTPException(404, "reliëf en glans staat niet in de game")
                a.refuse_if_running(f, g)
                bid = a.backup([mod_rel(a, f, g, n) for n in names], f"{g['name']}: reliëf en glans verwijderen")["id"]
                for n in names:
                    f.remove(G.join(g["mods"], n))
                st = load("state.json", {})
                st.pop("installed", None)
                save("state.json", st)
            return {"removed": names, "backup": bid}
        return checked(go)

    @app.post(api + "/clear")
    def clear():
        """Delete the work files on the server. The game keeps its pak."""
        idle()
        with lock:
            shutil.rmtree(root / "work", ignore_errors=True)
            made().clear()
            save("made.json", {})
        return work()
