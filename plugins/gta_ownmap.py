"""ModLab's own satellite maps for GTA III, Vice City and San Andreas (Definitive Edition), built on the user's PC.

ModLab ships only the pictures (assets/gta-maps/<game>.jpg, made from in-game recordings with the satellite recorder).
The map pak is put together from the user's own game files, so nothing from Rockstar or from other mods is shipped:

  - The radar and the pause menu are a camera above flat models: one sea plane and a grid of land models with flat
    colours (material M_Radar, unlit, with an optional BaseColor texture and a ColorMult tint).
  - The sea plane carries the picture: its UVs and the material of the sea get the picture. The radar shows it.
  - The pause menu hides the sea plane, so a copy of the sea plane goes under the name of one land model (the host),
    with the picture in MI_Grey_01. All other land models keep their file, with every vertex moved to one point.
  - Picture pixel (u, v) = ((x - x0) / span, (y - y0) / span) in model units of the grown sea plane. The pictures in
    assets/gta-maps were made for exactly these planes (checked in the game for all three games).

Unreal stores a name such as SM_VC_Map_4_4 as the name SM_VC_Map_4 with number 5; a host written with the whole name
in the name table is not found by the game (blank radar). rename_package() keeps that rule.
"""
from __future__ import annotations

import io
import struct
from pathlib import Path

import numpy as np

from plugins import ue4de, ue4pkg
from plugins import ue4tex as X

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "gta-maps"
TILE_ROOT: Path | None = None    # set by the GTA map plugin: data/gta/map/sharp/<game>/ (made with the AI worker)
SIDE = 8192
TEXTURE = "T_ModLabMap_BC"
LAND_MI = "MI_Grey_01"
TILE_DEPTH = 0.9        # 'Pixel Depth' of MI_Grey_01 (the land in the game), the same for every tile
PAK_NAME = "970-ModLab-Map_P.pak"

# the sharp map: n x n tiles of SIDE px from the map picture upscaled with the AI worker (see sharpen)
GAMES = {
    "gta3": {"tiles": 3, "folder": "GTA3", "sea": "SM_Radar_Ocean", "sea_mi": "MI_Radar_Ocean", "land": "SM_Radar_",
             "host": "SM_Radar_3_3", "grow": 1.4, "sea_scale": 2.0},
    "vc": {"tiles": 3, "folder": "ViceCity", "sea": "SM_VC_Water", "sea_mi": "MI_Blue1", "land": "SM_VC_Map_",
           "host": "SM_VC_Map_4_4", "grow": 1.0, "sea_scale": 1.0},
    "sa": {"tiles": 4, "folder": "SanAndreas", "sea": "SM_Water_Plane", "sea_mi": "MI_Blue1", "land": "SM_",
           "host": "SM_LS_1A", "grow": 1.25, "sea_scale": 2.0},
}
# a small cooked DXT1 texture with all mips in the .uexp; its header is reused for the picture (first one that fits)
TEMPLATE_DIRS = ("/textures/effects/", "/textures/", "/ui/")
TEMPLATE_TRIES = 300


class OwnMapError(Exception):
    pass


def picture_path(k: str) -> Path:
    return ASSETS / f"{k}.jpg"


def available(k: str) -> bool:
    return k in GAMES and picture_path(k).is_file()


def tile_dir(k: str) -> Path | None:
    """Where the sharp tiles of a game are: made by ModLab (TILE_ROOT), else shipped in assets/gta-maps/<game>/."""
    for root in (TILE_ROOT, ASSETS):
        if root is not None and (root / k / "0_0.jpg").is_file():
            return root / k
    return None


def tile_paths(k: str) -> list[list[Path]] | None:
    """Sharp version of the map as n x n pictures <tile_dir>/<row>_<col>.jpg (row 0 = north), each on its own land
    model with its own texture of SIDE px; None when there are none (then only the single picture is used)."""
    d = tile_dir(k) if k in GAMES else None
    if d is None:
        return None
    n = 0
    while (d / f"{n}_0.jpg").is_file():
        n += 1
    if n < 2:
        return None
    grid = [[d / f"{r}_{c}.jpg" for c in range(n)] for r in range(n)]
    return grid if all(x.is_file() for row in grid for x in row) else None


def radar_dir(k: str) -> str:
    return f"Gameface/Content/{GAMES[k]['folder']}/Radar/"


def game_dir(k: str) -> str:
    return f"/Game/{GAMES[k]['folder']}/Radar/"


