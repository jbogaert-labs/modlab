"""GTA V-auto als FBX (ASCII 7.4) voor Unreal Engine 4.26, op het skelet van de auto die hij in GTA Trilogy DE vervangt.

Unreal 4.26 importeert een SkeletalMesh alleen uit FBX (de glTF-importer van 4.26 kent geen skeletten), en Blender
zit niet in de keten: dit schrijft het FBX-bestand zelf.

Het skelet: de game zoekt de botten van een auto op naam (wielen, deuren, vork, stuur ...). Daarom krijgt het nieuwe
model precies de botten (namen en hiërarchie) van het origineel, uit de gecookte bestanden (plugins/ue4asset.py).
Elk onderdeel van het GTA V-model hangt star aan één bot (GTA V-auto's zijn opgebouwd uit losse onderdelen per bot):
het bot van de game dat bij het GTA V-bot hoort (BONE_MAP / BIKE_MAP), anders de wortel. Botten krijgen geen eigen
draaiing (alleen een plaats): de plaats komt van het GTA V-bot, zodat wielen om hun eigen as draaien; botten van het
origineel zonder GTA V-tegenhanger staan op de plaats van hun ouder.

Assen en eenheden: precies wat Unreal 4.26 zelf gebruikt bij het importeren (rechtshandig, z omhoog, voorkant -y,
centimeter), met de maten van GTA V dus maal 100. Dan hoeft Unreal niets om te rekenen. Doet het dat wel, dan komt die
omrekening als schaal (-100, 100, 100) en draaiing in het wortelbot van de gecookte auto, terwijl de game zijn eigen
skelet gebruikt (schaal 1, centimeter): dat past niet op elkaar en is een vermoedelijke oorzaak van vastlopen. 'yaw' draait het hele model om z, voor als de auto in de game dwars of achterstevoren blijkt te staan.
"""
from __future__ import annotations

import math

import numpy as np

from .dlc import BONE_MAP

# motoren: GTA V-botten -> klassieke namen (San Andreas)
BIKE_MAP = {
    "forks_u": "forks_front", "forks_l": "forks_front", "swingarm": "forks_rear", "wheel_lf": "wheel_front",
    "wheel_lr": "wheel_rear", "handlebars": "handlebars", "mudguard_f": "mudguard", "chassis": "chassis",
}
ROOT_CANDIDATES = ("chassis_dummy", "chassis", "root", "dummy")


def map_bones(gta5_names, target_names):
    """{GTA V-bot: bot van de game} voor de botten die een tegenhanger hebben. Hoofdletters tellen niet."""
    tl = {t.lower(): t for t in target_names}
    out = {}
    for g in gta5_names:
        low = g.lower()
        cands = [t.get(low) for t in (BIKE_MAP, BONE_MAP)] + [low]   # motor, auto, zelfde naam
        if low in ("chassis", "bodyshell"):
            cands += list(ROOT_CANDIDATES)
        for cand in cands:
            if cand and cand.lower() in tl:
                out[g] = tl[cand.lower()]
                break
    return out


def build_rig(model, target_bones=None, yaw=0.0):
    """Skelet + koppeling: {'bones': [{name, parent, pos}], 'part_bone': {onderdeel: index}, 'mapped': {...},
    'unmapped_parts': [...], 'from_game': bool}. target_bones = [{name, parent}] van het origineel, of None (dan
    alleen de botten die BONE_MAP kent, onder één wortel)."""
    R = _yaw(yaw)
    gbones = {b.name: b for b in model.bones}

    def gpos(name):
        b = gbones.get(name)
        if b is None or b.matrix is None:
            return None
        return R @ np.asarray(b.matrix, dtype=np.float64)[:3, 3]

    from_game = bool(target_bones)
    if not target_bones:
        names = ["chassis_dummy"] + sorted({v for k, v in BONE_MAP.items() if k in gbones and v != "chassis_dummy"})
        target_bones = [{"name": n, "parent": -1 if i == 0 else 0} for i, n in enumerate(names)]
    mapped = map_bones(list(gbones), [t["name"] for t in target_bones])
    first_src = {}
    for g, t in mapped.items():
        first_src.setdefault(t, g)
    bones = []
    for i, t in enumerate(target_bones):
        p = first_src.get(t["name"])
        pos = gpos(p) if p else None
        if pos is None:
            pos = bones[t["parent"]]["pos"] if t["parent"] >= 0 else np.zeros(3)
        bones.append({"name": t["name"], "parent": t["parent"], "pos": np.asarray(pos, dtype=np.float64)})
    index = {b["name"]: i for i, b in enumerate(bones)}
    root = next((index[n] for n in ROOT_CANDIDATES if n in index), 0)
    part_bone, unmapped = {}, []
    for part in sorted({m.part for m in model.meshes}):
        b, seen = gbones.get(part), set()
        target = None
        while b is not None and b.index not in seen:        # naar boven tot een bot met een tegenhanger
            seen.add(b.index)
            if b.name in mapped:
                target = index[mapped[b.name]]
                break
            b = model.bones[b.parent] if 0 <= b.parent < len(model.bones) else None
        if target is None:
            unmapped.append(part)
            target = root
        part_bone[part] = target
    return {"bones": bones, "part_bone": part_bone, "mapped": mapped, "unmapped_parts": unmapped,
            "from_game": from_game, "root": root}


