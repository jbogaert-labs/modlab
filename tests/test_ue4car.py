"""Test for plugins/ue4pkg.py, plugins/ue4car.py and plugins/gta5/carfit.py: headers, car fit, wheel and damage order.
All data is generated here; the byte layouts were checked by hand against the game's own files.

    python tests/test_ue4car.py"""
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plugins import ue4car, ue4pkg  # noqa: E402
from plugins.gta5 import carfit, drawable  # noqa: E402

fails = []


def check(cond, name):
    print(("OK   " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


# ------------------------------------------------------------------------------------------------ package header


def make_package(cls="SkeletalMesh", data=b"\0" * 12):
    """Smallest cooked package: written with the writer, read back with the reader."""
    p = object.__new__(ue4pkg.Package)
    p._versions = struct.pack("<4i", -7, 0, 0, 0)
    p._folder, p.flags, p.guid = "None", 0x80000000, bytes(16)
    p._generations, p._engine = [(1, 1)], [(bytes(10), ""), (bytes(10), "")]
    p._compression = p._source = p._world = bytes(4)
    p._chunks, p._after, p._registry, p._raw_depends = [], b"", bytes(4), bytes(4)
    p._pc, p._uexp_tail = 0, b"\xc1\x83\x2a\x9e"
    p.names, p._hash, p.imports, p.exports = [], [], [], []
    c = p.import_index("/Script/CoreUObject", "Class", cls, p.import_index("/Script/CoreUObject", "Package", "/Script/Engine"))
    p.exports.append({"class": c, "super": 0, "template": 0, "outer": 0, "name": p.name("X"), "flags": 3,
                      "forced": (0, 0, 0), "guid": bytes(16), "pkgflags": 0, "tail": (1, 1), "deps": [[], [], [c], []],
                      "first": 0, "counts": (), "data": data})
    return p


a, b = make_package().write()
p = ue4pkg.Package(a, b)
check(p.write() == (a, b), "package: reading and writing gives the same bytes")
ref = p.import_asset("/Game/Cars/SM_wheel", "StaticMesh")
check(p.import_asset("/Game/Cars/SM_wheel", "StaticMesh") == ref, "package: an existing import is reused")
q = ue4pkg.Package(*p.write())
check(ue4car._path(q, ref) == "/Game/Cars/SM_wheel" and q.exports[0]["deps"] == p.exports[0]["deps"],
      "package: added import and dependencies survive")
try:
    ue4pkg.Package(a[:-4], b)
    check(False, "package: truncated header refused")
except ue4pkg.PackageError:
    check(True, "package: truncated header refused")

game = make_package()
game.import_asset("/Game/SA/Base/MI_VehicleGrunge1", "MaterialInstanceConstant")
check(ue4car._game_paint(game) == "/Game/SA/Base" and ue4car._game_paint(make_package()) is None,
      "paint: the folder of the game's paint comes from the original car")

# ------------------------------------------------------------------------------------------------ car fit
IDENT = {"rotation": [0.0, 0.0, 0.0, 1.0], "scale": [1.0, 1.0, 1.0]}
BONES = [{"name": n, "parent": pa, "translation": t, **IDENT} for n, pa, t in (
    ("chassis_dummy", -1, [0, 0, 0]), ("chassis", 0, [0, 0, 0]), ("door_lf", 0, [-120.0, -70.0, 10.0]),
    ("door_lf_ok", 2, [0, 0, 0]), ("win_lf_ok", 3, [0, 0, 0]), ("door_lf_dam", 2, [0, 0, 0]), ("win_lf_dam", 5, [0, 0, 0]))]
SOCKETS = [{"name": n, "bone": "chassis", "location": v} for n, v in (
    ("wheel_lf", [-100.0, -170.0, -30.0]), ("wheel_rf", [100.0, -170.0, -30.0]), ("wheel_lb", [-100.0, 160.0, -30.0]),
    ("wheel_rb", [100.0, 160.0, -30.0]), ("ped_frontseat", [55.0, 20.0, -16.0]))]


def bone(i, name, parent, pos):
    x = drawable.Bone(i, name, parent, 0, pos, (0, 0, 0, 1), (1, 1, 1))
    x.matrix = np.eye(4)
    x.matrix[:3, 3] = pos
    return x


def box(centre, size, material, part):
    c = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float) * size + centre
    t = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4],
                  [1, 5, 7], [1, 7, 3]])
    n = c - centre
    return drawable.Mesh(c.astype(np.float32), (n / np.linalg.norm(n, axis=1)[:, None]).astype(np.float32),
                         np.random.default_rng(1).random((8, 2)), None, t, None, material, part)