# ---------------------------------------------------------------------------------------------- names
def split_name(name: str) -> tuple[str, int]:
    """Name as Unreal stores it: ('SM_VC_Map_4', 5) for SM_VC_Map_4_4. A trailing number with a leading zero (01) or
    without an underscore stays part of the name (number 0)."""
    base, sep, num = name.rpartition("_")
    if sep and base and num.isdigit() and (num == "0" or not num.startswith("0")):
        return base, int(num) + 1
    return name, 0


def rename_package(p: ue4pkg.Package, old: str, new: str, folder: str):
    """Give the package of asset `old` the name `new` (both without folder): the package path and the export names."""
    nb, nn = split_name(new)
    ob, on = split_name(old)
    for i, n in enumerate(p.names):
        if n == folder + ob:
            p.names[i] = folder + nb
            p._hash[i] = ue4pkg.name_hashes(p.names[i])
    idx = [i for i, n in enumerate(p.names) if n == ob]
    if not idx:
        raise OwnMapError(f"naam {old} niet in het pakket")
    p.names[idx[0]] = nb
    p._hash[idx[0]] = ue4pkg.name_hashes(nb)
    for e in p.exports:
        if e["name"] == (idx[0], on):
            e["name"] = (idx[0], nn)


def replace_name(p: ue4pkg.Package, old: str, new: str):
    for i, n in enumerate(p.names):
        if n == old:
            p.names[i] = new
            p._hash[i] = ue4pkg.name_hashes(new)


# ---------------------------------------------------------------------------------------------- static mesh
class _R(ue4pkg._R):
    def bulk(self):
        size, n = self.i32(), self.i32()
        return size, n, self.take(size * n)


def _mesh_export(p):
    for e in p.exports:
        c = e["class"]
        if c < 0 and p.text(p.imports[-c - 1][5:7]) == "StaticMesh":
            return e
    raise OwnMapError("geen StaticMesh in het pakket")


def read_mesh(uasset: bytes, uexp: bytes) -> dict:
    """Positions and UVs of a cooked StaticMesh with one LOD (the radar models), with their places in the export."""
    p = ue4pkg.Package(uasset, uexp)
    e = _mesh_export(p)
    d = e["data"]
    _props, pos = ue4de._tags(d, 0, len(d), p.names)
    r = _R(d, pos)
    r.take(4 + 2 + 28)                          # guid flag, strip flags, bounds
    r.take(4 * r.i32())                         # lightmap or sockets
    if r.i32() != 1:
        raise OwnMapError("model met meer dan één LOD")
    r.take(2)
    sections = r.i32()
    r.take(36 * sections + 4)
    if r.i32() or not r.i32():
        raise OwnMapError("model staat niet in het bestand zelf")
    r.take(2 + 8)
    at_pos = r.i + 8
    size, n, raw = r.bulk()
    if size != 12:
        raise OwnMapError("onbekende opbouw van de hoekpunten")
    v = np.frombuffer(raw, "<f4").reshape(-1, 3).copy()
    r.take(18)
    r.bulk()                                    # tangents
    at_uv = r.i + 8
    usize, un, uraw = r.bulk()
    # one element per vertex and UV channel, interleaved; 4 bytes = two halfs, 8 bytes = two floats
    if usize not in (4, 8) or not n or un % n:
        raise OwnMapError("onbekende opbouw van de UV's")
    channels = un // n
    return {"package": p, "export": e, "v": v, "pos_at": at_pos, "uv_at": at_uv, "uv_size": usize, "channels": channels,
            "uv": np.frombuffer(uraw, "<f2" if usize == 4 else "<f4").reshape(n, channels, 2)[:, 0].astype(np.float32)}


def plane_frame(sea_v: np.ndarray, grow: float) -> tuple[float, float, float]:
    """(x0, y0, span) of the picture on the grown sea plane, in model units."""
    v = sea_v[:, :2] * grow
    return float(v[:, 0].min()), float(v[:, 1].min()), float(max(np.ptp(v[:, 0]), np.ptp(v[:, 1])))