def _yaw(deg):
    a = math.radians(deg or 0.0)
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def _mat(pos):
    m = np.eye(4)
    m[:3, 3] = pos
    return m


# ---------------------------------------------------------------------------------------------- FBX-boom
# Eén boom (knopen met getypte eigenschappen) en twee schrijvers: ASCII en binair (zoals Blender, die Unreal goed leest).
class Obj:
    """Naam van een object: ASCII 'Klasse::naam', binair 'naam\x00\x01Klasse'."""
    def __init__(self, cls, name):
        self.cls, self.name = cls, name


class L(int):
    """64-bits getal (object-id)."""


class D(float):
    """double."""


class Arr:
    """Getypte reeks: 'i' (int32), 'l' (int64) of 'd' (double)."""
    def __init__(self, kind, values):
        self.kind = kind
        self.values = np.asarray(values, dtype={"i": np.int32, "l": np.int64, "d": np.float64}[kind]).reshape(-1)


class Raw(bytes):
    pass


class N:
    def __init__(self, name, *props, children=None):
        self.name, self.props = name, list(props)
        self.children = children          # None = geen blok; [] = leeg blok


def P(name, typ, label, flags, *values):
    """Properties70-regel; getallen volgen het type (int/enum -> int32, de rest -> double, KString -> tekst)."""
    if typ in ("int", "enum", "bool", "Integer"):
        vals = [int(v) for v in values]
    elif typ in ("KString", "object"):
        vals = [str(v) for v in values]
    else:
        vals = [D(v) for v in values]
    return N("P", name, typ, label, flags, *vals)


def _fmt(v):
    if isinstance(v, Obj):
        return f'"{v.cls}::{v.name}"'
    if isinstance(v, bool):
        return "T" if v else "F"
    if isinstance(v, str):
        return '"' + v.replace('"', "'") + '"'
    if isinstance(v, D) or isinstance(v, float):
        return "{:.9g}".format(float(v))
    if isinstance(v, Raw):
        return '"' + v.hex() + '"'
    return str(int(v))


def _ascii(node, depth, out):
    ind = "\t" * depth
    if len(node.props) == 1 and isinstance(node.props[0], Arr):
        a = node.props[0]
        f = "{:.9g}" if a.kind == "d" else "{:d}"
        body = ",".join(f.format(x) for x in a.values.tolist())
        out.append(f"{ind}{node.name}: *{len(a.values)} {{")
        out.append(f"{ind}\ta: {body}")
        out.append(f"{ind}}}")
        return
    if node.name == "P" and len(node.props) > 4:     # zoals de FBX SDK: P: "naam", "type", "", "A",1,2,3
        head = f"{ind}P: " + ", ".join(_fmt(v) for v in node.props[:4]) + "," + \
            ",".join(_fmt(v) for v in node.props[4:])
    else:
        head = f"{ind}{node.name}: " + ", ".join(_fmt(v) for v in node.props)
    if node.children is None:
        out.append(head.rstrip())
        return
    out.append(head.rstrip() + (" {" if node.props else "  {"))
    for c in node.children:
        _ascii(c, depth + 1, out)
    out.append(f"{ind}}}")