class Mat:
    textures, params, shader_hash, shader = {}, {}, 0, "x"

    def __init__(self, index, kind):
        self.index, self.kind = index, kind


m = drawable.Model("car")
m.materials = [Mat(0, "paint"), Mat(1, "glass"), Mat(2, "tire")]
m.bones = [bone(0, "chassis", -1, (0, 0, 0)), bone(1, "door_dside_f", 0, (-0.8, 0.4, 0)), bone(2, "window_lf", 1, (-0.8, 0.4, 0)),
           bone(3, "misc_f", 1, (0, 0, 0)), *(bone(4 + i, n, 0, v) for i, (n, v) in enumerate((
               ("wheel_lf", (-0.8, 1.36, -0.2)), ("wheel_rf", (0.8, 1.36, -0.2)), ("wheel_lr", (-0.8, -1.28, -0.2)),
               ("wheel_rr", (0.8, -1.28, -0.2)))))]
m.meshes = [box((0, 0, 0), (0.7, 1.8, 0.4), 0, "chassis"), box((-0.8, 0, 0), (0.03, 0.5, 0.3), 0, "door_dside_f"),
            box((-0.8, 0, 0.4), (0.01, 0.4, 0.1), 1, "window_lf"), box((-0.85, 0, 0), (0.02, 0.1, 0.1), 0, "misc_f"),
            box((0.8, 1.36, -0.2), (0.1, 0.3, 0.3), 2, "wheel_rf"), box((-0.8, 1.36, -0.2), (0.1, 0.3, 0.3), 2, "wheel_lf")]
f = carfit.fit(m, BONES, SOCKETS)
check(abs(f["scale"] - 1.25) < 1e-6 and np.allclose(f["offset"], [0, 0.0, -0.05]), "fit: size and place follow the wheels")
parts = {x.part for x in f["model"].meshes}
check(parts == {"chassis", "door_lf_ok", "door_lf_dam", "win_lf_ok", "win_lf_dam"} and f["mapped"]["misc_f"] == "door_lf_ok",
      "fit: doors and windows on their own bones, with a damaged twin; no wheels in the body")
check({x.material for x in f["model"].meshes if x.part == "win_lf_dam"} == {3} and f["model"].materials[3].kind == "glass_broken",
      "fit: the damaged window gets broken glass")
check(np.allclose(f["rig"]["bones"][3]["pos"], [-1.2, 0.7, 0.1]), "fit: bones where the game has them")
w = np.vstack([x.positions for x in f["wheel"]])
check(len(f["wheel"]) == 1 and np.allclose(w.max(0), [0.125, 0.375, 0.375]) and np.allclose(w.min(0), [-0.125, -0.375, -0.375]),
      "fit: one wheel, centred and scaled")
check(carfit.fit(m, BONES, SOCKETS[4:]) is None, "fit: a target without wheel sockets (bike) is left alone")
import copy  # noqa: E402
m2 = copy.copy(m)
m.bones = m.bones[:-1]
try:
    carfit.fit(m, BONES, SOCKETS)
    check(False, "fit: a model without four wheels is refused")
except ValueError:
    check(True, "fit: a model without four wheels is refused")

