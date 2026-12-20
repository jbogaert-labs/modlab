"""Fit a GTA V car onto a car of GTA Trilogy DE: size, doors, separate wheels and damaged parts.

How cars work in the Definitive Edition (read from the cooked SKR_zr350, SKR_zr350_skel and SM_zr350_wheel):
  - Cars are larger than in GTA V (ZR-350 against a Mazda RX-7: 1.37 times). Seats, doors and wheels have fixed places
    in the skeleton of the game, so the model is scaled and moved until its wheels are where the game puts them.
  - The skeleton has no wheel bones but sockets (wheel_lf, wheel_rf, wheel_lb, wheel_rb). The wheel itself is a static
    mesh that the game places and turns four times: centred, outside towards +x.
  - Parts that can break come in pairs: door_lf > door_lf_ok and door_lf_dam. Triangles of damaged parts are at the end
    of every section and the game draws them once the car is damaged (plugins/ue4car.py).

GTA V: x right, y forward, z up, metres. Unreal: y the other way around, centimetres.
"""
from __future__ import annotations

import numpy as np

# GTA V bone -> part of the Definitive Edition (without _ok/_dam); the first name the target car has wins
PARTS = {
    "door_dside_f": ("door_lf",), "door_pside_f": ("door_rf",), "door_dside_r": ("door_lr",), "door_pside_r": ("door_rr",),
    "window_lf": ("win_lf", "door_lf"), "window_rf": ("win_rf", "door_rf"),
    "window_lr": ("win_lr", "door_lr"), "window_rr": ("win_rr", "door_rr"),
    "bonnet": ("bonnet",), "boot": ("boot",), "bumper_f": ("bump_front",), "bumper_r": ("bump_rear",),
    "wing_lf": ("wing_lf",), "wing_rf": ("wing_rf",), "windscreen": ("windscreen",), "chassis": ("chassis", "chassis_dummy"),
    "bodyshell": ("chassis", "chassis_dummy"),
}
WHEELS = {"wheel_lf": "wheel_lf", "wheel_rf": "wheel_rf", "wheel_lr": "wheel_lb", "wheel_rr": "wheel_rb"}
INSIDE = ("engine", "seat", "steering")        # parts that keep their shape in a crash
GLASS_BROKEN = "glass_broken"
SCRATCH = "scratch"


def wheel_sockets(sockets) -> dict | None:
    """{socket: location} of the four wheels, or None when this is not a car (bikes have wheel bones)."""
    out = {s["name"].lower(): np.asarray(s["location"], dtype=np.float64) for s in sockets or []}
    out = {k: out[k] for k in WHEELS.values() if k in out}
    return out if len(out) == 4 else None


def _world(bones):
    """Position (Unreal, cm) of every bone of the target, rest rotations included."""
    mats = []
    for b in bones:
        x, y, z, w = b["rotation"]
        m = np.eye(4)
        m[:3, :3] = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                              [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                              [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]) * np.asarray(b["scale"])
        m[:3, 3] = b["translation"]
        mats.append(m if b["parent"] < 0 else mats[b["parent"]] @ m)
    return [m[:3, 3] for m in mats]


def _flip(p):
    """Unreal cm <-> GTA V metres share this mirror of y."""
    return np.asarray(p, dtype=np.float64) * [1.0, -1.0, 1.0]


def middle_axle(sockets) -> list | None:
    """Sockets of the axle in front of the rear one (trucks with three axles), or None."""
    out = {s["name"].lower(): np.asarray(s["location"], dtype=np.float64) for s in sockets or []}
    return [out["wheel_lm"], out["wheel_rm"]] if "wheel_lm" in out and "wheel_rm" in out else None