def write_ascii(doc) -> str:
    out = ["; FBX 7.4.0 project file", "; ModLab: GTA V-auto voor GTA Trilogy DE",
           "; ----------------------------------------------------", ""]
    for n in doc:
        _ascii(n, 0, out)
        out.append("")
    return "\n".join(out) + "\n"


# binair: FBX 7.4 (32-bits offsets), opbouw, vaste tijd en voettekst zoals Blender (io_scene_fbx/encode_bin.py)
_HEAD_MAGIC = b"Kaydara FBX Binary\x20\x20\x00\x1a\x00"
_TIME_ID = "1970-01-01 10:00:00:000"
_FILE_ID = b"\x28\xb3\x2a\xeb\xb6\x24\xcc\xc2\xbf\xc8\xb0\x2a\xa9\x2b\xfc\xf1"
_FOOT_ID = b"\xfa\xbc\xab\x09\xd0\xc8\xd4\x66\xb1\x76\xfb\x83\x1c\xf7\x26\x7e"
_FOOT_END = b"\xf8\x5a\x8c\x6a\xde\xf5\xd9\x7e\xec\xe9\x0c\xe3\x75\x8f\x29\x0b"
_SENTINEL = b"\0" * 13


def _bprop(v) -> bytes:
    import struct
    import zlib
    if isinstance(v, Obj):
        b = f"{v.name}\x00\x01{v.cls}".encode("utf-8")
        return b"S" + struct.pack("<I", len(b)) + b
    if isinstance(v, Arr):
        data = v.values.astype("<" + {"i": "i4", "l": "i8", "d": "f8"}[v.kind]).tobytes()
        enc = 0
        if len(data) > 128:
            data, enc = zlib.compress(data, 1), 1
        return v.kind.encode() + struct.pack("<3I", len(v.values), enc, len(data)) + data
    if isinstance(v, Raw):
        return b"R" + struct.pack("<I", len(v)) + bytes(v)
    if isinstance(v, bool):
        return b"C" + (b"\x01" if v else b"\x00")
    if isinstance(v, str):
        b = v.encode("utf-8")
        return b"S" + struct.pack("<I", len(b)) + b
    if isinstance(v, (D, float)):
        return b"D" + struct.pack("<d", float(v))
    if isinstance(v, L):
        return b"L" + struct.pack("<q", int(v))
    return b"I" + struct.pack("<i", int(v))


def _bnode(node, buf: bytearray, is_last: bool):
    import struct
    start = len(buf)
    props = b"".join(_bprop(v) for v in node.props)
    name = node.name.encode("ascii")
    buf += b"\0" * 12 + bytes([len(name)]) + name + props
    kids = node.children or []
    if kids:
        for i, c in enumerate(kids):
            _bnode(c, buf, i == len(kids) - 1)
        buf += _SENTINEL
    elif not node.props and not is_last:
        buf += _SENTINEL
    struct.pack_into("<3I", buf, start, len(buf), len(node.props), len(props))


def write_binary(doc) -> bytes:
    import struct
    buf = bytearray(_HEAD_MAGIC + struct.pack("<I", 7400))
    for i, n in enumerate(doc):
        _bnode(n, buf, i == len(doc) - 1)
    buf += _SENTINEL
    buf += _FOOT_ID + b"\0" * 4
    pad = ((len(buf) + 15) & ~15) - len(buf)
    buf += b"\0" * (pad or 16)
    buf += struct.pack("<I", 7400) + b"\0" * 120 + _FOOT_END
    return bytes(buf)


def _mat(pos):
    m = np.eye(4)
    m[:3, 3] = pos
    return m


def _m16(m):
    """FBX schrijft matrices met de verschuiving in de laatste rij (rijvectoren)."""
    return Arr("d", np.asarray(m, dtype=np.float64).T.reshape(-1))


def material_name(m) -> str:
    return f"mat_{m.index:02d}"


