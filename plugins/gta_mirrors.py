"""Mirror housings of San Andreas DE in the paint of the car. In the game many of them are grey plastic or chrome.

The shape of a car stays exactly as it is. The triangles around the glass of an outside mirror move to a section of their own
with the paint of that car, and get their colour from an even piece of paint. The list that tells which triangles belong to
damaged parts moves along. Everything comes from the user's own game; used by gta_mods.py.
"""
from __future__ import annotations

import functools
import re
import struct

import numpy as np
from PIL import Image
from scipy.ndimage import uniform_filter
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from plugins import ue4car, ue4de, ue4pkg, ue4tex

FOLDER = "SanAndreas/Vehicles/SKR_"
GLASS = "MI_Vehicle_Mirror_Base"                    # shows the live picture of the mirrors
OLD_GLASS = "MI_Mirror"                             # one car still has the glass of the phone version
MAIN_PAINT = re.compile(r"MI_Vehicle(Color1|Grunge1)(_|$)|MI_remap.*(body|3CFF00FF)", re.I)
SECOND_PAINT = re.compile(r"Vehicle(Color2|Grunge2)")
CAN_BE_PAINTED = re.compile(r"MI_VehicleGeneric|chrome|vehiclegrunge256_|interior|back_mirror", re.I)
# cars whose paint is a texture of their own
OWN_PAINT = {"barracks": "MI_vehiclegrunge256_827364FF", "monstera": "MI_monstera92body256a", "monsterb": "MI_monsterb92body256a",
             "fbitruck": "MI_vehiclegrunge256_0D192CFF", "hotdog": "MI_hotdog92body256_3CFF00FF"}
NEAR = np.array((9, 16, 9))                         # cm around the glass that can still be housing
SIDE = 512                                          # pixels of the paint picture that is searched


