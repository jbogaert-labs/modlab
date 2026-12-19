"""GTA V-auto als FBX (ASCII 7.4) voor Unreal Engine 4.26, op het skelet van de auto die hij in GTA Trilogy DE vervangt.

Unreal 4.26 importeert een SkeletalMesh alleen uit FBX (de glTF-importer van 4.26 kent geen skeletten), en Blender
zit niet in de keten: dit schrijft het FBX-bestand zelf.

Het skelet: de game zoekt de botten van een auto op naam (wielen, deuren, vork, stuur ...). Daarom krijgt het nieuwe
model precies de botten (namen en hiërarchie) van het origineel, uit de gecookte bestanden (plugins/ue4asset.py).
Elk onderdeel van het GTA V-model hangt star aan één bot (GTA V-auto's zijn opgebouwd uit losse onderdelen per bot):
het bot van de game dat bij het GTA V-bot hoort (BONE_MAP / BIKE_MAP), anders de wortel. Botten krijgen geen eigen
draaiing (alleen een plaats): de plaats komt van het GTA V-bot, zodat wielen om hun eigen as draaien; botten van het
origineel zonder GTA V-tegenhanger staan op de plaats van hun ouder.

Assen en eenheden: zoals in GTA V (x rechts, y vooruit, z omhoog, meter); in de kop staat dat, Unreal rekent om
naar centimeter. 'yaw' draait het hele model om z, voor als de auto in de game dwars of achterstevoren blijkt te staan.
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


def _arr(values, fmt="{:.6g}"):
    vals = list(values)
    body = ",".join(fmt.format(v) for v in vals)
    return f"*{len(vals)} {{\n\t\t\ta: {body}\n\t\t}}"


def _m16(m):
    """FBX schrijft matrices met de verschuiving in de laatste rij (rijvectoren)."""
    return _arr(np.asarray(m, dtype=np.float64).T.reshape(-1), "{:.9g}")


def material_name(m) -> str:
    return f"mat_{m.index:02d}"


def to_fbx(model, rig, yaw=0.0) -> str:
    """Eén mesh met alle onderdelen, een skin met een cluster per bot dat geometrie heeft, en een bindpose."""
    R = _yaw(yaw)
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
    P = np.vstack(pos)
    N = np.vstack(nrm)
    UV = np.vstack(uvs)
    UVI = np.concatenate(uv_idx)
    materials = model.materials or []
    nb = len(rig["bones"])
    clusters = [b for b in range(nb) if weights.get(b)]
    nm = max(1, len(materials))
    ids = {"mesh": 1000, "geo": 2000, "skin": 5000, "pose": 10000}
    bone_id = lambda i: 3000 + i          # noqa: E731
    attr_id = lambda i: 400000 + i        # noqa: E731
    clus_id = lambda i: 600000 + i        # noqa: E731
    mat_id = lambda i: 700000 + i         # noqa: E731
    gpos = [b["pos"] for b in rig["bones"]]
    out = ["; FBX 7.4.0 project file", "; ModLab: GTA V-auto voor GTA Trilogy DE", "",
           "FBXHeaderExtension:  {", "\tFBXHeaderVersion: 1003", "\tFBXVersion: 7400", '\tCreator: "ModLab gta5.fbx"',
           "}",
           "GlobalSettings:  {", "\tVersion: 1000", "\tProperties70:  {",
           '\t\tP: "UpAxis", "int", "Integer", "",2', '\t\tP: "UpAxisSign", "int", "Integer", "",1',
           '\t\tP: "FrontAxis", "int", "Integer", "",1', '\t\tP: "FrontAxisSign", "int", "Integer", "",1',
           '\t\tP: "CoordAxis", "int", "Integer", "",0', '\t\tP: "CoordAxisSign", "int", "Integer", "",1',
           '\t\tP: "OriginalUpAxis", "int", "Integer", "",2', '\t\tP: "OriginalUpAxisSign", "int", "Integer", "",1',
           '\t\tP: "UnitScaleFactor", "double", "Number", "",100',
           '\t\tP: "OriginalUnitScaleFactor", "double", "Number", "",100', "\t}", "}", "",
           "Definitions:  {", "\tVersion: 100", f"\tCount: {4 + nb * 2 + len(clusters) + nm}",
           '\tObjectType: "GlobalSettings" {', "\t\tCount: 1", "\t}",
           '\tObjectType: "Model" {', f"\t\tCount: {1 + nb}", "\t}",
           '\tObjectType: "Geometry" {', "\t\tCount: 1", "\t}",
           '\tObjectType: "NodeAttribute" {', f"\t\tCount: {nb}", "\t}",
           '\tObjectType: "Deformer" {', f"\t\tCount: {1 + len(clusters)}", "\t}",
           '\tObjectType: "Material" {', f"\t\tCount: {nm}", "\t}",
           '\tObjectType: "Pose" {', "\t\tCount: 1", "\t}", "}", "", "Objects:  {"]
    out += [f'\tGeometry: {ids["geo"]}, "Geometry::car", "Mesh" {{',
            f"\t\tVertices: {_arr(P.reshape(-1))}",
            f"\t\tPolygonVertexIndex: {_arr(poly, '{:d}')}",
            "\t\tGeometryVersion: 124",
            "\t\tLayerElementNormal: 0 {", "\t\t\tVersion: 101", '\t\t\tName: ""',
            '\t\t\tMappingInformationType: "ByPolygonVertex"', '\t\t\tReferenceInformationType: "Direct"',
            f"\t\t\tNormals: {_arr(N.reshape(-1))}", "\t\t}",
            "\t\tLayerElementUV: 0 {", "\t\t\tVersion: 101", '\t\t\tName: "UVMap"',
            '\t\t\tMappingInformationType: "ByPolygonVertex"', '\t\t\tReferenceInformationType: "IndexToDirect"',
            f"\t\t\tUV: {_arr(UV.reshape(-1))}", f"\t\t\tUVIndex: {_arr(UVI, '{:d}')}", "\t\t}",
            "\t\tLayerElementMaterial: 0 {", "\t\t\tVersion: 101", '\t\t\tName: ""',
            '\t\t\tMappingInformationType: "ByPolygon"', '\t\t\tReferenceInformationType: "IndexToDirect"',
            f"\t\t\tMaterials: {_arr(mats, '{:d}')}", "\t\t}",
            "\t\tLayer: 0 {", "\t\t\tVersion: 100",
            '\t\t\tLayerElement:  {', '\t\t\t\tType: "LayerElementNormal"', "\t\t\t\tTypedIndex: 0", "\t\t\t}",
            '\t\t\tLayerElement:  {', '\t\t\t\tType: "LayerElementMaterial"', "\t\t\t\tTypedIndex: 0", "\t\t\t}",
            '\t\t\tLayerElement:  {', '\t\t\t\tType: "LayerElementUV"', "\t\t\t\tTypedIndex: 0", "\t\t\t}",
            "\t\t}", "\t}"]
    out += [f'\tModel: {ids["mesh"]}, "Model::car", "Mesh" {{', "\t\tVersion: 232", "\t\tProperties70:  {", "\t\t}",
            "\t\tShading: T", '\t\tCulling: "CullingOff"', "\t}"]
    for i, b in enumerate(rig["bones"]):
        par = gpos[b["parent"]] if b["parent"] >= 0 else np.zeros(3)
        t = b["pos"] - par
        out += [f'\tNodeAttribute: {attr_id(i)}, "NodeAttribute::{b["name"]}", "LimbNode" {{',
                '\t\tTypeFlags: "Skeleton"', "\t}",
                f'\tModel: {bone_id(i)}, "Model::{b["name"]}", "LimbNode" {{', "\t\tVersion: 232",
                "\t\tProperties70:  {",
                f'\t\t\tP: "Lcl Translation", "Lcl Translation", "", "A",{t[0]:.9g},{t[1]:.9g},{t[2]:.9g}',
                "\t\t}", "\t}"]
    for j in range(nm):
        m = materials[j] if j < len(materials) else None
        name = material_name(m) if m else "mat_00"
        out += [f'\tMaterial: {mat_id(j)}, "Material::{name}", "" {{', "\t\tVersion: 102", '\t\tShadingModel: "phong"',
                "\t\tMultiLayer: 0", "\t\tProperties70:  {",
                '\t\t\tP: "DiffuseColor", "Color", "", "A",0.8,0.8,0.8', "\t\t}", "\t}"]
    out += [f'\tDeformer: {ids["skin"]}, "Deformer::skin", "Skin" {{', "\t\tVersion: 101",
            "\t\tLink_DeformAcuracy: 50", "\t}"]
    for i in clusters:
        idx = weights[i]
        link = _mat(gpos[i])
        out += [f'\tDeformer: {clus_id(i)}, "SubDeformer::{rig["bones"][i]["name"]}", "Cluster" {{',
                "\t\tVersion: 100", '\t\tUserData: "", ""',
                f"\t\tIndexes: {_arr(idx, '{:d}')}", f"\t\tWeights: {_arr([1] * len(idx), '{:d}')}",
                f"\t\tTransform: {_m16(np.linalg.inv(link))}", f"\t\tTransformLink: {_m16(link)}", "\t}"]
    out += [f'\tPose: {ids["pose"]}, "Pose::BIND_POSES", "BindPose" {{', '\t\tType: "BindPose"', "\t\tVersion: 100",
            f"\t\tNbPoseNodes: {1 + nb}", "\t\tPoseNode:  {", f'\t\t\tNode: {ids["mesh"]}',
            f"\t\t\tMatrix: {_m16(np.eye(4))}", "\t\t}"]
    for i in range(nb):
        out += ["\t\tPoseNode:  {", f"\t\t\tNode: {bone_id(i)}", f"\t\t\tMatrix: {_m16(_mat(gpos[i]))}", "\t\t}"]
    out += ["\t}", "}", "", "Connections:  {", f'\tC: "OO",{ids["mesh"]},0', f'\tC: "OO",{ids["geo"]},{ids["mesh"]}']
    for j in range(nm):
        out.append(f'\tC: "OO",{mat_id(j)},{ids["mesh"]}')
    for i, b in enumerate(rig["bones"]):
        out.append(f'\tC: "OO",{bone_id(i)},{bone_id(b["parent"]) if b["parent"] >= 0 else 0}')
        out.append(f'\tC: "OO",{attr_id(i)},{bone_id(i)}')
    out.append(f'\tC: "OO",{ids["skin"]},{ids["geo"]}')
    for i in clusters:
        out.append(f'\tC: "OO",{clus_id(i)},{ids["skin"]}')
        out.append(f'\tC: "OO",{bone_id(i)},{clus_id(i)}')
    out += ["}", ""]
    return "\n".join(out)
