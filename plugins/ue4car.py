"""Finish a cooked car for GTA Trilogy DE with what a stock Unreal cannot make: its wheel, glass and damage data.

  - SM_<car>_wheel: the wheel of the mod written into the wheel mesh of the game. The game places and turns it.
  - GTAVehicleUserData (class of the game, module GTABase) in SKR_<car>: which wheel mesh belongs to the car and, for
    every section, how many triangles belong to the undamaged car. The triangles of damaged parts (bones ending in _dam)
    have to be at the end of their section.
  - Windows use the glass materials of the game, so they are transparent and can break.

The layouts were read from SKR_zr350 and SM_zr350_wheel (to the last byte) and follow CUE4Parse where it knows them.
Sizes in centimetres, y mirrored compared to GTA V. Run after plugins/ue4de.py.
"""
from __future__ import annotations

import struct

import numpy as np

from plugins import ue4asset, ue4de, ue4pkg

USER_DATA = "GTAVehicleUserData"
USER_DATA_MODULE = "/Script/GTABase"
PAINT_PARENT = "/Game/Common/Materials/Vehicle/MI_Vehicle_Paint_Base"


class CarError(Exception):
    pass


class _R(ue4pkg._R):
    def bulk(self):
        """(element size, count, bytes) of a bulk array."""
        size, n = self.i32(), self.i32()
        return size, n, self.take(size * n)

    def ints(self, n):
        return struct.unpack(f"<{n}i", self.take(4 * n))


def _class(p, e):
    c = e["class"]
    return p.text(p.imports[-c - 1][5:7]) if c < 0 else ""


def _export(p, cls):
    for i, e in enumerate(p.exports):
        if _class(p, e) == cls:
            return i, e
    raise CarError(f"geen {cls} in het pakket")


def _path(p, index):
    """Package path of an imported asset."""
    outer = p.imports[-index - 1][4]
    return p.text(p.imports[-outer - 1][5:7]) if outer < 0 else ""


# ---------------------------------------------------------------------------------------------- tagged properties
def _nm(p, s):
    return struct.pack("<ii", *p.name(s))


def _tag(p, name, typ, data, extra=b""):
    return _nm(p, name) + _nm(p, typ) + struct.pack("<ii", len(data), 0) + extra + b"\0" + data


def _ints(p, name, values):
    return _tag(p, name, "ArrayProperty", struct.pack(f"<{1 + len(values)}i", len(values), *values), _nm(p, "IntProperty"))


def user_data(p, wheel, damage) -> bytes:
    """Export data of GTAVehicleUserData. wheel = package index or None, damage = per LOD ([undamaged], [all])."""
    out = _tag(p, "WheelMesh", "ObjectProperty", struct.pack("<i", wheel)) if wheel else b""
    body = b"".join(_ints(p, "NumTrianglesOk", ok) + _ints(p, "NumTriangles", total) + _nm(p, "None") for ok, total in damage)
    inner = _tag(p, "SectionDamageData", "StructProperty", body, _nm(p, "DamageInfoContainer") + bytes(16))
    out += _tag(p, "SectionDamageData", "ArrayProperty", struct.pack("<i", len(damage)) + inner, _nm(p, "StructProperty"))
    return out + _nm(p, "None") + struct.pack("<i", 0)