class Mesh:
    """The parts of a cooked SkeletalMesh that this needs, with their places in the file."""

    def __init__(self, uasset, uexp):
        self.package = p = ue4pkg.Package(uasset, uexp)
        self.export = ue4car._export(p, "SkeletalMesh")[1]
        self.data = d = self.export["data"]
        tags, at = ue4de._tags(d, 0, len(d), p.names)
        coloured = any(t[0] == "bHasVertexColors" and d[t[3] + 24] for t in tags)
        r = ue4car._R(d, at)
        r.take(34)
        self.slots = r.i + 4                        # 40 bytes each: material, name, ...
        refs = [struct.unpack("<iii", r.take(40)[:12]) for _ in range(r.i32())]
        self.slot_names = [p.text(x[1:]) for x in refs]
        self.materials = [p.text(p.imports[-x[0] - 1][5:7]) if x[0] < 0 else "" for x in refs]
        self.bones = [p.names[r.ints(3)[0]] for _ in range(r.i32())]
        r.take(40 * r.i32())
        r.take(12 * r.i32())
        r.take(4)
        self.lods = [self._lod(r, coloured) for _ in range(r.i32())]

    @staticmethod
    def _lod(r, coloured):
        r.take(10)
        r.take(2 * r.i32())
        out = {"count_at": r.i, "sections": []}
        for _ in range(r.i32()):
            at = r.i
            r.take(2)
            material = struct.unpack("<H", r.take(2))[0]
            base, triangles = r.ints(2)
            r.take(13)
            r.take(4)                               # cloth, never on a car
            bones_at = r.i + 4
            bones = struct.unpack(f"<{(n := r.i32())}H", r.take(2 * n))
            r.take(30)
            r.take(4 * r.i32())
            r.take(8 * r.i32())
            r.take(4)
            if base % 3:
                raise ue4car.CarError("onbekende indeling van de driehoeken")
            out["sections"].append({"at": at, "end": r.i, "material": material, "rows": slice(base // 3, base // 3 + triangles),
                                    "bones": bones, "bones_at": bones_at})

        def bulk(kind):
            size, _n, raw = r.bulk()
            kind = kind or ("<f2" if size == 4 else "<f4")
            return r.i - len(raw), np.frombuffer(raw, kind)

        r.take(2 * r.i32())
        r.take(6)
        out["index"] = "<u4" if r.take(1)[0] == 4 else "<u2"
        out["triangles_at"], t = bulk(out["index"])
        out["triangles"] = t.astype(np.int64).reshape(-1, 3)
        r.take(8)
        out["points"] = bulk("<f4")[1].reshape(-1, 3)
        n = len(out["points"])
        r.take(18)
        r.bulk()                                    # directions
        out["uv_at"], uv = bulk(None)
        out["uv"] = uv.reshape(n, -1)
        r.take(22)
        out["weights_at"], w = bulk("u1")
        out["weights"] = w.reshape(n, -1)
        r.take(6)
        r.bulk()
        if coloured:
            r.take(6)
            if r.i32():
                out["colour_at"], c = bulk("u1")
                out["colour"] = c.reshape(n, -1)
        r.take(4)
        return out


class Damage:
    """SectionDamageData of a car: per LOD and section how many triangles there are, and how many belong to whole parts."""

    def __init__(self, package):
        self.package, self.export = package, ue4car._export(package, ue4car.USER_DATA)[1]
        d = self.export["data"]
        tags, _ = ue4de._tags(d, 0, len(d), package.names)
        self.tag = t = next((t for t in tags if t[0] == "SectionDamageData"), None)
        if t is None:
            raise ue4car.CarError("geen schadelijst")
        body = d[t[4]:t[5]]
        self.head, at, self.lods = body[4:53], 53, []
        for _ in range(struct.unpack_from("<i", body)[0]):
            tags, at = ue4de._tags(body, at, len(body), package.names)
            self.lods.append({x[0]: list(struct.unpack_from(f"<{struct.unpack_from('<i', body, x[4])[0]}i", body, x[4] + 4)) for x in tags})
        if self.bytes() != d:
            raise ue4car.CarError("onbekende schadelijst")

    def bytes(self) -> bytes:
        p, d, t = self.package, self.export["data"], self.tag
        body = b"".join(b"".join(ue4car._ints(p, k, v) for k, v in lod.items()) + ue4car._nm(p, "None") for lod in self.lods)
        new = struct.pack("<i", len(self.lods)) + self.head[:16] + struct.pack("<i", len(body)) + self.head[20:] + body
        return d[:t[3] + 16] + struct.pack("<i", len(new)) + d[t[3] + 20:t[4]] + new + d[t[5]:]


# ------------------------------------------------------------------ which triangles
def pieces(points, triangles):
    """Number of the loose piece that every triangle belongs to; points on the same place count as one."""
    _, same = np.unique(np.round(points * 50).astype(np.int64), axis=0, return_inverse=True)
    t = same.reshape(-1)[triangles]
    n = t.max() + 1
    link = coo_matrix((np.ones(2 * len(t)), (np.r_[t[:, 0], t[:, 1]], np.r_[t[:, 1], t[:, 2]])), (n, n))
    return connected_components(link, directed=False)[1][t[:, 0]]


def boxes(corners, piece):
    low = np.full((piece.max() + 1, 3), 1e9)
    high = -low
    np.minimum.at(low, piece, corners.min(1))
    np.maximum.at(high, piece, corners.max(1))
    return low, high


def materials_of(lod):
    out = np.full(len(lod["triangles"]), -1)
    for s in lod["sections"]:
        out[s["rows"]] = s["material"]
    return out


def areas(corners):
    return np.linalg.norm(np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), axis=1) / 2


def housing(lod, materials):
    """(per triangle: part of a housing, largest side of the glass)"""
    points, triangles = lod["points"], lod["triangles"]
    corners, piece, material = points[triangles], pieces(points, triangles), materials_of(lod)
    low, high = boxes(corners, piece)
    glass = np.isin(material, [i for i, n in enumerate(materials) if n == GLASS])
    free = np.isin(material, [i for i, n in enumerate(materials) if CAN_BE_PAINTED.search(n)])
    out, area, side = np.zeros(len(triangles), bool), areas(corners), 0.0
    ground = points[:, 2].min() + 0.3 * np.ptp(points[:, 2])
    for x in np.unique(piece[glass]):
        mine = (piece == x) & glass
        a, b = corners[mine].min((0, 1)), corners[mine].max((0, 1))
        # not the mirror inside, no large window and nothing near the wheels
        if min(abs(a[0]), abs(b[0])) < 40 or (b - a).max() > 105 or area[mine].sum() < 25 or b[2] < ground:
            continue
        side = max(side, (b - a).max())
        around = (low >= a - NEAR).all(1) & (high <= b + NEAR + (0, 8, 0)).all(1)
        touches = (high >= a - 2).all(1) & (low <= b + (2, 8, 2)).all(1)
        itself = np.zeros(len(low), bool)
        itself[x] = (high[x] - low[x]).max() < 105
        out |= (around & touches | itself)[piece] & free
    return out, side