def _scale_bounds(d: bytearray, p, original_v, grow):
    """Render bounds (origin, extent, radius after the properties) and the ExtendedBounds property of a grown plane."""
    c0 = (original_v.min(0) + original_v.max(0)) / 2
    ex = (original_v.max(0) - original_v.min(0)) / 2
    radius = float(np.linalg.norm(ex))
    tags, start = ue4de._tags(bytes(d), 0, len(d), p.names)
    render = 0
    for i in range(start, len(d) - 28):
        a = struct.unpack_from("<7f", d, i)
        if (all(abs(a[j] - c0[j]) < 0.2 for j in (0, 1)) and all(abs(a[3 + j] - ex[j]) < 0.2 for j in (0, 1))
                and abs(a[6] - radius) < 1):
            struct.pack_into("<7f", d, i, a[0] * grow, a[1] * grow, a[2], a[3] * grow, a[4] * grow, a[5], a[6] * grow)
            render += 1
    prop = 0
    for name, _t, _x, _tag, s, end in tags:
        if name != "ExtendedBounds":
            continue
        for sub, _t2, _x2, _tag2, s2, _e2 in ue4de._tags(bytes(d), s, end, p.names)[0]:
            if sub in ("Origin", "BoxExtent"):     # a field equal to its default (origin 0) is not stored
                w = struct.unpack_from("<3f", d, s2)
                struct.pack_into("<3f", d, s2, w[0] * grow, w[1] * grow, w[2])
            elif sub == "SphereRadius":
                struct.pack_into("<f", d, s2, struct.unpack_from("<f", d, s2)[0] * grow)
            else:
                continue
            prop += 1
    if render != 1 or not prop:
        raise OwnMapError("grenzen van het zeevlak niet gevonden")


def _bounds_tag(p, center, extent, radius) -> bytes:
    """ExtendedBounds as a tagged struct (Origin, BoxExtent, SphereRadius)."""
    n = lambda s: struct.pack("<ii", *p.name(s))   # noqa: E731

    def tag(name, typ, data, extra=b""):
        return n(name) + n(typ) + struct.pack("<ii", len(data), 0) + extra + b"\0" + data
    vec = n("Vector") + bytes(16)
    inner = (tag("Origin", "StructProperty", struct.pack("<3f", *center), vec)
             + tag("BoxExtent", "StructProperty", struct.pack("<3f", *extent), vec)
             + tag("SphereRadius", "FloatProperty", struct.pack("<f", radius)) + n("None"))
    return tag("ExtendedBounds", "StructProperty", inner, n("BoxSphereBounds") + bytes(16))


def tile_plane(uasset: bytes, uexp: bytes, rect) -> tuple[bytes, bytes, ue4pkg.Package]:
    """The sea model stretched over rect = (x0, y0, width, height) in model units, with UVs 0..1 over the rect:
    one tile of the sharp map. Bounds and ExtendedBounds are set to the rect."""
    m = read_mesh(uasset, uexp)
    p, e = m["package"], m["export"]
    v = m["v"]
    lo, size = v[:, :2].min(0), np.ptp(v[:, :2], 0)
    nxy = (v[:, :2] - lo) / size
    x0, y0, w, h = rect
    nv = np.c_[x0 + nxy[:, 0] * w, y0 + nxy[:, 1] * h, v[:, 2]].astype("<f4")
    d = bytearray(e["data"])
    d[m["pos_at"]:m["pos_at"] + nv.nbytes] = nv.tobytes()
    dtype = "<f2" if m["uv_size"] == 4 else "<f4"
    all_uv = np.frombuffer(bytes(d[m["uv_at"]:m["uv_at"] + m["uv_size"] * m["channels"] * len(v)]), dtype)
    all_uv = all_uv.reshape(len(v), m["channels"], 2).copy()
    all_uv[:, 0] = nxy                                   # the texture clamps at its edge (texture(..., clamp=True))
    d[m["uv_at"]:m["uv_at"] + all_uv.nbytes] = all_uv.astype(dtype).tobytes()
    center = (x0 + w / 2, y0 + h / 2, 0.0)
    extent = (w / 2, h / 2, 0.0)
    radius = float(np.hypot(w / 2, h / 2))
    tags, start = ue4de._tags(bytes(d), 0, len(d), p.names)
    old = next((t for t in tags if t[0] == "ExtendedBounds"), None)
    if old is None:
        raise OwnMapError("zeevlak zonder ExtendedBounds")
    new = _bounds_tag(p, center, extent, radius)
    d = d[:old[3]] + new + d[old[5]:]
    start += len(new) - (old[5] - old[3])
    # render bounds (origin, extent, radius) of the sea model, found by value: they follow the LOD data
    c0 = (v.min(0) + v.max(0)) / 2
    ex = (v.max(0) - v.min(0)) / 2
    r0 = float(np.linalg.norm(ex))
    hits = [i for i in range(start, len(d) - 28)
            if (lambda a: all(abs(a[j] - c0[j]) < 0.2 for j in (0, 1)) and all(abs(a[3 + j] - ex[j]) < 0.2 for j in (0, 1))
                and abs(a[6] - r0) < 1)(struct.unpack_from("<7f", d, i))]
    if len(hits) != 1:
        raise OwnMapError("grenzen van het zeevlak niet gevonden")
    struct.pack_into("<7f", d, hits[0], *center, *extent, radius)
    e["data"] = bytes(d)
    return (*p.write(), p)