# ---------------------------------------------------------------------------------------------- the car itself
def _order_damage(data, pos, names, colors):
    """(data, [([undamaged], [all]) per LOD]): triangles of _dam bones moved to the end of their section."""
    r = _R(data, pos)
    r.take(34)
    r.take(40 * r.i32())
    bones = []
    for _ in range(r.i32()):
        idx, _num, _parent = r.ints(3)
        bones.append(names[idx].lower())
    r.take(40 * r.i32())
    r.take(12 * r.i32())
    r.take(4)
    out, damage = bytearray(data), []
    for _ in range(r.i32()):
        r.take(10)
        r.take(2 * r.i32())
        sections = []
        for _ in range(r.i32()):
            r.take(4)
            base, tris = r.ints(2)
            r.take(9)
            first = r.i32()
            if r.i32():
                raise CarError("model met stof (cloth): niet ondersteund")
            n = r.i32()
            bmap = struct.unpack(f"<{n}H", r.take(2 * n))
            verts = r.i32()
            r.take(26)
            r.take(4 * r.i32())
            r.take(8 * r.i32())
            r.take(4)
            sections.append((base, tris, first, verts, bmap))
        r.take(2 * r.i32())
        r.take(4 + 2)
        wide = r.take(1)[0]
        at = r.i + 8
        _s, n, raw = r.bulk()
        index = np.frombuffer(raw, "<u4" if wide == 4 else "<u2").copy()
        r.take(8)
        r.bulk()
        r.take(18)
        r.bulk(), r.bulk()
        r.take(22)
        _s, n, raw = r.bulk()
        total = sum(s[3] for s in sections)
        if n % max(total, 1) or n // max(total, 1) != 8:
            raise CarError("gewichten van het model niet herkend")
        first_bone = np.frombuffer(raw, "u1").reshape(-1, 8)
        strongest = first_bone[np.arange(total), first_bone[:, 4:8].argmax(1)]
        r.take(6)
        r.bulk()
        if colors:
            r.take(6)
            if r.i32():
                r.bulk()
        r.take(4)
        ok_list, all_list = [], []
        for base, tris, first, verts, bmap in sections:
            dam = np.array([bones[b].endswith("_dam") for b in bmap] or [False])
            t = index[base:base + tris * 3].reshape(-1, 3)
            broken = dam[strongest[t[:, 0]]]
            index[base:base + tris * 3] = np.concatenate([t[~broken], t[broken]]).reshape(-1)
            ok_list.append(int((~broken).sum()))
            all_list.append(int(tris))
        out[at:at + index.nbytes] = index.tobytes()
        damage.append((ok_list, all_list))
    return bytes(out), damage


def _game_paint(o):
    """Folder of the paint materials of the game (MI_VehicleColor1 ...), from what the original car uses, or None."""
    for m in o.imports:
        name = o.text(m[5:7])
        if m[4] < 0 and o.text(m[2:4]) == "MaterialInstanceConstant" and name.startswith(("MI_VehicleColor", "MI_VehicleGrunge")):
            return o.text(o.imports[-m[4] - 1][5:7]).rsplit("/", 1)[0]
    return None