def _geometry(model, rig, R):
    pos, nrm, uvs, uv_idx, poly, mats, weights = [], [], [], [], [], [], {}
    nmat = max(1, len(model.materials))
    base = 0
    for m in model.meshes:
        if not len(m.triangles):
            continue
        p = np.asarray(m.positions, dtype=np.float64) @ R.T
        pos.append(p)
        bi = rig["part_bone"].get(m.part, rig["root"])
        weights.setdefault(bi, []).extend(range(base, base + len(p)))
        tri = np.asarray(m.triangles, dtype=np.int64)
        for a, b, c in tri:
            poly += [base + a, base + b, -(base + c) - 1]
        n = (np.asarray(m.normals, dtype=np.float64) @ R.T) if m.normals is not None else np.tile([0, 0, 1.0], (len(p), 1))
        nrm.append(n[tri.reshape(-1)])
        if m.uvs is not None:
            uv = np.asarray(m.uvs, dtype=np.float64).copy()
            uv[:, 1] = 1.0 - uv[:, 1]                        # FBX: v van onder naar boven
        else:
            uv = np.zeros((len(p), 2))
        uv_base = sum(len(u) for u in uvs)
        uvs.append(uv)
        uv_idx.append(tri.reshape(-1) + uv_base)
        mats += [int(min(max(m.material, 0), nmat - 1))] * len(tri)   # zelfde index als in to_glb
        base += len(p)
    if not pos:
        raise ValueError("model heeft geen driehoeken")
    return np.vstack(pos), np.vstack(nrm), np.vstack(uvs), np.concatenate(uv_idx), poly, mats, weights


def _node_props(t=(0.0, 0.0, 0.0)):
    """Eigenschappen van elk Model zoals Blender ze schrijft. DefaultAttributeIndex 0 is nodig: zonder kan de FBX SDK
    het attribuut (Skeleton, Mesh) van een knoop niet vinden, en dan ziet Unreal geen botten ('has no bones')."""
    return [P("Lcl Translation", "Lcl Translation", "", "A", t[0], t[1], t[2]),
            P("Lcl Rotation", "Lcl Rotation", "", "A", 0, 0, 0),
            P("Lcl Scaling", "Lcl Scaling", "", "A", 1, 1, 1),
            P("DefaultAttributeIndex", "int", "Integer", "", 0),
            P("InheritType", "enum", "", "", 1)]


CM = 100.0      # GTA V rekent in meter, Unreal in centimeter