def plane(uasset: bytes, uexp: bytes, grow: float, frame, drawn: float = 1.0) -> tuple[bytes, bytes, ue4pkg.Package]:
    """The sea model grown by `grow`, with UVs that put the picture (x0, y0, span) on it; drawn = the scale at which
    the game draws this model (its component), so the picture lands on the same place as on the land model."""
    m = read_mesh(uasset, uexp)
    p, e = m["package"], m["export"]
    d = bytearray(e["data"])
    v = m["v"].copy()
    v[:, :2] *= grow
    x0, y0, span = frame
    uv = np.c_[(v[:, 0] * drawn - x0) / span, (v[:, 1] * drawn - y0) / span]
    d[m["pos_at"]:m["pos_at"] + 12 * len(v)] = v.astype("<f4").tobytes()
    dtype = "<f2" if m["uv_size"] == 4 else "<f4"
    all_uv = np.frombuffer(bytes(d[m["uv_at"]:m["uv_at"] + m["uv_size"] * m["channels"] * len(v)]), dtype)
    all_uv = all_uv.reshape(len(v), m["channels"], 2).copy()
    all_uv[:, 0] = uv
    d[m["uv_at"]:m["uv_at"] + all_uv.nbytes] = all_uv.astype(dtype).tobytes()
    if grow != 1:
        _scale_bounds(d, p, m["v"], grow)
    e["data"] = bytes(d)
    return (*p.write(), p)


def emptied(uasset: bytes, uexp: bytes) -> bytes:
    """.uexp of a land model with every vertex in one point (same size, nothing drawn)."""
    m = read_mesh(uasset, uexp)
    p = m["package"]
    off = 0
    for e in p.exports:
        if e is m["export"]:
            break
        off += len(e["data"])
    at, n = m["pos_at"] + off, 12 * len(m["v"])
    if uexp[at:at + n] != m["v"].astype("<f4").tobytes():
        raise OwnMapError("hoekpunten niet op de verwachte plek")
    return uexp[:at] + bytes(n) + uexp[at + n:]


# ---------------------------------------------------------------------------------------------- material and texture
def with_picture(uasset: bytes, uexp: bytes, texture_path: str, depth: float | None = None) -> tuple[bytes, bytes]:
    """Material instance of M_Radar with the picture as BaseColor and no tint (ColorMult white, alpha 1).
    depth: set the scalar 'Pixel Depth' (each land colour has its own; tiles next to each other need the same one)."""
    p = ue4pkg.Package(uasset, uexp)
    e = p.exports[0]
    d = e["data"]
    tags, _ = ue4de._tags(d, 0, len(d), p.names)
    ref = p.import_asset(texture_path, "Texture2D")
    n = lambda s: struct.pack("<ii", *p.name(s))   # noqa: E731
    out, seen = bytearray(), False
    for name, _t, _x, tag, s, end in tags:
        body = d[tag:end]
        if name == "TextureParameterValues":
            raise OwnMapError("materiaal heeft al een texture")
        if name == "VectorParameterValues":
            if struct.unpack_from("<i", d, s)[0] != 1:
                raise OwnMapError("onbekende opbouw van het materiaal")
            body = bytearray(body)
            struct.pack_into("<4f", body, s - tag + 66, 1.0, 1.0, 1.0, 1.0)
            value = n("BaseColor") + b"\x02" + struct.pack("<ii", -1, ref) + bytes(16)
            arr = (struct.pack("<i", 1) + n("TextureParameterValues") + n("StructProperty")
                   + struct.pack("<ii", len(value), 0) + n("TextureParameterValue") + bytes(16) + b"\0" + value)
            out += n("TextureParameterValues") + n("ArrayProperty") + struct.pack("<ii", len(arr), 0) + n("StructProperty") + b"\0" + arr
            seen = True
        if name == "CachedReferencedTextures":
            body = body[:-4] + struct.pack("<i", ref)
        if name == "ScalarParameterValues" and depth is not None:
            body = bytearray(body)
            count, size = struct.unpack_from("<i", d, s)[0], struct.unpack_from("<i", d, s + 4 + 16)[0]
            each = size // count if count else 0
            for i in range(count):
                at = s + 4 + 49 + i * each            # element: ParameterInfo name (8) ... value at +13
                if each == 33 and p.text(struct.unpack_from("<ii", d, at)) == "Pixel Depth":
                    struct.pack_into("<f", body, at - tag + 13, depth)
        out += body
    if not seen:
        raise OwnMapError("materiaal zonder kleur (ColorMult)")
    out += d[tags[-1][5]:]
    e["data"] = bytes(out)
    if ref not in e["deps"][1]:
        e["deps"][1].append(ref)
    return p.write()