def finish_car(uasset, uexp, original, wheel_path=None, glass=None, paint=None, fitted=True):
    """(uasset, uexp) of SKR_<car> with user data, damage order and glass.

    paint = {name: 1 or 2}: first and second paint of the game, which the game colours itself (respray shops too).
    fitted = False (bikes): only the materials.

    original = (uasset, uexp) of the car of the game. glass = {name of a material instance in the pak: 'glass',
    'glass_broken' or 'scratch'}: those become the material of the game."""
    p, o = ue4pkg.Package(uasset, uexp), ue4pkg.Package(*original)
    i, e = _export(p, "SkeletalMesh")
    data = e["data"]
    props, pos = ue4de._tags(data, 0, len(data), p.names)
    if any(x[0] == "AssetUserData" for x in props):
        raise CarError("model heeft al gegevens van de game")
    colors = any(n == "bHasVertexColors" and data[tag + 24] for n, _t, _x, tag, _s, _e in props)
    damage = []
    if fitted:
        data, damage = _order_damage(data, pos, p.names, colors)
    folder = _game_paint(o)
    game = {"glass": None, "glass_broken": None, "scratch": None}
    for m in o.imports:
        name = o.text(m[5:7])
        low = name.lower()
        if o.text(m[2:4]).startswith("MaterialInstance") and ("glass" in low or "vehiclescratch" in low) and m[4] < 0:
            key = "scratch" if "scratch" in low else "glass_broken" if "shatter" in low or "cracked" in low else "glass"
            game[key] = game[key] or o.text(o.imports[-m[4] - 1][5:7])
    changed = []
    for m in list(p.imports):
        name = p.text(m[5:7])
        path = game.get((glass or {}).get(name)) if m[4] < 0 and p.text(m[2:4]) == "MaterialInstanceConstant" else None
        if folder and m[4] < 0 and (paint or {}).get(name) in (1, 2):
            path = f"{folder}/MI_VehicleColor{paint[name]}"
        path = path or (game["glass"] if (glass or {}).get(name) == "glass_broken" and m[4] < 0 else None)
        if path:
            m[4] = p.import_index("/Script/CoreUObject", "Package", path)
            m[5:7] = p.name(path.rsplit("/", 1)[-1])
            changed.append(name)
    if not fitted:
        return (*p.write(), {"damage": damage, "glass": changed})
    wheel = p.import_asset(wheel_path, "StaticMesh") if wheel_path else None
    module = p.import_index("/Script/CoreUObject", "Package", USER_DATA_MODULE)
    cls = p.import_index("/Script/CoreUObject", "Class", USER_DATA, module)
    default = p.import_index(USER_DATA_MODULE, USER_DATA, "Default__" + USER_DATA, module)
    blob = user_data(p, wheel, damage)
    p.exports.append({"class": cls, "super": 0, "template": default, "outer": i + 1, "name": p.name(USER_DATA, 1),
                      "flags": 0x9, "forced": (0, 0, 0), "guid": bytes(16), "pkgflags": 0, "tail": (1, 0),
                      "deps": [[], [wheel] if wheel else [], [cls, default], [i + 1]], "first": 0, "counts": (), "data": blob})
    ref = len(p.exports)
    at = pos - 8                                # before 'None'
    e["data"] = data[:at] + _tag(p, "AssetUserData", "ArrayProperty", struct.pack("<ii", 1, ref),
                                 _nm(p, "ObjectProperty")) + data[at:]
    e["deps"][1].append(ref)
    return (*p.write(), {"damage": damage, "glass": changed})


# ---------------------------------------------------------------------------------------------- the wheel
def _packed(v):
    return np.clip(np.rint(v * 127.0), -127, 127).astype(np.int8)