class Truck:
    """Places a truck with two axles on a target with three. One scale for all directions makes the cab far too big, so
    the size follows the width between the wheels and only the open frame behind the cab is made longer. The rear axle
    lands on the middle axle of the target; the tail is made long enough to cover the last one."""
    CAB, ARCH, TAIL = 0.35, 0.62, 0.35          # share of the wheelbase that is cab, metres around an axle, metres

    def __init__(self, model, wheels, middle):
        have = _axles(model)
        dst = {k: _flip(v) / 100.0 for k, v in wheels.items()}
        front = (have["wheel_lf"] + have["wheel_rf"]) / 2
        rear = (have["wheel_lr"] + have["wheel_rr"]) / 2
        to = (dst["wheel_lf"] + dst["wheel_rf"]) / 2
        mid = sum(_flip(v) / 100.0 for v in middle) / 2
        last = (dst["wheel_lb"] + dst["wheel_rb"]) / 2
        base = front[1] - rear[1]
        if base <= 1.0:
            raise ValueError("de wielen passen niet op de doelauto (schaal 0.00)")
        long = (to[1] - mid[1]) / base
        track = abs(dst["wheel_rf"][0] - dst["wheel_lf"][0]) / abs(have["wheel_rf"][0] - have["wheel_lf"][0])
        self.scale = float(min(max(track, 0.75 * long), long))
        if not 0.5 < self.scale < 3.0:
            raise ValueError(f"de wielen passen niet op de doelauto (schaal {self.scale:.2f})")
        self.offset = to - self.scale * front
        self.offset[2] = to[2] - self.scale * (front[2] + rear[2]) / 2
        tail = min(float(np.asarray(m.positions)[:, 1].min()) for m in model.meshes if len(m.positions))
        arch = min(self.ARCH, 0.25 * base)
        s, at = self.scale, lambda y: self.scale * y + self.offset[1]      # noqa: E731
        shift = mid[1] - at(rear[1])
        x = [front[1], front[1] - self.CAB * base, rear[1] + arch, rear[1] - arch]
        y = [at(x[0]), at(x[1]), at(x[2]) + shift, at(x[3]) + shift]
        if tail < x[3] - 0.05:
            x.append(tail)
            y.append(min(at(tail) + shift, last[1] - self.TAIL * s))
        self.x, self.y = np.array(x[::-1]), np.array(y[::-1])

    def __call__(self, p):
        p = np.asarray(p, dtype=np.float64)
        q = p * self.scale + self.offset
        y = p[..., 1]
        inside = np.interp(y, self.x, self.y)
        inside = np.where(y < self.x[0], self.y[0] + (y - self.x[0]) * self.scale, inside)
        q[..., 1] = np.where(y > self.x[-1], q[..., 1], inside)
        return q


def _axles(model) -> dict:
    have = {}
    for b in model.bones:
        if b.name in WHEELS and b.matrix is not None:
            have[b.name] = np.asarray(b.matrix, dtype=np.float64)[:3, 3]
    if len(have) != 4:
        raise ValueError("het model heeft geen vier wielen (wheel_lf, wheel_rf, wheel_lr, wheel_rr)")
    return have


def seats(model, place, sockets) -> dict:
    """{socket: new location (cm)} for the seats of a truck: the cab of the model is not where the game has its own."""
    by = {b.name: np.asarray(b.matrix, dtype=np.float64)[:3, 3] for b in model.bones if b.matrix is not None}
    out = {}
    for s in sockets or []:
        name = s["name"].lower()
        if name not in ("driver_frontseat", "ped_frontseat"):
            continue
        # ped_frontseat is the passenger side; the game mirrors it for a driver without a socket of its own
        bone = by.get("seat_dside_f" if name.startswith("driver") else "seat_pside_f")
        if bone is None:
            continue
        x, y, z = _flip(place(bone)) * 100.0
        out[s["name"]] = [float(x), float(y) + 3.0, float(z) + 5.0]        # as measured on cars of the game
    return out


def placement(model, wheels) -> tuple:
    """(scale, offset in metres) that puts the wheels of the model on the wheel sockets of the target."""
    have = _axles(model)
    src = np.array([have[k] for k in WHEELS])
    dst = np.array([_flip(wheels[v]) / 100.0 for v in WHEELS.values()])
    a, b = src - src.mean(0), dst - dst.mean(0)
    scale = float((a * b).sum() / (a * a).sum())
    if not 0.5 < scale < 3.0:
        raise ValueError(f"de wielen passen niet op de doelauto (schaal {scale:.2f})")
    return scale, dst.mean(0) - scale * src.mean(0)