def texture(template_uasset: bytes, template_uexp: bytes, template_name: str, path: str, img,
            clamp: bool = False) -> tuple[bytes, bytes]:
    """New Texture2D package at `path` (/Game/.../Name) with the picture, built on a small cooked DXT1 texture.
    clamp: the texture does not repeat (AddressX/AddressY = TA_Clamp), so a tile does not bleed into its far edge."""
    info = X.parse(template_uexp, None)
    if info["format"] != "PF_DXT1" or any(m["where"] != "uexp" for m in info["mips"]):
        raise OwnMapError("sjabloon-texture is geen DXT1 met alle mips in de .uexp")
    p = ue4pkg.Package(template_uasset, template_uexp)
    if clamp:
        e = p.exports[0]
        d = e["data"]
        tags, end = ue4de._tags(d, 0, len(d), p.names)
        if any(t[0] in ("AddressX", "AddressY") for t in tags):
            raise OwnMapError("sjabloon-texture heeft al een AddressX/AddressY")
        n = lambda s: struct.pack("<ii", *p.name(s))   # noqa: E731
        add = b"".join(n(a) + n("ByteProperty") + struct.pack("<ii", 8, 0) + n("TextureAddress") + b"\0" + n("TA_Clamp")
                       for a in ("AddressX", "AddressY"))
        none = end - 8                                  # the closing 'None' of the properties
        if d[none:end] != n("None"):
            raise OwnMapError("eigenschappen van de sjabloon-texture niet herkend")
        e["data"] = d[:none] + add + d[none:]
        template_uasset, template_uexp = p.write()
        info = X.parse(template_uexp, None)
        p = ue4pkg.Package(template_uasset, template_uexp)
    folder, _, name = path.rpartition("/")
    old_folder = next((n for n in p.names if n.endswith("/" + template_name)), None)
    if not old_folder:
        raise OwnMapError("sjabloon-texture zonder pakketnaam")
    replace_name(p, old_folder, path)
    replace_name(p, template_name, name)
    ua, ux = p.write()
    info["uasset_size"] = len(ua)
    ta, tx, tb = X.rebuild(ua, ux, info, img)
    if tb is not None:
        raise OwnMapError("texture zou een .ubulk nodig hebben")
    return ta, tx


def find_template(have: dict, read):
    """(uasset, uexp, name) of a small cooked DXT1 texture of the game with every mip in the .uexp."""
    tries = 0
    for where in TEMPLATE_DIRS:
        for low in sorted(x for x in have if x.endswith("_bc.uexp") and where in x):
            ua = have.get(low[:-5] + ".uasset")
            if not ua:
                continue
            tries += 1
            if tries > TEMPLATE_TRIES:
                break
            try:
                ux = read(have[low])
                if len(ux) > 200_000:
                    continue
                info = X.parse(ux, None)
            except Exception:    # noqa: BLE001 - not every file is a texture this parser knows
                continue
            if (info["format"] == "PF_DXT1" and info["writable"] and len(info["mips"]) > 1
                    and all(m["where"] == "uexp" for m in info["mips"])):
                return read(ua), ux, have[low].rsplit("/", 1)[1][:-5]
    raise OwnMapError("geen bruikbare sjabloon-texture gevonden in de paks van de game")