def _wheel_buffers(parts, radius):
    """Vertices and triangles of all parts of the wheel, in Unreal's axes and the radius of the game's wheel."""
    pos, nrm, uv, tri, sections, base = [], [], [], [], [], 0
    for mat in sorted({m.material for m in parts}):
        start = sum(len(t) for t in tri)
        low = base
        for m in (x for x in parts if x.material == mat):
            q = np.asarray(m.positions, dtype=np.float64) * [100.0, -100.0, 100.0]
            t = np.asarray(m.triangles, dtype=np.int64)
            cross = np.cross(q[t[:, 1]] - q[t[:, 0]], q[t[:, 2]] - q[t[:, 0]])
            if m.normals is not None:
                n = np.asarray(m.normals, dtype=np.float64) * [1.0, -1.0, 1.0]
            else:
                n = np.zeros_like(q)
                for c in range(3):
                    np.add.at(n, t[:, c], -cross)
            n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
            if (cross * n[t[:, 0]]).sum() > 0:  # Unreal: the front of a triangle is against the cross product
                t = t[:, ::-1]
            pos.append(q), nrm.append(n), tri.append(t + base)
            uv.append(np.asarray(m.uvs, dtype=np.float64)[:, :2] if m.uvs is not None else np.zeros((len(q), 2)))
            base += len(q)
        sections.append((mat, start * 3, sum(len(t) for t in tri) - start, low, base - 1))
    pos, nrm, uv, tri = np.vstack(pos), np.vstack(nrm), np.vstack(uv), np.vstack(tri)
    pos *= radius / np.hypot(pos[:, 1], pos[:, 2]).max()
    a, b, c = tri.T
    d1, d2, u1, u2 = pos[b] - pos[a], pos[c] - pos[a], uv[b] - uv[a], uv[c] - uv[a]
    det = u1[:, 0] * u2[:, 1] - u2[:, 0] * u1[:, 1]
    k = np.where(np.abs(det) > 1e-12, 1.0 / np.where(np.abs(det) > 1e-12, det, 1.0), 0.0)[:, None]
    tx, ty = (d1 * u2[:, 1:] - d2 * u1[:, 1:]) * k, (d2 * u1[:, :1] - d1 * u2[:, :1]) * k
    t_sum, b_sum = np.zeros_like(pos), np.zeros_like(pos)
    for x in (a, b, c):
        np.add.at(t_sum, x, tx), np.add.at(b_sum, x, ty)
    tan = t_sum - nrm * (t_sum * nrm).sum(1, keepdims=True)
    size = np.linalg.norm(tan, axis=1, keepdims=True)
    spare = np.cross(nrm, np.where(np.abs(nrm[:, :1]) < 0.9, [[1.0, 0, 0]], [[0, 1.0, 0]]))
    tan = np.where(size > 1e-6, tan / np.maximum(size, 1e-9), spare / np.maximum(np.linalg.norm(spare, axis=1, keepdims=True), 1e-9))
    sign = np.where((np.cross(nrm, tan) * b_sum).sum(1) < 0, -127, 127).astype(np.int8)
    frame = np.zeros((len(pos), 8), np.int8)
    frame[:, :3], frame[:, 3], frame[:, 4:7], frame[:, 7] = _packed(tan), 127, _packed(nrm), sign
    return pos.astype("<f4"), frame, uv.astype("<f2"), tri, sections


def _bulk(size, n, raw):
    return struct.pack("<ii", size, n) + raw