def build_doc(model, rig, yaw=0.0, armature=False):
    """De hele FBX-scène als boom: één mesh met alle onderdelen, een skin met een cluster per bot met geometrie, de
    botten (LimbNode met een Skeleton-attribuut) en een bindpose. armature = zoals Blender: botten en mesh onder een
    lege knoop 'Armature' (Unreal neemt die niet als bot)."""
    R = _yaw(yaw)
    Pp, Nn, UV, UVI, poly, mats, weights = _geometry(model, rig, R)
    Pp = Pp * CM
    materials = model.materials or []
    nb = len(rig["bones"])
    clusters = [b for b in range(nb) if weights.get(b)]
    nm = max(1, len(materials))
    MESH, GEO, SKIN, POSE, DOC, ARM, ARM_ATTR = L(1000), L(2000), L(5000), L(10000), L(900), L(2500), L(2600)
    bone_id = lambda i: L(3000 + i)        # noqa: E731
    attr_id = lambda i: L(400000 + i)      # noqa: E731
    clus_id = lambda i: L(600000 + i)      # noqa: E731
    mat_id = lambda i: L(700000 + i)       # noqa: E731
    gpos = [np.asarray(b["pos"], dtype=np.float64) * CM for b in rig["bones"]]

    def ts():
        return N("CreationTimeStamp", children=[N("Version", 1000), N("Year", 1970), N("Month", 1), N("Day", 1),
                                                 N("Hour", 10), N("Minute", 0), N("Second", 0),
                                                 N("Millisecond", 0)])
    header = N("FBXHeaderExtension", children=[
        N("FBXHeaderVersion", 1003), N("FBXVersion", 7400), N("EncryptionType", 0), ts(),
        N("Creator", "ModLab gta5.fbx"),
        N("SceneInfo", Obj("SceneInfo", "GlobalInfo"), "UserData", children=[
            N("Type", "UserData"), N("Version", 100),
            N("MetaData", children=[N("Version", 100), N("Title", ""), N("Subject", ""), N("Author", ""),
                                    N("Keywords", ""), N("Revision", ""), N("Comment", "")]),
            N("Properties70", children=[])])])
    gs = N("GlobalSettings", children=[N("Version", 1000), N("Properties70", children=[
        P("UpAxis", "int", "Integer", "", 2), P("UpAxisSign", "int", "Integer", "", 1),
        P("FrontAxis", "int", "Integer", "", 1), P("FrontAxisSign", "int", "Integer", "", -1),
        P("CoordAxis", "int", "Integer", "", 0), P("CoordAxisSign", "int", "Integer", "", 1),
        P("OriginalUpAxis", "int", "Integer", "", 2), P("OriginalUpAxisSign", "int", "Integer", "", 1),
        P("UnitScaleFactor", "double", "Number", "", 1), P("OriginalUnitScaleFactor", "double", "Number", "", 1),
        P("TimeMode", "enum", "", "", 11)])])
    documents = N("Documents", children=[N("Count", 1), N("Document", DOC, "Scene", "Scene", children=[
        N("Properties70", children=[P("SourceObject", "object", "", ""),
                                    P("ActiveAnimStackName", "KString", "", "", "")]),
        N("RootNode", L(0))])])

    def otype(name, count, template=None, props=()):
        kids = [N("Count", count)]
        if template:
            kids.append(N("PropertyTemplate", template, children=[N("Properties70", children=list(props))]))
        return N("ObjectType", name, children=kids)
    definitions = N("Definitions", children=[
        N("Version", 100), N("Count", 1 + (1 + nb) + 1 + nb + (1 + len(clusters)) + nm + 1 + (2 if armature else 0)),
        otype("GlobalSettings", 1),
        otype("Model", 1 + nb + (1 if armature else 0), "FbxNode", _node_props()),
        otype("Geometry", 1, "FbxMesh", [P("Color", "ColorRGB", "Color", "", 0.8, 0.8, 0.8)]),
        otype("NodeAttribute", nb + (1 if armature else 0), "FbxSkeleton", [P("Size", "double", "Number", "", 100),
                                                   P("LimbLength", "double", "Number", "H", 1)]),
        otype("Deformer", 1 + len(clusters)),
        otype("Material", nm, "FbxSurfacePhong", [P("DiffuseColor", "Color", "", "A", 0.8, 0.8, 0.8)]),
        otype("Pose", 1)])

    objects = []
    objects.append(N("Geometry", GEO, Obj("Geometry", "car"), "Mesh", children=[
        N("Properties70", children=[]),
        N("GeometryVersion", 124),
        N("Vertices", Arr("d", Pp)),
        N("PolygonVertexIndex", Arr("i", poly)),
        N("LayerElementNormal", 0, children=[N("Version", 101), N("Name", ""),
                                             N("MappingInformationType", "ByPolygonVertex"),
                                             N("ReferenceInformationType", "Direct"), N("Normals", Arr("d", Nn))]),
        N("LayerElementUV", 0, children=[N("Version", 101), N("Name", "UVMap"),
                                         N("MappingInformationType", "ByPolygonVertex"),
                                         N("ReferenceInformationType", "IndexToDirect"), N("UV", Arr("d", UV)),
                                         N("UVIndex", Arr("i", UVI))]),
        N("LayerElementMaterial", 0, children=[N("Version", 101), N("Name", ""),
                                               N("MappingInformationType", "ByPolygon"),
                                               N("ReferenceInformationType", "IndexToDirect"),
                                               N("Materials", Arr("i", mats))]),
        N("Layer", 0, children=[N("Version", 100),
                                N("LayerElement", children=[N("Type", "LayerElementNormal"), N("TypedIndex", 0)]),
                                N("LayerElement", children=[N("Type", "LayerElementMaterial"), N("TypedIndex", 0)]),
                                N("LayerElement", children=[N("Type", "LayerElementUV"), N("TypedIndex", 0)])])]))
    objects.append(N("Model", MESH, Obj("Model", "car"), "Mesh", children=[
        N("Version", 232), N("Properties70", children=_node_props()), N("MultiLayer", 0), N("MultiTake", 0),
        N("Shading", True), N("Culling", "CullingOff")]))
    if armature:
        objects.append(N("NodeAttribute", ARM_ATTR, Obj("NodeAttribute", "Armature"), "Null", children=[
            N("TypeFlags", "Null")]))
        objects.append(N("Model", ARM, Obj("Model", "Armature"), "Null", children=[
            N("Version", 232), N("Properties70", children=_node_props()), N("MultiLayer", 0), N("MultiTake", 0),
            N("Shading", True), N("Culling", "CullingOff")]))
    for i, b in enumerate(rig["bones"]):
        par = gpos[b["parent"]] if b["parent"] >= 0 else np.zeros(3)
        t = gpos[i] - par
        objects.append(N("NodeAttribute", attr_id(i), Obj("NodeAttribute", b["name"]), "LimbNode", children=[
            N("Properties70", children=[P("Size", "double", "Number", "", 100)]), N("TypeFlags", "Skeleton")]))
        objects.append(N("Model", bone_id(i), Obj("Model", b["name"]), "LimbNode", children=[
            N("Version", 232), N("Properties70", children=_node_props(t)), N("MultiLayer", 0), N("MultiTake", 0),
            N("Shading", True), N("Culling", "CullingOff")]))
    for j in range(nm):
        m = materials[j] if j < len(materials) else None
        name = material_name(m) if m else "mat_00"
        objects.append(N("Material", mat_id(j), Obj("Material", name), "", children=[
            N("Version", 102), N("ShadingModel", "phong"), N("MultiLayer", 0),
            N("Properties70", children=[P("DiffuseColor", "Color", "", "A", 0.8, 0.8, 0.8)])]))
    objects.append(N("Deformer", SKIN, Obj("Deformer", "skin"), "Skin", children=[
        N("Version", 101), N("Link_DeformAcuracy", D(50.0))]))
    for i in clusters:
        idx = weights[i]
        link = _mat(gpos[i])
        objects.append(N("Deformer", clus_id(i), Obj("SubDeformer", rig["bones"][i]["name"]), "Cluster", children=[
            N("Version", 100), N("UserData", "", ""), N("Indexes", Arr("i", idx)),
            N("Weights", Arr("d", np.ones(len(idx)))), N("Transform", _m16(np.linalg.inv(link))),
            N("TransformLink", _m16(link))]))
    pose = [N("Type", "BindPose"), N("Version", 100), N("NbPoseNodes", 1 + nb + (1 if armature else 0)),
            N("PoseNode", children=[N("Node", MESH), N("Matrix", _m16(np.eye(4)))])]
    if armature:
        pose.append(N("PoseNode", children=[N("Node", ARM), N("Matrix", _m16(np.eye(4)))]))
    for i in range(nb):
        pose.append(N("PoseNode", children=[N("Node", bone_id(i)), N("Matrix", _m16(_mat(gpos[i])))]))
    objects.append(N("Pose", POSE, Obj("Pose", "BIND_POSES"), "BindPose", children=pose))

    top = ARM if armature else L(0)
    con = []
    if armature:
        con += [N("C", "OO", ARM, L(0)), N("C", "OO", ARM_ATTR, ARM)]
    con += [N("C", "OO", MESH, top), N("C", "OO", GEO, MESH)]
    for j in range(nm):
        con.append(N("C", "OO", mat_id(j), MESH))
    for i, b in enumerate(rig["bones"]):
        con.append(N("C", "OO", bone_id(i), bone_id(b["parent"]) if b["parent"] >= 0 else top))
        con.append(N("C", "OO", attr_id(i), bone_id(i)))
    con.append(N("C", "OO", SKIN, GEO))
    for i in clusters:
        con.append(N("C", "OO", clus_id(i), SKIN))
        con.append(N("C", "OO", bone_id(i), clus_id(i)))
    return [header, N("FileId", Raw(_FILE_ID)), N("CreationTime", _TIME_ID), N("Creator", "ModLab gta5.fbx"),
            gs, documents, N("References", children=[]), definitions, N("Objects", children=objects),
            N("Connections", children=con), N("Takes", children=[N("Current", "")])]


def to_fbx(model, rig, yaw=0.0) -> str:
    """ASCII-FBX (leesbaar; de tests lezen deze)."""
    doc = build_doc(model, rig, yaw)
    return write_ascii([n for n in doc if n.name not in ("FileId", "CreationTime", "Creator")])


def to_fbx_binary(model, rig, yaw=0.0, armature=False) -> bytes:
    """Binaire FBX 7.4, zoals Blender hem schrijft: de vorm die Unreal het zekerst leest."""
    return write_binary(build_doc(model, rig, yaw, armature))