# ---------------------------------------------------------------------------------------------- the pak
def build(k: str, read, entries, img=None, progress=None, tiles=True) -> dict:
    """All files of the map pak for game k: {path in the pak: bytes, or a function that gives them}.
    read(path) -> bytes from the game's own paks; entries = all paths in them (for the land models and the
    template texture); img = PIL image (default: the picture of ModLab). tiles: add the sharp tiles when ModLab has
    them (tile_paths)."""
    from PIL import Image
    if k not in GAMES:
        raise OwnMapError("onbekende game")
    cfg = GAMES[k]
    base, folder = radar_dir(k), game_dir(k)
    have = {e.lower(): e for e in entries}

    def get(name, ext):
        p = have.get((base + name + ext).lower())
        if not p:
            raise OwnMapError(f"{name}{ext} niet gevonden in de paks van de game")
        return read(p)

    if img is None:
        if not available(k):
            raise OwnMapError("geen kaartbeeld van ModLab voor deze game")
        Image.MAX_IMAGE_PIXELS = SIDE * SIDE * 2
        img = Image.open(picture_path(k))
    img = img.convert("RGB")
    if img.size != (SIDE, SIDE):
        img = img.resize((SIDE, SIDE), Image.LANCZOS)
    out = {}
    step = lambda s: progress and progress(s)    # noqa: E731
    sea = (get(cfg["sea"], ".uasset"), get(cfg["sea"], ".uexp"))
    frame = plane_frame(read_mesh(*sea)["v"], cfg["grow"])
    step("texture")
    t_ua, t_ux, t_name = find_template(have, read)
    tex = folder + TEXTURE
    out[base + TEXTURE + ".uasset"], out[base + TEXTURE + ".uexp"] = texture(t_ua, t_ux, t_name, tex, img)
    img = None
    step("materialen")
    for mi in (cfg["sea_mi"],) + (() if tiles and tile_paths(k) else (LAND_MI,)):
        out[base + mi + ".uasset"], out[base + mi + ".uexp"] = with_picture(get(mi, ".uasset"), get(mi, ".uexp"), tex)
    step("vlakken")
    # radar: the sea plane (drawn at sea_scale by the game)
    ua, ux, _p = plane(*sea, cfg["grow"] / cfg["sea_scale"], frame, cfg["sea_scale"])
    out[base + cfg["sea"] + ".uasset"], out[base + cfg["sea"] + ".uexp"] = ua, ux
    grid = tile_paths(k) if tiles else None
    if not grid:
        # pause menu: the same plane as a land model (with tiles, the tiles are the land)
        ua, ux, p = plane(*sea, cfg["grow"], frame)
        rename_package(p, cfg["sea"], cfg["host"], folder)
        replace_name(p, folder + cfg["sea_mi"], folder + LAND_MI)
        replace_name(p, cfg["sea_mi"], LAND_MI)
        out[base + cfg["host"] + ".uasset"], out[base + cfg["host"] + ".uexp"] = p.write()
    step("land")
    land = sorted({e.rsplit("/", 1)[1][:-7] for e in entries
                   if e.lower().startswith(base.lower()) and e.lower().endswith(".uasset")
                   and e.rsplit("/", 1)[1].startswith(cfg["land"])} - {cfg["sea"]})
    used = set() if grid else {cfg["host"]}
    if grid:
        step("tegels")
        used |= _tiles(k, grid, sea, frame, land, entries, get, (t_ua, t_ux, t_name), out)
    for name in land:
        if name in used:
            continue
        ua, ux = get(name, ".uasset"), get(name, ".uexp")
        out[base + name + ".uasset"], out[base + name + ".uexp"] = ua, emptied(ua, ux)
    if len(land) < 8:
        raise OwnMapError("te weinig landmodellen gevonden")
    return out


def _tiles(k, grid, sea, frame, land, entries, get, template, out) -> set:
    """The sharp map: tile (r, c) of n x n on land model number r*n+c, each with its own material and texture.
    The textures are made one at a time when the pak is written (functions in out), so the memory holds one tile."""
    from PIL import Image
    cfg = GAMES[k]
    base, folder = radar_dir(k), game_dir(k)
    n = len(grid)
    mis = sorted({e.rsplit("/", 1)[1][:-7] for e in entries
                  if e.lower().startswith(base.lower()) and e.lower().endswith(".uasset")
                  and e.rsplit("/", 1)[1].startswith("MI_")} - {cfg["sea_mi"], LAND_MI, "MI_HiddenZone"}
                 - {x for x in (e.rsplit("/", 1)[1][:-7] for e in entries) if x.startswith("MI_GangTerritory")})
    # only the plain land colours (children of MI_Radar_Base); emissive road and highway materials look different
    plain = []
    for mi in mis:
        try:
            pk = ue4pkg.Package(get(mi, ".uasset"), get(mi, ".uexp"))
        except (OwnMapError, ue4pkg.PackageError):
            continue
        if "/Game/Common/Materials/MI_Radar_Base" in pk.names:
            plain.append(mi)
    if len(plain) < n * n and LAND_MI in {e.rsplit("/", 1)[1][:-7] for e in entries}:
        plain = sorted(plain + [LAND_MI])   # San Andreas (4 x 4) needs the land colour itself as a tile too
    mis = plain
    hosts = list(land)
    if len(mis) < n * n or len(hosts) < n * n:
        raise OwnMapError(f"te weinig materialen of landmodellen voor {n} x {n} tegels")
    x0, y0, span = frame
    t_ua, t_ux, t_name = template
    used = set()
    for r in range(n):
        for c in range(n):
            i = r * n + c
            mi, host, tex = mis[i], hosts[i], f"{TEXTURE[:-3]}_{r}_{c}_BC"
            ua, ux, p = tile_plane(*sea, (x0 + c * span / n, y0 + r * span / n, span / n, span / n))
            rename_package(p, cfg["sea"], host, folder)
            replace_name(p, folder + cfg["sea_mi"], folder + mi)
            replace_name(p, cfg["sea_mi"], mi)
            out[base + host + ".uasset"], out[base + host + ".uexp"] = p.write()
            out[base + mi + ".uasset"], out[base + mi + ".uexp"] = with_picture(get(mi, ".uasset"), get(mi, ".uexp"),
                                                                                folder + tex, TILE_DEPTH)
            made = {}

            def make(part, path=grid[r][c], name=tex, made=made):
                if not made:
                    Image.MAX_IMAGE_PIXELS = SIDE * SIDE * 2
                    im = Image.open(path).convert("RGB")
                    if im.size != (SIDE, SIDE):
                        im = im.resize((SIDE, SIDE), Image.LANCZOS)
                    made["files"] = texture(t_ua, t_ux, t_name, folder + name, im, clamp=True)
                files = made["files"]
                if part == 1:
                    made.clear()              # .uexp is written after the .uasset: free the memory
                return files[part]
            out[base + tex + ".uasset"] = lambda make=make: make(0)
            out[base + tex + ".uexp"] = lambda make=make: make(1)
            used.add(host)
    return used