def wheel_mesh(original, parts, materials):
    """(uasset, uexp) of the wheel: parts (meshes with their centre at 0, metres) in the wheel mesh of the game.
    materials = {material index: package path of its material instance}."""
    p = ue4pkg.Package(*original)
    _i, e = _export(p, "StaticMesh")
    d = e["data"]
    props, pos = ue4de._tags(d, 0, len(d), p.names)
    r = _R(d, pos)
    r.take(4 + 2 + 4 + 4 + 4 + 16)
    r.take(4 * r.i32())
    lods_at = r.i
    lods = r.i32()
    radius = 0.0
    for _ in range(lods):
        r.take(2)
        ns = r.i32()
        r.take(36 * ns + 4)
        if r.i32() or not r.i32():
            raise CarError("wiel van de game niet herkend")
        r.take(2 + 8)
        _s, _n, raw = r.bulk()
        if not radius:
            q = np.frombuffer(raw, "<f4").reshape(-1, 3)
            radius = float(np.hypot(q[:, 1], q[:, 2]).max())
        r.take(18)
        r.bulk(), r.bulk()
        r.take(6)
        if r.i32():
            r.bulk()
        for _ in range(4):
            r.take(4), r.bulk(), r.take(4)
        for _ in range(ns + 1):
            r.take(4 * r.i32())
            r.take(4 * r.i32() + 4)
        r.take(12)
    if r.take(1)[0] != lods:
        raise CarError("wiel van de game niet herkend")
    strip = r.take(2)
    r.take(4 * lods)
    shared = r.take(28 + 4 + 64)                # bounds, shared lighting, screen sizes
    middle = r.take(len(d) - r.i - 4 - 36)
    if r.i32() != 1 or r.i + 36 != len(d):
        raise CarError("wiel van de game heeft meer dan één materiaal")
    slot = d[r.i:]
    vp, frame, uv, tri, sections = _wheel_buffers(parts, radius)
    n, wide = len(vp), len(vp) > 65535
    index = tri.reshape(-1).astype("<u4" if wide else "<u2").tobytes()
    raw_index = struct.pack("<i", int(wide)) + _bulk(1, len(index), index) + struct.pack("<i", 0)
    none = struct.pack("<i", 0) + _bulk(1, 0, b"") + struct.pack("<i", 0)
    lod = (b"\x01\x08" + struct.pack("<i", len(sections))
           + b"".join(struct.pack("<9i", k, first, count, lo, hi, 1, 1, 0, 1)
                      for k, (_m, first, count, lo, hi) in enumerate(sections))
           + struct.pack("<fii", 0.0, 0, 1) + b"\x01\x08" + struct.pack("<ii", 12, n) + _bulk(12, n, vp.tobytes())
           + b"\x01\x00" + struct.pack("<4i", 1, n, 0, 0) + _bulk(8, n, frame.tobytes()) + _bulk(4, n, uv.tobytes())
           + b"\x01\x00" + struct.pack("<ii", 0, 0) + raw_index + none + raw_index + none
           + bytes(12) * (len(sections) + 1)
           + struct.pack("<3i", 24 * n + 2 * len(index), len(index), 0))
    refs = []
    for k, (mat, *_rest) in enumerate(sections):
        if mat not in materials:
            raise CarError("materiaal van het wiel ontbreekt")
        refs.append(p.import_asset(materials[mat], "MaterialInstanceConstant"))
    old = struct.unpack_from("<i", slot)[0]
    tail = lod_tail = struct.pack("<i", 1) + lod + b"\x01" + strip + bytes(4) + shared + middle
    tail = lod_tail + struct.pack("<i", len(refs)) + b"".join(struct.pack("<i", x) + slot[4:] for x in refs)
    head = bytearray()
    done = 0
    for name, _typ, _extra, tag, s, end in props:
        if name != "StaticMaterials":
            continue
        inner = s + 4
        one = d[inner + 49:end]
        ref = struct.pack("<i", old)
        field = next((x for x in ue4de._tags(one, 0, len(one), p.names)[0] if x[0] == "MaterialInterface"), None)
        if struct.unpack_from("<i", d, s)[0] != 1 or field is None or one[field[4]:field[5]] != ref:
            raise CarError("materialen van het wiel niet herkend")
        body = b"".join(one[:field[4]] + struct.pack("<i", x) + one[field[5]:] for x in refs)
        new = struct.pack("<i", len(refs)) + d[inner:inner + 16] + struct.pack("<i", len(body)) + d[inner + 20:inner + 49] + body
        head += d[done:tag + 16] + struct.pack("<i", len(new)) + d[tag + 20:s] + new
        done = end
    if not done:
        raise CarError("materialen van het wiel niet herkend")
    e["data"] = bytes(head) + d[done:lods_at] + tail
    for deps in e["deps"]:
        if old in deps:
            k = deps.index(old)
            deps[k:k + 1] = refs
    return (*p.write(), {"radius": radius, "vertices": n, "triangles": len(tri), "sections": len(sections)})


# ---------------------------------------------------------------------------------------------- the whole pak
def save_wheel(path, parts):
    """Keep the wheel of a cook kit until its pak is installed."""
    arrays = {"count": np.array(len(parts))}
    for i, m in enumerate(parts):
        arrays[f"p{i}"], arrays[f"t{i}"] = np.asarray(m.positions, np.float32), np.asarray(m.triangles, np.int32)
        arrays[f"m{i}"] = np.array(m.material)
        if m.normals is not None:
            arrays[f"n{i}"] = np.asarray(m.normals, np.float32)
        if m.uvs is not None:
            arrays[f"u{i}"] = np.asarray(m.uvs, np.float32)
    np.savez_compressed(path, **arrays)