class Dent:
    """How one part of the car is crushed: a smooth shift of every point, so panels and their edges stay together.

    The sizes follow the damaged parts of the game (SKR_zr350, SKR_infernus): most points move 3 to 12 cm, the worst
    ones 20 to 30 cm. The same part always gets the same dents."""

    def __init__(self, base, points, start=None):
        self.base, self.lo, self.hi = base, points.min(0), points.max(0)
        self.size = np.maximum(self.hi - self.lo, 1e-3)
        rng = np.random.default_rng(sum(base.encode()))
        flat = base.startswith(("bonnet", "boot"))
        self.start = start                      # nose: no shift behind this y, so it joins the rest of the body
        self.axis = 2 if flat else 1 if base.startswith(("bump", "nose")) else 0
        middle = points.mean(0)[self.axis]
        self.side = 1.0 if flat else (1.0 if middle >= 0 else -1.0)         # outwards
        deep = {2: 0.11, 1: 0.16, 0: 0.12}[self.axis]
        points = points[points[:, 1] > self.hi[1] - 0.35] if start is not None else points
        spots = points[rng.choice(len(points), size=3, replace=len(points) < 3)]
        self.dents = [(c, r, deep * k) for c, r, k in zip(spots, (0.34, 0.26, 0.20), (1.0, 0.8, 0.6))]
        self.waves = [(v / np.linalg.norm(v) * k, rng.uniform(0, 6.28), a)
                      for v, k, a in zip(rng.normal(size=(3, 3)), (14.0, 23.0, 37.0), (0.009, 0.008, 0.005))]

    def __call__(self, p):
        out = np.zeros_like(p)
        a, t = self.axis, np.clip((p - self.lo) / self.size, 0.0, 1.0)
        for c, r, depth in self.dents:
            d = np.linalg.norm(np.delete(p - c, a, axis=1), axis=1)
            out[:, a] -= self.side * depth * np.exp(-(d / r) ** 2)
        for v, phase, amp in self.waves:
            out[:, a] += amp * np.sin(p @ v + phase)
        if a == 2:                              # bonnet, boot: folded up in the middle
            fold = 1.0 - np.abs(2.0 * t[:, 1] - 1.0)
            out[:, 2] += 0.20 * fold ** 1.5
            out[:, 1] -= 0.05 * (t[:, 1] - 0.5)
        elif self.start is not None:            # nose: pushed in, most at one corner
            out[:, 1] -= 0.16 + 0.20 * t[:, 0] ** 1.5
            out[:, 2] -= 0.05 * t[:, 0]
            k = np.clip((p[:, 1] - self.start) / max(self.hi[1] - self.start, 1e-3), 0.0, 1.0)
            out *= (k * k * (3.0 - 2.0 * k))[:, None]
        elif a == 1:                            # bumper: hangs down at one end
            out[:, 2] -= 0.13 * t[:, 0] ** 1.5
            out[:, 1] += self.side * 0.10 * t[:, 0] ** 2
        else:                                   # door, wing: the free edge (at the back) stands out
            out[:, 0] += self.side * 0.09 * (1.0 - t[:, 1]) ** 2
        return out

    def normals(self, p, n):
        """Normals after the dent, from the slope of the shift."""
        h, jac = 0.004, np.zeros((len(p), 3, 3))
        for k in range(3):
            e = np.zeros(3)
            e[k] = h
            jac[:, :, k] = (self(p + e) - self(p - e)) / (2 * h)
        jac += np.eye(3)
        out = np.linalg.solve(np.transpose(jac, (0, 2, 1)) + 1e-9 * np.eye(3), n[:, :, None])[:, :, 0]
        return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)