def preview(k: str, size: int = 1024) -> bytes:
    """Small JPEG of the picture of ModLab."""
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = SIDE * SIDE * 2
    im = Image.open(picture_path(k))
    im.draft("RGB", (size, size))
    im = im.convert("RGB")
    im.thumbnail((size, size), Image.LANCZOS)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=85)
    return b.getvalue()


# ---------------------------------------------------------------------------------------------- sharpen with AI
BLOCK = 896          # source px per AI block (the worker takes up to 2048 px; 896 + 2 x PAD keeps it quick)
PAD = 64             # extra context around a block, cut off again: no seams between blocks
AI_SCALE = 4


def sharp_blocks(k: str) -> list[tuple[int, int]]:
    """(x, y) of the source blocks of the map picture, row by row."""
    return [(x, y) for y in range(0, SIDE, BLOCK) for x in range(0, SIDE, BLOCK)]


def sharp_state(k: str, root: Path) -> dict:
    """How far the sharp map of a game is: blocks done, tiles ready."""
    n = GAMES[k]["tiles"]
    d = root / k
    blocks = sharp_blocks(k)
    tiles = [d / f"{r}_{c}.jpg" for r in range(n) for c in range(n)]
    ready = all(t.is_file() for t in tiles)
    done = len(blocks) if ready else sum((d / "blocks" / f"{x}_{y}.jpg").is_file() for x, y in blocks)
    return {"tiles": n, "side": n * SIDE, "ready": ready, "done": done, "total": len(blocks),
            "bytes": sum(t.stat().st_size for t in tiles if t.is_file()) if ready else 0}