# ------------------------------------------------------------------ which paint
def paint_of(lod, materials, part, car):
    """The material with the most paint near the mirror, the first colour of the car if it can."""
    corners, material = lod["points"][lod["triangles"]], materials_of(lod)
    middle, area = corners.mean(1), areas(corners)
    c = middle[part]
    c = np.array([np.abs(c[:, 0]).mean(), c[:, 1].mean(), c[:, 2].mean()])
    near = (np.abs(middle[:, 1] - c[1]) < 75) & (np.abs(middle[:, 2] - c[2]) < 38) & (np.abs(middle[:, 0]) > 35) & ~part
    score = {}
    for i, name in enumerate(materials):
        if car in OWN_PAINT:
            weight = float(name == OWN_PAINT[car])
        else:
            weight = (2 if "Color1" in name else 1.5) if MAIN_PAINT.search(name) else float(bool(SECOND_PAINT.search(name)))
        if weight:
            score[i] = weight * area[(material == i) & near].sum() + 1e-3 * area[material == i].sum()
    return (max(score, key=score.get) if score else None), c


def painted_pixels(uv):
    """Which pixels of a paint picture the triangles of this car use."""
    n, used = SIDE, np.zeros((SIDE, SIDE), bool)
    for t in uv:
        q = (t - np.floor(t.mean(0))) * n
        x0, y0 = np.floor(q.min(0)).astype(int)
        x1, y1 = np.ceil(q.max(0)).astype(int)
        (ax, ay), (bx, by) = q[1] - q[0], q[2] - q[0]
        whole = ax * by - bx * ay
        if x1 - x0 > n or y1 - y0 > n or abs(whole) < 1e-9:
            continue
        y, x = np.mgrid[y0:y1 + 1, x0:x1 + 1]
        a = ((x - q[0, 0]) * by - bx * (y - q[0, 1])) / whole
        b = (ax * (y - q[0, 1]) - (x - q[0, 0]) * ay) / whole
        inside = (a >= 0) & (b >= 0) & (a + b <= 1)
        used[y[inside] % n, x[inside] % n] = True
    return used


def even_spot(lod, chosen, size, picture):
    """An even piece of paint in the picture, large enough for a housing: (u, v, uv per cm)."""
    corners, uv = lod["points"][lod["triangles"][chosen]], lod["uv"][lod["triangles"][chosen]][:, :, :2].astype(float)
    area = areas(corners)
    a, b = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
    flat = np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) / 2
    good = (area > 2) & (flat > 1e-7)
    if not good.any():
        return None
    ratio = (flat / np.maximum(area, 1e-6))[good]
    order = np.argsort(ratio)
    weight = np.cumsum(area[good][order])
    scale = float(np.sqrt(ratio[order][np.searchsorted(weight, weight[-1] / 2)]))
    if picture is None:
        middle = uv[good].mean(1)[area[good].argmax()] % 1
        return middle[0], middle[1], scale
    n, light, used = SIDE, picture, painted_pixels(uv[good])
    if not used.any():
        return None
    normal = np.percentile(light[used], 60)
    for part in (1, .75, .5, .35, .25, .15, .08, .04):          # rather a smaller piece than one with a stripe in it
        window = max(3, int(np.ceil(size * scale * part * n)) | 1)
        if window >= n * .8:
            continue
        mean = functools.partial(uniform_filter, size=window, mode="wrap")
        filled, average = mean(used.astype(float)), mean(light)
        rough = np.sqrt(np.maximum(mean(light * light) - average * average, 0))
        rough = rough + .35 * np.abs(average - normal) + 200 * (1 - filled)
        rough[filled < .97] = 1e9
        y, x = np.unravel_index(rough.argmin(), rough.shape)
        if rough[y, x] < 13 or part <= .08 and rough[y, x] < 1e8:
            return (x + .5) / n, (y + .5) / n, scale * part
    y, x = np.unravel_index(np.where(used, np.abs(light - normal), 1e9).argmin(), used.shape)
    return (x + .5) / n, (y + .5) / n, scale * .02