def _refine(p, n, uv, tri, longest=0.09, most=24000):
    """Split triangles until no edge is longer than 'longest' (metres); large flat panels cannot bend otherwise.
    Only the length of an edge decides, so parts that share an edge stay closed."""
    for _ in range(6):
        edges = np.sort(np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), axis=1)
        long = np.linalg.norm(p[edges[:, 0]] - p[edges[:, 1]], axis=1) > longest
        if not long.any() or len(tri) > most:
            break
        uniq, back = np.unique(edges[long], axis=0, return_inverse=True)
        mid = np.full(len(edges), -1)
        mid[long] = len(p) + back.reshape(-1)
        a, b = uniq.T
        p = np.vstack([p, (p[a] + p[b]) / 2])
        m = n[a] + n[b]
        n = np.vstack([n, m / np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-9)])
        uv = np.vstack([uv, (uv[a] + uv[b]) / 2])
        ab, bc, ca = mid.reshape(3, -1)
        out = []
        for (x, y, z), i, j, k in zip(tri, ab, bc, ca):
            if i < 0 and j < 0 and k < 0:
                out.append((x, y, z))
            elif i >= 0 and j >= 0 and k >= 0:
                out += [(x, i, k), (i, y, j), (k, j, z), (i, j, k)]
            else:                               # one or two edges: a fan around the corners
                ring = [v for v in (x, i, y, j, z, k) if v >= 0]
                start = next(q for q, v in enumerate(ring) if v in (i, j, k) and v >= 0)
                ring = ring[start:] + ring[:start]
                out += [(ring[0], ring[q], ring[q + 1]) for q in range(1, len(ring) - 1)]
        tri = np.array(out, dtype=np.int64)
    return p, n, uv, tri


def _single_plates(model):
    """Meshes of the model without number plates that lie on top of each other, and a better material for the rest.

    GTA V cars often have several plates as loose extras (extra_1, extra_2 ...) of which the game shows one. Drawn
    together they flicker. The plate with a picture of the mod stays, and other plates get that picture too."""
    boxes, drop, swap = {}, set(), {}
    kind = lambda m: model.materials[m.material].kind if 0 <= m.material < len(model.materials) else "other"  # noqa: E731
    for i, m in enumerate(model.meshes):
        if m.part.startswith("extra") and len(m.triangles):
            p = np.asarray(m.positions, dtype=np.float64)
            boxes.setdefault(tuple(np.round(np.r_[p.min(0), p.max(0)] / 0.004).astype(int)), []).append(i)
    for group in boxes.values():
        if len({model.meshes[i].part for i in group}) < 2 or not any(kind(model.meshes[i]) == "plate" for i in group):
            continue
        own = [i for i in group if kind(model.meshes[i]) != "plate"]
        keep = own[0] if own else group[0]
        for i in group:
            if i != keep:
                drop.add(i)
                if own and kind(model.meshes[i]) == "plate":
                    swap[model.meshes[i].material] = model.meshes[keep].material
    return [m for i, m in enumerate(model.meshes) if i not in drop], swap