f2 = carfit.fit(m2, BONES, SOCKETS, scratches=True)
part = lambda g, n: np.vstack([x.positions for x in g["model"].meshes if x.part == n])  # noqa: E731
ok, dam = part(f, "door_lf_ok"), part(f, "door_lf_dam")
far = np.array([np.linalg.norm(ok - q, axis=1).min() for q in dam])
check(len(dam) > len(ok) and 0.03 < far.max() < 0.5, "damage: large panels are split and get dents of centimetres")
nrm = np.vstack([x.normals for x in f["model"].meshes if x.part == "door_lf_dam"])
check(np.allclose(np.linalg.norm(nrm, axis=1), 1.0, atol=1e-5) and np.allclose(part(carfit.fit(m2, BONES, SOCKETS), "door_lf_dam"), dam),
      "damage: normals follow the dents; the same car always gets the same dents")
kinds = [f2["model"].materials[x.material].kind for x in f2["model"].meshes if x.part.endswith("_dam")]
check("scratch" in kinds and all(x.kind != "scratch" for x in f["model"].materials), "damage: scratches only when the game has them")
p1, n1, u1, t1 = carfit._refine(np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0.0]]), np.tile([0, 0, 1.0], (3, 1)), np.zeros((3, 2)), np.array([[0, 1, 2]]))
area = np.linalg.norm(np.cross(p1[t1[:, 1]] - p1[t1[:, 0]], p1[t1[:, 2]] - p1[t1[:, 0]]), axis=1).sum() / 2
check(abs(area - 0.5) < 1e-9 and (np.cross(p1[t1[:, 1]] - p1[t1[:, 0]], p1[t1[:, 2]] - p1[t1[:, 0]])[:, 2] > 0).all(),
      "damage: splitting keeps the surface and the direction of the triangles")

glassy = BONES + [{"name": "windscreen_ok", "parent": 0, "translation": [0, 0, 0], **IDENT},
                  {"name": "windscreen_dam", "parent": 0, "translation": [0, 0, 0], **IDENT}]
f3 = carfit.fit(m2, glassy, SOCKETS)
n_ok, n_dam = part(f3, "windscreen_ok"), part(f3, "windscreen_dam")
check(n_ok[:, 1].max() > 2.2 and n_dam[:, 1].max() < n_ok[:, 1].max() - 0.1, "nose: pushed in when the windscreen breaks")
check(part(f, "chassis")[:, 1].max() > 2.2 and "windscreen_ok" not in {x.part for x in f["model"].meshes},
      "nose: stays on the body when the car has no windscreen bones")
m4 = copy.copy(m2)
m4.materials = [*m2.materials, Mat(3, "plate"), Mat(4, "other")]
m4.bones = m2.bones + [bone(8, "extra_1", 0, (0, 0, 0)), bone(9, "extra_2", 0, (0, 0, 0))]
m4.meshes = m2.meshes + [box((0, 1.8, 0), (0.2, 0.01, 0.1), 3, "extra_1"), box((0, 1.8, 0), (0.2, 0.01, 0.1), 4, "extra_2"),
                         box((0, -1.8, 0), (0.2, 0.01, 0.1), 3, "chassis")]
left, swap = carfit._single_plates(m4)
check([x.part for x in left].count("extra_1") == 0 and [x.part for x in left].count("extra_2") == 1 and swap == {3: 4},
      "plates: of two on the same spot one stays; its picture goes on the other plates")

# ------------------------------------------------------------------------------------------------ wheel buffers
pos, frame, uv, tri, sections = ue4car._wheel_buffers(f["wheel"], 38.0)
cross = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
check(abs(np.hypot(pos[:, 1], pos[:, 2]).max() - 38.0) < 1e-3 and sections == [(2, 0, 12, 0, 7)], "wheel: radius of the game, one section")
check(((cross * frame[tri[:, 0], 4:7]).sum(1) <= 0).all() and (np.abs(frame[:, 3]) == 127).all() and (np.abs(frame[:, 7]) == 127).all(),
      "wheel: triangles face outwards the way Unreal expects")