def sharpen(k: str, root: Path, upscale, progress=None, stop=None) -> bool:
    """Make the sharp map: the map picture (SIDE px) in blocks through the AI (upscale(PIL RGB) -> PIL RGB of
    AI_SCALE x), each block scaled to the final size n x SIDE and kept as a JPEG (so a stopped run goes on where it
    was), then cut into n x n tiles of SIDE px. Only one block or one tile is in memory. -> True when ready."""
    from PIL import Image
    if Image.MAX_IMAGE_PIXELS is not None:
        Image.MAX_IMAGE_PIXELS = max(Image.MAX_IMAGE_PIXELS, SIDE * SIDE * 2)
    if not available(k):
        raise OwnMapError("geen kaart van ModLab voor deze game")
    n = GAMES[k]["tiles"]
    d = root / k
    bd = d / "blocks"
    bd.mkdir(parents=True, exist_ok=True)
    blocks = sharp_blocks(k)
    src = None
    for i, (x, y) in enumerate(blocks):
        out = bd / f"{x}_{y}.jpg"
        if out.is_file():
            continue
        if stop and stop():
            return False
        if src is None:
            src = Image.open(picture_path(k)).convert("RGB")
            if src.size != (SIDE, SIDE):
                src = src.resize((SIDE, SIDE), Image.LANCZOS)
        a, b = max(0, x - PAD), max(0, y - PAD)
        c, e = min(SIDE, x + BLOCK + PAD), min(SIDE, y + BLOCK + PAD)
        big = upscale(src.crop((a, b, c, e)))
        if big is None:
            return False
        want = ((c - a) * AI_SCALE, (e - b) * AI_SCALE)
        if big.size != want:
            big = big.resize(want, Image.LANCZOS)
        w, h = min(BLOCK, SIDE - x), min(BLOCK, SIDE - y)
        big = big.crop(((x - a) * AI_SCALE, (y - b) * AI_SCALE, (x - a + w) * AI_SCALE, (y - b + h) * AI_SCALE))
        if n != AI_SCALE:
            big = big.resize((w * n, h * n), Image.LANCZOS)
        tmp = out.with_suffix(".part")
        big.convert("RGB").save(tmp, "JPEG", quality=95)
        tmp.replace(out)
        if progress:
            progress(i + 1, len(blocks))
    src = None
    for r in range(n):
        for c in range(n):
            if stop and stop():
                return False
            tile = Image.new("RGB", (SIDE, SIDE))
            tx, ty = c * SIDE, r * SIDE            # this tile in final pixels
            for x, y in blocks:
                fx, fy = x * n, y * n
                w, h = min(BLOCK, SIDE - x) * n, min(BLOCK, SIDE - y) * n
                if fx + w <= tx or fx >= tx + SIDE or fy + h <= ty or fy >= ty + SIDE:
                    continue
                with Image.open(bd / f"{x}_{y}.jpg") as im:
                    tile.paste(im.convert("RGB"), (fx - tx, fy - ty))
            tmp = d / f"{r}_{c}.jpg.part"
            tile.save(tmp, "JPEG", quality=90)
            tmp.replace(d / f"{r}_{c}.jpg")
    for f in bd.glob("*.jpg"):
        f.unlink()
    bd.rmdir()
    return True


MAX_TILE_JPG = 64 << 20      # one tile of a sharp-map zip
# ready-made tiles (made with PBRify, tested in the games), pinned by sha256
SHARP_ZIPS = {
    "vc": ("https://github.com/jbogaert-labs/modlab/releases/download/gta-sharp-maps-1/gta-sharp-map-vc.zip",
           "081530222dcee41703ecec2900a393a428f371df7830f568f3a9bd171de02cae", 66343291),
    "gta3": ("https://github.com/jbogaert-labs/modlab/releases/download/gta-sharp-maps-1/gta-sharp-map-gta3.zip",
             "c588f4b3625b230c74f7257a88624d09a92b5e9546c2fc729f843b7ac63841cc", 73535044),
    "sa": ("https://github.com/jbogaert-labs/modlab/releases/download/gta-sharp-maps-1/gta-sharp-map-sa.zip",
           "7e405eafc672b1aeafb912d0b024a000caf66a3689a5dfe27320bf22adffc02d", 152850891),
}


def take_sharp_zip(k: str, root: Path, zpath: Path) -> int:
    """Tiles from a sharp-map zip (<row>_<col>.jpg, n x n for this game, each SIDE px) into root/<game>/.
    Other names are ignored; nothing is kept unless the whole set is complete and readable. -> number of tiles."""
    import io
    import shutil
    import zipfile
    from PIL import Image
    if k not in GAMES:
        raise OwnMapError("onbekende game")
    n = GAMES[k]["tiles"]
    want = {f"{r}_{c}.jpg" for r in range(n) for c in range(n)}
    try:
        z = zipfile.ZipFile(zpath)
    except zipfile.BadZipFile:
        raise OwnMapError("geen geldige zip")
    with z:
        found = {}
        for info in z.infolist():
            name = info.filename.replace("\\", "/").rsplit("/", 1)[-1]
            if name in want and not info.is_dir():
                if info.file_size > MAX_TILE_JPG:
                    raise OwnMapError(f"{name} is te groot")
                found[name] = info
        missing = sorted(want - set(found))
        if missing:
            raise OwnMapError(f"zip mist {len(missing)} vlakken voor {n} x {n} (bv. {missing[0]})")
        tmp = root / (k + ".part")
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        try:
            for name, info in found.items():
                data = z.read(info)
                try:
                    with Image.open(io.BytesIO(data)) as im:
                        ok = im.format == "JPEG" and im.size == (SIDE, SIDE)
                except OSError:
                    ok = False
                if not ok:
                    raise OwnMapError(f"{name} is geen JPEG van {SIDE} x {SIDE} px")
                (tmp / name).write_bytes(data)
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
    shutil.rmtree(root / k, ignore_errors=True)
    tmp.replace(root / k)
    return len(found)