def fit(model, bones, sockets, scratches=False):
    """Model fitted onto the target: {'model', 'rig', 'wheel': [Mesh], 'scale', 'offset', 'mapped'} or None when the
    target is not a car with wheel sockets. bones and sockets come from plugins/ue4asset.py (vehicle_info).
    scratches = the game has a scratch material for this car: dented paint gets scratches on top."""
    from . import drawable
    wheels = wheel_sockets(sockets)
    if wheels is None or not bones:
        return None
    middle = middle_axle(sockets)
    axles = sum(b.name in ("wheel_lm1", "wheel_rm1") for b in model.bones)
    truck = Truck(model, wheels, middle) if middle and not axles else None
    if truck:
        place, scale, offset = truck, truck.scale, truck.offset
    else:
        scale, offset = placement(model, wheels)
        place = lambda p: np.asarray(p, dtype=np.float64) * scale + offset     # noqa: E731
    names = {b["name"].lower(): i for i, b in enumerate(bones)}
    by_name = {b.name: b for b in model.bones}

    def target(part):
        """(bone, its damaged twin or None) for a part of the model, through its parents."""
        b, seen = by_name.get(part), set()
        while b is not None and b.index not in seen:
            seen.add(b.index)
            for base in PARTS.get(b.name, ()):
                ok, dam = base + "_ok", base + "_dam"
                if ok in names:
                    return names[ok], names.get(dam)
                if base in names:
                    return names[base], None
            b = model.bones[b.parent] if 0 <= b.parent < len(model.bones) else None
        return (names.get("chassis", names.get("chassis_dummy", 0)), None)

    def wheel_of(part):
        b, seen = by_name.get(part), set()
        while b is not None and b.index not in seen:
            seen.add(b.index)
            if b.name in WHEELS:
                return b.name
            b = model.bones[b.parent] if 0 <= b.parent < len(model.bones) else None
        return None

    out = drawable.Model(model.name)
    out.materials = list(model.materials)
    broken = {}

    def broken_glass(index):
        m = out.materials[index] if 0 <= index < len(out.materials) else None
        if m is None or m.kind != "glass":
            return index
        if index not in broken:
            broken[index] = len(out.materials)
            out.materials.append(_Extra(len(out.materials), GLASS_BROKEN, m))
        return broken[index]

    part_bone, mapped, wheel, spots, noses = {}, {}, {}, {}, []
    meshes, plates = _single_plates(model)
    nose = names.get("windscreen_ok"), names.get("windscreen_dam")
    axle = max(_flip(v)[1] for v in wheels.values()) / 100.0
    for m in meshes:
        if not len(m.triangles):
            continue
        if m.material in plates:
            m = drawable.Mesh(m.positions, m.normals, m.uvs, m.colours, m.triangles, None, plates[m.material], m.part)
        p = np.asarray(m.positions, dtype=np.float64)
        w = wheel_of(m.part)
        if w:
            wheel.setdefault(w, []).append(m)
            continue
        ok, dam = target(m.part)
        q = place(p)
        name = bones[ok]["name"]
        part_bone[name] = ok
        mapped[m.part] = name
        tri = np.asarray(m.triangles, dtype=np.int64)
        if dam is None and None not in nose and not m.part.startswith(INSIDE):
            # The nose has no bones of its own: it goes along with the windscreen, which breaks in a hard crash at the
            # front and, unlike the bonnet, never falls off.
            front = q[tri][:, :, 1].max(1) > axle + 0.05
            if front.any():
                for k in (0, 1):
                    part_bone[bones[nose[k]]["name"]] = nose[k]
                used, t = np.unique(tri[front], return_inverse=True)
                cut = drawable.Mesh(q[used], None if m.normals is None else np.asarray(m.normals)[used],
                                    None if m.uvs is None else np.asarray(m.uvs)[used], None, t.reshape(-1, 3), None,
                                    m.material, bones[nose[0]]["name"])
                out.meshes.append(cut)
                noses.append((cut.positions, cut))
                tri = tri[~front]
                if not len(tri):
                    continue
        out.meshes.append(drawable.Mesh(q, m.normals, m.uvs, m.colours, tri, None, m.material, name))
        if dam is not None:
            dname = bones[dam]["name"]
            part_bone[dname] = dam
            spots.setdefault(dname, []).append((q, m))
    scratch = None
    if scratches and spots:
        scratch = len(out.materials)
        out.materials.append(_Extra(scratch, SCRATCH, out.materials[0]))
    dents = {}
    for dname, items in spots.items():          # a window follows the dents of its door
        base = dname.lower()[:-4]
        door = base.replace("win_", "door_", 1)
        dents.setdefault(door, []).extend(q for q, _m in items)
    dents = {k: Dent(k, np.vstack(v)) for k, v in dents.items()}
    work = list(spots.items())
    if noses:
        dents["nose"] = Dent("nose", np.vstack([q for q, _m in noses]), start=axle + 0.05)
        work.append((bones[nose[1]]["name"], noses))
    for dname, items in work:
        base = "nose" if items is noses else dname.lower()[:-4]
        dent = dents[base.replace("win_", "door_", 1)]
        for q, m in items:
            n = np.asarray(m.normals, dtype=np.float64) if m.normals is not None else np.tile([0.0, 0.0, 1.0], (len(q), 1))
            uv = np.asarray(m.uvs, dtype=np.float64)[:, :2] if m.uvs is not None else np.zeros((len(q), 2))
            tri = np.asarray(m.triangles, dtype=np.int64)
            if base == "windscreen":            # the game only breaks the glass, the frame stays
                moved, n2 = q, n
            else:
                q, n, uv, tri = _refine(q, n, uv, tri)
                shift = dent(q)
                moved, n2 = q + shift, dent.normals(q, n)
            out.meshes.append(drawable.Mesh(moved, n2, uv, None, tri, None, broken_glass(m.material), dname))
            paint = 0 <= m.material < len(model.materials) and model.materials[m.material].kind == "paint"
            if scratch is None or not paint or base == "windscreen":
                continue
            c = q[tri].mean(1)
            worst = np.zeros(len(c), dtype=bool)
            for spot, radius, _depth in dent.dents[:2]:
                worst |= np.linalg.norm(np.delete(c - spot, dent.axis, axis=1), axis=1) < radius * 0.9
            face = n[tri].mean(1)[:, dent.axis] * dent.side > 0.3       # only the outside
            t = tri[worst & face]
            if len(t):
                used, t = np.unique(t, return_inverse=True)
                flat = np.delete(q[used], dent.axis, axis=1) / 0.6      # one scratch picture per 60 cm
                out.meshes.append(drawable.Mesh(moved[used] + n2[used] * 0.006, n2[used], flat, None, t.reshape(-1, 3),
                                                None, scratch, dname))
    if not out.meshes:
        raise ValueError("model heeft geen driehoeken")
    joints = [_flip(w) / 100.0 for w in _world(bones)]
    if truck:                                   # the doors turn around the hinges of the model
        for base in ("door_lf", "door_rf", "bonnet"):
            src = next((by_name[n] for n, to in PARTS.items() if base in to and n in by_name
                        and by_name[n].matrix is not None), None)
            if src is None or base not in names:
                continue
            move = place(np.asarray(src.matrix, dtype=np.float64)[:3, 3]) - joints[names[base]]
            with_it = set()
            for i, b in enumerate(bones):
                if i == names[base] or b["parent"] in with_it:
                    with_it.add(i)
                    joints[i] = joints[i] + move
    rig = {"bones": [{"name": b["name"], "parent": b["parent"], "pos": j} for b, j in zip(bones, joints)],
           "part_bone": part_bone, "mapped": mapped, "unmapped_parts": [], "from_game": True, "root": 0}
    side = next((s for s in ("wheel_rf", "wheel_rr", "wheel_lf", "wheel_lr") if s in wheel), None)
    parts = []
    if side:
        centre = np.asarray(by_name[side].matrix, dtype=np.float64)[:3, 3]
        turn = -1.0 if side.startswith("wheel_l") else 1.0      # a left wheel is turned half a turn around z
        for m in wheel[side]:
            q = (np.asarray(m.positions, dtype=np.float64) - centre) * scale * [turn, turn, 1.0]
            nrm = None if m.normals is None else np.asarray(m.normals, dtype=np.float64) * [turn, turn, 1.0]
            parts.append(drawable.Mesh(q, nrm, m.uvs, m.colours, m.triangles, None, m.material, side))
    return {"model": out, "rig": rig, "wheel": parts, "scale": scale, "offset": offset, "mapped": mapped,
            "seats": seats(model, place, sockets) if truck else {}}


class _Extra:
    """Extra material slot that gets a material of the game (plugins/ue4car.py): broken glass, scratches."""

    def __init__(self, index, kind, original):
        self.index, self.kind, self.textures, self.params = index, kind, original.textures, original.params
        self.shader_hash, self.shader = original.shader_hash, original.shader