with tempfile.TemporaryDirectory() as d:
    ue4car.save_wheel(Path(d) / "w.npz", f["wheel"])
    back = ue4car.load_wheel(Path(d) / "w.npz")
    check(len(back) == 1 and back[0].material == 2 and np.allclose(back[0].positions, f["wheel"][0].positions), "wheel: saved and loaded")

# ------------------------------------------------------------------------------------------------ damage order
i32 = lambda *v: struct.pack(f"<{len(v)}i", *v)  # noqa: E731
names = ["chassis", "door_ok", "door_dam"]
tris = [(0, 1, 2), (3, 4, 5), (6, 7, 8)]         # bones: chassis, door_dam, door_ok
weights = b"".join(bytes([k, 0, 0, 0, 255, 0, 0, 0]) * 3 for k in (0, 2, 1))
stream = (b"\1\0" + b"\2" + i32(2, 9) + struct.pack("<9H", *sum(tris, ())) + i32(12, 9, 12, 9) + bytes(108)
          + b"\1\0" + i32(1, 9, 0, 0) + i32(8, 9) + bytes(72) + i32(4, 9) + bytes(36)
          + b"\1\0" + i32(0, 4, 36, 9, 0) + i32(1, 72) + weights + b"\1\0" + i32(0, 4, 0) + i32(0))
section = (b"\1\0" + struct.pack("<HI", 0, 0) + i32(3, 0) + b"\1" + i32(1, 0, 0, 3) + struct.pack("<3H", 0, 1, 2) + i32(9, 1)
           + struct.pack("<h", -1) + bytes(16) + i32(-1) + i32(0, 0, 0))
mesh = (i32(0) + b"\1\0" + bytes(28) + i32(0) + i32(3) + b"".join(i32(k, 0, k - 1) for k in range(3)) + i32(3) + bytes(120)
        + i32(0) + i32(1, 1) + b"\1\0" + i32(0, 1) + i32(0) + i32(1) + section + i32(0) + i32(len(stream)) + stream)
out, damage = ue4car._order_damage(mesh, 0, names, False)
check(damage == [([2], [3])] and struct.pack("<9H", 0, 1, 2, 6, 7, 8, 3, 4, 5) in out and len(out) == len(mesh),
      "damage: triangles of _dam bones go to the end of the section and are counted")

# trucks: two axles on a target with three
long = [dict(s, location=list(s["location"])) for s in SOCKETS]
rear = {s["name"]: s["location"] for s in long}
for side in ("l", "r"):
    mid = list(rear[f"wheel_{side}b"])
    long.append({"name": f"wheel_{side}m", "bone": "chassis", "location": list(mid)})
    rear[f"wheel_{side}b"][1] += 140.0
long.append({"name": "driver_frontseat", "bone": "chassis", "location": [0.0, 0.0, 0.0]})
tr = carfit.Truck(m2, carfit.wheel_sockets(long), carfit.middle_axle(long))
ax = carfit._axles(m2)
check(abs(tr((ax["wheel_lf"] + ax["wheel_rf"]) / 2)[1] + (rear["wheel_lf"][1] + rear["wheel_rf"][1]) / 200) < 1e-6
      and abs(tr((ax["wheel_lr"] + ax["wheel_rr"]) / 2)[1] + (rear["wheel_lb"][1] - 140.0) / 100) < 1e-6,
      "truck: front and rear axle land on the first and second axle of the target")
ys = tr(np.stack([np.zeros(200), np.linspace(-6, 6, 200), np.zeros(200)], axis=1))[:, 1]
check((np.diff(ys) > 0).all(), "truck: nothing folds over when the frame is made longer")
ft = carfit.fit(m2, BONES, long)
check(ft is not None and "seats" in ft and carfit.fit(m2, BONES, SOCKETS)["seats"] == {}, "truck: seats only move on trucks")


print("\n" + (f"{len(fails)} FAILED" if fails else "ALL OK"))
sys.exit(1 if fails else 0)