# ------------------------------------------------------------------ writing
def live_glass(mesh) -> bool:
    """Glass with the material of the phone version gets the live picture."""
    data, done = bytearray(mesh.data), False
    for i, (slot, material) in enumerate(zip(mesh.slot_names, mesh.materials)):
        if material == OLD_GLASS or slot == OLD_GLASS and material not in (GLASS, "MI_TransparentCar"):
            new = mesh.package.import_asset(f"/Game/Common/Materials/{GLASS}", "MaterialInstanceConstant")
            if new not in mesh.export["deps"][1]:
                mesh.export["deps"][1].append(new)
            struct.pack_into("<i", data, mesh.slots + 40 * i, new)
            mesh.materials[i], done = GLASS, True
    mesh.data = mesh.export["data"] = bytes(data)
    return done


def whole_door(mesh, damage) -> bool:
    """One car carries its right mirror on the damaged door, so it is missing on a whole car: move it to the whole door."""
    data = bytearray(mesh.data)
    for lod, counts in zip(mesh.lods, damage.lods):
        triangles, points, weights = lod["triangles"], lod["points"], lod["weights"].copy()
        piece = pieces(points, triangles)
        low, high = boxes(points[triangles], piece)
        found = np.flatnonzero(((low > (85, -70, 23)) & (high < (115, -41, 41))).all(1))
        if len(found) != 1:
            return False
        mine, new, half = piece == found[0], triangles.copy(), weights.shape[1] // 2
        for i, s in enumerate(lod["sections"]):
            rows, here = s["rows"], mine[s["rows"]]
            if not here.any():
                continue
            names = [mesh.bones[b] for b in s["bones"]]
            old = names.index("door_rf_dam") if "door_rf_dam" in names else -1
            own = np.unique(triangles[rows][here])
            others = np.setdiff1d(np.unique(triangles[rows]), own)
            if old < 0 or np.isin(triangles[rows][~here], own).any() or (weights[own, 0] != old).any() or (weights[own, half] != 255).any():
                return False
            if "door_rf_ok" in names:
                weights[own, 0] = names.index("door_rf_ok")
            elif ((weights[others, :half] == old) & (weights[others, half:] > 0)).any():
                return False
            else:                                   # this section does not know the whole door: point its bone there
                struct.pack_into("<H", data, s["bones_at"] + 2 * old, mesh.bones.index("door_rf_ok"))
            whole = (np.arange(len(here)) < counts["NumTrianglesOk"][i]) | here
            new[rows] = np.concatenate([triangles[rows][whole], triangles[rows][~whole]])
            counts["NumTrianglesOk"][i] = int(whole.sum())
        for at, blob in ((lod["weights_at"], weights.tobytes()), (lod["triangles_at"], new.astype(lod["index"]).tobytes())):
            data[at:at + len(blob)] = blob
    mesh.export["data"], damage.export["data"] = bytes(data), damage.bytes()
    return True