def load_wheel(path):
    from plugins.gta5.drawable import Mesh
    with np.load(path, allow_pickle=False) as z:
        return [Mesh(z[f"p{i}"], z[f"n{i}"] if f"n{i}" in z else None, z[f"u{i}"] if f"u{i}" in z else None, None,
                     z[f"t{i}"], None, int(z[f"m{i}"]), "wheel") for i in range(int(z["count"]))]


def wheel_of(original):
    """Package path of the wheel mesh of a car of the game (/Game/...), or None."""
    p = ue4pkg.Package(*original)
    for e in p.exports:
        if _class(p, e) != USER_DATA:
            continue
        for name, _t, _x, _g, s, _e in ue4de._tags(e["data"], 0, len(e["data"]), p.names)[0]:
            if name == "WheelMesh":
                ref = struct.unpack_from("<i", e["data"], s)[0]
                return _path(p, ref) if ref < 0 else None
    return None


def finish_pak(src, dst, cfg, wheel, read) -> dict:
    """Write pak src as dst with the finished car. cfg = vehicle.json of the kit, wheel = parts or [], read(path) gives
    a file from the base pak of the game. Returns what was done."""
    from plugins import ue4pak
    disk = lambda asset: "Gameface/Content/" + asset[len("/Game/"):]      # noqa: E731
    mesh = disk(cfg["content_dir"] + "/" + cfg["mesh"])
    original = read(mesh + ".uasset"), read(mesh + ".uexp")
    wheel_path = wheel_of(original)
    with open(src, "rb") as h:
        p = ue4pak.Pak(h)
        paths = {e.path.lower(): e.path for e in p.entries.values()}
        key = mesh.lower()
        if key + ".uasset" not in paths:
            raise CarError("het model staat niet in de gecookte pak")
        new = {}
        a, b, info = finish_car(p.read(mesh + ".uasset"), p.read(mesh + ".uexp", ue4de.READ_LIMIT), original,
                                wheel_path, cfg.get("glass"), cfg.get("paint") if cfg.get("paint_mode") == "game" else None,
                                cfg.get("fitted", True))
        new[paths[key + ".uasset"]], new[paths[key + ".uexp"]] = a, b
        if cfg.get("paint_mode") == "fixed":    # own colour, with the gloss of the paint of the game
            for mat in cfg.get("paint") or {}:
                k = disk(f"{cfg['material_dir']}/{mat}").lower()
                if k + ".uasset" in paths:
                    q = ue4pkg.Package(p.read(paths[k + ".uasset"]), p.read(paths[k + ".uexp"]))
                    for m in q.imports:
                        if m[4] < 0 and q.text(m[5:7]) == "MI_Env_Base":
                            m[4] = q.import_index("/Script/CoreUObject", "Package", PAINT_PARENT)
                            m[5:7] = q.name(PAINT_PARENT.rsplit("/", 1)[-1])
                    new[paths[k + ".uasset"]], new[paths[k + ".uexp"]] = q.write()
        if wheel and wheel_path:
            names = {m["name"] for m in cfg["materials"]}
            mats = {m.material: f"{cfg['material_dir']}/MI_mat_{m.material:02d}" for m in wheel
                    if f"mat_{m.material:02d}" in names}
            w = disk(wheel_path)
            a, b, info["wheel"] = wheel_mesh((read(w + ".uasset"), read(w + ".uexp")), wheel, mats)
            new[w + ".uasset"], new[w + ".uexp"] = a, b
        if cfg.get("seats"):                    # trucks: the driver sits in the cab of the new model
            k = disk(cfg["content_dir"] + "/" + cfg["skeleton"])
            a, b, info["seats"] = ue4asset.move_sockets(read(k + ".uasset"), read(k + ".uexp"), cfg["seats"])
            if info["seats"]:
                new[k + ".uasset"], new[k + ".uexp"] = a, b
        files = {q: new[q] if q in new else (lambda q=q: p.read(q, ue4de.READ_LIMIT)) for q in paths.values()}
        files.update(new)
        with open(dst, "wb") as out:
            ue4pak.write_pak(files, out)
    return info