def painted(files: tuple, car: str, picture_of) -> tuple | None:
    """(uasset, uexp) of a car with painted housings, or None when there is nothing to do. picture_of(material) gives the
    brightness of its paint picture as an array of SIDE x SIDE, or None."""
    mesh = Mesh(*files)
    if not {GLASS, OLD_GLASS} & {*mesh.materials, *mesh.slot_names}:
        return None
    damage, changed = Damage(mesh.package), False
    if car == "flash" and whole_door(mesh, damage):
        mesh, changed = Mesh(*mesh.package.write()), True
        damage = Damage(mesh.package)
    changed |= live_glass(mesh)
    parts = [housing(lod, mesh.materials) for lod in mesh.lods]
    first, (part, side) = mesh.lods[0], parts[0]
    paint, middle = paint_of(first, mesh.materials, part, car) if part.any() else (None, None)
    if paint is None or (materials_of(first)[part] == paint).all():
        return mesh.package.write() if changed else None
    size = float(np.clip(side + 10, 20, 70))
    spot = even_spot(first, (materials_of(first) == paint) & ~part, size, picture_of(mesh.materials[paint]))
    data, inserts = bytearray(mesh.data), []
    for lod, counts, (part, _) in zip(mesh.lods, damage.lods, parts):
        points, triangles, material, uv = lod["points"], lod["triangles"], materials_of(lod), lod["uv"].copy()
        whole, total = counts["NumTrianglesOk"], counts["NumTriangles"]
        part = part & (material != paint)
        rest = np.unique(triangles[(material == paint) & ~part])
        colour, new, extra = lod["colour"].copy() if "colour" in lod else None, triangles.copy(), []
        if len(total) != len(lod["sections"]):
            raise ue4car.CarError("schadelijst past niet bij de auto")
        for i, s in enumerate(lod["sections"]):
            rows, here = s["rows"], part[s["rows"]]
            if not here.any():
                continue
            mine, ok = triangles[rows], np.arange(len(here)) < whole[i]
            if total[i] != len(here):
                raise ue4car.CarError("schadelijst past niet bij de auto")
            groups = [g for g in (~here, here) if g.any()]
            new[rows] = np.concatenate([mine[g & h] for g in groups for h in (ok, ~ok)])
            own = np.setdiff1d(mine[here], mine[~here])         # points shared with other parts keep their colour
            if spot:
                p = points[own]
                out = np.sign(p[:, 0]) * p[:, 0] - middle[0]
                flat = np.stack([out * .8 + (p[:, 1] - middle[1]) * .6, (middle[2] - p[:, 2]) * .95 + (p[:, 1] - middle[1]) * .3], 1)
                limit = size * spot[2] / 2
                uv[own, :2] = (np.array(spot[:2]) + np.clip(flat * spot[2], -limit, limit)).astype(uv.dtype)
                if len(rest):
                    if uv.shape[1] > 2:
                        uv[own, 2:] = np.median(uv[rest, 2:], 0)
                    if colour is not None:
                        colour[own] = np.median(colour[rest], 0).astype(colour.dtype)
            start = rows.start * 3
            for g in groups:
                n, n_ok, raw = int(g.sum()), int((g & ok).sum()), bytearray(data[s["at"]:s["end"]])
                struct.pack_into("<Hii", raw, 2, paint if g is groups[-1] else s["material"], start, n)
                if g is groups[0]:
                    data[s["at"]:s["end"]] = raw
                    whole[i], total[i] = n_ok, n
                else:
                    extra.append(bytes(raw))
                    whole.append(n_ok)
                    total.append(n)
                start += 3 * n
        blobs = [(lod["triangles_at"], new.astype(lod["index"])), (lod["uv_at"], uv)] + ([(lod["colour_at"], colour)] if colour is not None else [])
        for at, a in blobs:
            data[at:at + a.nbytes] = a.tobytes()
        struct.pack_into("<i", data, lod["count_at"], len(lod["sections"]) + len(extra))
        inserts.append((lod["sections"][-1]["end"], b"".join(extra)))
    for at, blob in reversed(inserts):
        data[at:at] = blob
    mesh.export["data"], damage.export["data"] = bytes(data), damage.bytes()
    return mesh.package.write()


# ------------------------------------------------------------------ all cars
def texture_of(material: str) -> list:
    """Names that the paint picture of a material can have, in small letters."""
    name = re.sub(r"_[0-9A-F]{8}$", "", material.removeprefix("MI_"))
    if re.match("VehicleGrunge|VehicleColor", name):
        name = "vehiclegrunge256"
    return [f"t_{n}_bc".lower() for n in dict.fromkeys((name, name.rsplit("_", 1)[0]))]


def files(read) -> dict:
    """{path: (uasset, uexp)} of every car whose mirrors change. read.paths: {path in small letters: path}."""
    textures = {}
    for low, path in read.paths.items():
        if low.startswith("sanandreas/") and low.endswith("_bc"):
            textures.setdefault(low.rsplit("/", 1)[-1], path)

    @functools.lru_cache(None)
    def picture_of(material):
        path = next((textures[n] for n in texture_of(material) if n in textures), None)
        if not path:
            return None
        _uasset, uexp, ubulk = read(path, True)
        image = ue4tex.decode(uexp, ue4tex.parse(uexp, len(ubulk) if ubulk else None), ubulk).convert("RGB")
        return np.asarray(image.convert("L").resize((SIDE, SIDE), Image.LANCZOS), float)

    out = {}
    for low, path in sorted(read.paths.items()):
        if not low.startswith(FOLDER.lower()) or low.endswith(("_skel", "_physics", "_physicsasset")):
            continue
        got = read(path)
        if GLASS.encode() in got[0] or OLD_GLASS.encode() + b"\0" in got[0]:
            if new := painted(got, low[len(FOLDER):], picture_of):
                out[path] = new
    if not out:
        raise ue4car.CarError("geen auto met spiegels gevonden")
    return out
